"""El QA detecta defectos reales y no inventa revisiones que nadie hizo."""
import unittest

from support import TempCase, needs_ffmpeg, script, synthetic_video

from common.config import load_config
from common.ffmpeg import ffmpeg
from common.paths import sha256_file, write_json
from qa import contact_sheet
from qa.generate_report import planned_fades, visual
from qa.inspect_audio import inspect as inspect_audio
from qa.inspect_video import inspect as inspect_video

AUDIO = load_config()["audio"]


def problems(found, severity=None):
    return " ".join(f["problem"] for f in found if not severity or f["severity"] == severity)


@needs_ffmpeg
class Video(TempCase):
    def test_correct_video_has_no_findings(self):
        video = synthetic_video(self.folder / "bien.mp4", seconds=3, extra=("-movflags", "+faststart"))
        _, found = inspect_video(video, size=(360, 640), fps=30, frames=90, needs_audio=True)
        self.assertEqual(found, [])

    def test_detects_format_duration_and_missing_audio(self):
        video = synthetic_video(self.folder / "mal.mp4", size="640x360", fps=25, audio=None)
        text = problems(inspect_video(video, size=(1080, 1920), fps=30, frames=90, needs_audio=True)[1], "ERROR")
        for expected in ("Resolución", "9:16", "FPS", "fotogramas", "Falta la pista"):
            self.assertIn(expected, text)

    def test_detects_black_and_frozen_segments(self):
        video = self.folder / "negro.mp4"
        ffmpeg(["-f", "lavfi", "-i", "testsrc2=s=180x320:r=30:d=1", "-f", "lavfi", "-i", "color=black:s=180x320:r=30:d=3", "-filter_complex", "[0][1]concat=n=2:v=1", "-pix_fmt", "yuv420p", video])
        found = inspect_video(video)[1]
        self.assertIn("negro no previsto", problems(found, "WARNING"))
        self.assertIn("inmóvil", problems(found, "WARNING"))
        planned = inspect_video(video, fades=[(0.9, 4.1)])[1]
        self.assertIn("previsto", problems(planned, "INFO"))

    def test_detects_single_colour_flash(self):
        video = self.folder / "destello.mp4"
        ffmpeg(["-f", "lavfi", "-i", "testsrc2=s=180x320:r=30:d=1", "-f", "lavfi", "-i", "color=0x144a3c:s=180x320:r=30:d=0.1", "-f", "lavfi", "-i", "testsrc2=s=180x320:r=30:d=1", "-filter_complex", "[0][1][2]concat=n=3:v=1", "-pix_fmt", "yuv420p", video])
        self.assertEqual([(f["check"], f["timecode"]) for f in inspect_video(video)[1] if f["check"] == "flat"], [("flat", "00:01.00")])

    def test_corrupt_and_missing_files_block(self):
        broken = self.folder / "roto.mp4"
        broken.write_bytes(b"no es un video")
        for path in (broken, self.folder / "nada.mp4"):
            self.assertEqual(inspect_video(path)[1][0]["severity"], "BLOCKER")

    def test_contact_sheets_include_cuts(self):
        video = synthetic_video(self.folder / "hoja.mp4", size="180x320")
        result = contact_sheet.build(video, self.folder / "hojas", scenes={"scenes": [{"start_frame": 0}, {"start_frame": 30}]}, count=6)
        self.assertEqual(result["sheets"], ["general.png", "cortes.png"])
        self.assertIn("f_00029.png", result["frames"])

    def test_cli_exit_codes(self):
        video = synthetic_video(self.folder / "cli.mp4", extra=("-movflags", "+faststart"))
        script("qa/inspect_video.py", video, "--size", "360x640", "--fps", "30", "--report", self.folder / "r.json")
        script("qa/inspect_video.py", video, "--size", "1080x1920", code=1)


@needs_ffmpeg
class Audio(TempCase):
    def tone(self, name, expression, seconds=4):
        path = self.folder / f"{name}.wav"
        ffmpeg(["-f", "lavfi", "-i", f"aevalsrc='{expression}':d={seconds}:s=48000", "-c:a", "pcm_s16le", path])
        return path

    def test_detects_silence_level_and_clipping(self):
        self.assertIn("en silencio", problems(inspect_audio(self.tone("nada", "0"), AUDIO)[1], "ERROR"))
        self.assertIn("Recorte", problems(inspect_audio(self.tone("fuerte", "min(1,max(-1,6*sin(2*PI*300*t)))"), AUDIO)[1], "ERROR"))
        gap = self.tone("hueco", "0.3*sin(2*PI*300*t)*(lt(t,1)+gt(t,3))")
        self.assertIn("inesperado", problems(inspect_audio(gap, AUDIO)[1]))
        self.assertNotIn("inesperado", problems(inspect_audio(gap, AUDIO, quiet=[(0.9, 3.1)])[1]))

    def test_video_without_audio_is_not_checked(self):
        video = synthetic_video(self.folder / "mudo.mp4", audio=None, seconds=0.5)
        self.assertEqual(inspect_audio(video, AUDIO)[1][0]["severity"], "NOT_CHECKED")


class Review(TempCase):
    class Fake:
        def __init__(self, path):
            self.path = path

    def test_visual_review_is_never_assumed(self):
        project = self.Fake(self.folder)
        self.assertEqual(visual(project, "abc")[0]["severity"], "NOT_CHECKED")
        review = {"schema_version": 1, "kind": "visual", "target_sha256": "otro", "metrics": {}, "findings": [], "reviewed": True, "frames_reviewed": ["f_00000.png"]}
        write_json(self.folder / "reports" / "visual-review.json", review)
        self.assertIn("otra versión", visual(project, "abc")[0]["problem"])
        write_json(self.folder / "reports" / "visual-review.json", {**review, "target_sha256": "abc", "frames_reviewed": []})
        self.assertIn("no declara", visual(project, "abc")[0]["problem"])
        write_json(self.folder / "reports" / "visual-review.json", {**review, "target_sha256": "abc"})
        self.assertEqual(visual(project, "abc"), [])

    def test_black_is_expected_only_around_fades(self):
        scenes = {"fps": 30, "scenes": [{"end_frame": 30, "transition_out": {"type": "fade_black", "seconds": 0.5}}, {"end_frame": 60, "transition_out": {"type": "cut"}}]}
        self.assertEqual(planned_fades(scenes), [(0.5, 1.5)])


if __name__ == "__main__":
    unittest.main()
