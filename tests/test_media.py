"""Montaje, exportación, mezcla, subtítulos integrados y extracción. Requiere FFmpeg."""
import tempfile
import unittest
import wave
from types import SimpleNamespace
from pathlib import Path

from support import TempCase, make_project, needs_ffmpeg, script, synthetic_video

from common.ffmpeg import ffmpeg, next_version, probe
from common.paths import StudioError, read_json, write_json
from common.timeline import active_file
from editorial.publish_pack import clean_frame
from media.assemble_video import assemble
from media.export_video import export
from media.extract_frames import choose_frames, extract
from media.generate_sfx import EFFECTS, create
from media import sound_library
from media.mix_audio import library_track, mix
from media.synthesize_voice import synthesize
from qa.inspect_video import has_faststart


@needs_ffmpeg
class Assembly(TempCase):
    def scenes(self, kind):
        """Dos escenas de color: 20 fotogramas cada una, con cola de 6 si hay transición."""
        handle = 0 if kind == "cut" else 6
        folders = {}
        for name, color, count in (("a", "red", 20 + handle), ("b", "blue", 20)):
            folders[name] = Path(tempfile.mkdtemp(prefix=f"{kind} {name} ", dir=self.folder))
            ffmpeg(["-f", "lavfi", "-i", f"color={color}:s=90x160:r=30", "-frames:v", str(count), folders[name] / "frame_%04d.png"])
        data = {"fps": 30, "total_frames": 40, "scenes": [{"id": "a", "start_frame": 0, "end_frame": 20, "blender_range": [1, 20 + handle], "handle_frames": handle, "transition_out": {"type": kind}},
                                                         {"id": "b", "start_frame": 20, "end_frame": 40, "blender_range": [1, 20], "handle_frames": 0}]}
        return data, folders

    def color(self, video, frame):
        path = extract(video, [frame], self.folder / "px", prefix=f"{video.stem}{frame}")[0]
        raw = self.folder / "px" / "p.rgb"
        ffmpeg(["-i", path, "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", raw])
        return tuple(raw.read_bytes()[:3])

    def test_every_transition_keeps_the_exact_length(self):
        for kind in ("cut", "crossfade", "fade_black", "wipe_left", "slide_up", "zoom"):
            data, folders = self.scenes(kind)
            target = self.folder / f"{kind}.mp4"
            self.assertEqual(assemble(data, folders, target, size=(90, 160))["video"]["frames"], 40, kind)
            first, last = self.color(target, 5), self.color(target, 35)
            self.assertGreater(first[0], 150, kind)
            self.assertGreater(last[2], 150, kind)

    def test_cut_happens_on_the_exact_frame(self):
        data, folders = self.scenes("cut")
        target = self.folder / "exacto.mp4"
        assemble(data, folders, target, size=(90, 160))
        self.assertGreater(self.color(target, 19)[0], 150)
        self.assertGreater(self.color(target, 20)[2], 150)

    def test_missing_frame_stops_the_assembly(self):
        data, folders = self.scenes("fade_black")
        (folders["b"] / "frame_0007.png").unlink()
        with self.assertRaisesRegex(StudioError, "faltan 1"):
            assemble(data, folders, self.folder / "no.mp4", size=(90, 160))


@needs_ffmpeg
class Export(TempCase):
    def test_burns_subtitles_converts_and_never_overwrites(self):
        source = synthetic_video(self.folder / "origen.mp4", size="180x320", fps=25, audio=None, source="color=black")
        audio = create("whoosh", self.folder / "a.wav")
        ass = self.folder / "con espacios, y 'comillas'.ass"
        ass.write_text("[Script Info]\nPlayResX: 1080\nPlayResY: 1920\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, Alignment\nStyle: D,Arial,300,&H00FFFFFF,5\n\n[Events]\nFormat: Layer, Start, End, Style, Text\nDialogue: 0,0:00:00.00,0:00:05.00,D,HOLA\n", encoding="utf-8")
        target = self.folder / "final.mp4"
        first = export(source, target, audio=audio, ass=ass, size=(360, 640), fps=30, preset="ultrafast")
        second = export(source, target, preset="ultrafast")
        self.assertEqual((first.name, second.name), ("final.mp4", "final-v2.mp4"))
        info = probe(first, count_frames=True)
        self.assertEqual((info["video"]["width"], info["video"]["height"], info["video"]["codec"], info["video"]["pixel_format"]), (360, 640, "h264", "yuv420p"))
        self.assertEqual((info["video"]["fps"], info["video"]["frames"]), (30, 60))
        self.assertEqual((info["audio"]["codec"], info["audio"]["sample_rate"]), ("aac", 48000))
        self.assertTrue(has_faststart(first))
        raw = self.folder / "g.raw"
        ffmpeg(["-ss", "1", "-i", first, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", raw])
        self.assertGreater(max(raw.read_bytes()), 200, "el subtítulo no se ve")
        self.assertFalse(list(self.folder.glob("*.part.mp4")))

    def test_missing_audio_file(self):
        source = synthetic_video(self.folder / "b.mp4", size="90x160", seconds=0.5)
        with self.assertRaisesRegex(StudioError, "No existe"):
            export(source, self.folder / "x.mp4", audio=self.folder / "nada.wav")

    def test_extract_exact_frames(self):
        source = synthetic_video(self.folder / "c.mp4", size="90x160")
        names = [p.name for p in extract(source, [0, 29, 59, 400], self.folder / "f")]
        self.assertEqual(names, ["f_00000.png", "f_00029.png", "f_00059.png"])
        self.assertTrue({28, 29, 30, 32} <= set(choose_frames(60, count=3, cuts=[30])))
        self.assertEqual(next_version(source).name, "c-v2.mp4")


class Covers(TempCase):
    def test_cover_uses_the_render_without_burned_text(self):
        project = make_project(self.folder, "portada")
        scene = read_json(active_file(project.path, "scenes.json"))["scenes"][1]
        frame = project.path / "renders" / "draft" / scene["id"] / "clave" / "frame_0003.png"
        frame.parent.mkdir(parents=True)
        frame.write_bytes(b"png")
        write_json(project.path / "renders" / "draft" / "index.json", {scene["id"]: {"folder": project.rel(frame.parent)}})
        seconds = (scene["start_frame"] + 2.5) / 30
        for name in ("portada-draft.mp4", "portada-draft-provisional-v2.mp4"):
            self.assertEqual(clean_frame(project, project.path / name, seconds), frame)
        self.assertIsNone(clean_frame(project, project.path / "portada-final.mp4", seconds))


@needs_ffmpeg
class Audio(TempCase):
    def test_every_effect_is_audible(self):
        for name in EFFECTS:
            with wave.open(str(create(name, self.folder / f"{name}.wav"))) as clip:
                data = clip.readframes(clip.getnframes())
            peak = max(abs(int.from_bytes(data[i:i + 2], "little", signed=True)) for i in range(0, len(data), 2))
            self.assertTrue(1500 < peak < 32767, f"{name}: {peak}")

    def test_mix_uses_recordings_ducks_music_and_hits_the_target(self):
        project = make_project(self.folder, "mezcla", voice="files")
        for name in ("b1", "b2", "b3"):
            self._record(project, name)
        script("produce.py", "mezcla", "--root", self.folder, "--stages", "voice,audio,subtitles", "--music", "ambient")
        timeline, result = read_json(project.path / "editing" / "timeline.json"), read_json(project.path / "audio" / "mix.json")
        self.assertEqual(timeline["timing_status"], "measured")
        self.assertEqual((result["voice_clips"], result["effects"]), (3, 1))
        self.assertAlmostEqual(result["integrated_lufs"], -14, delta=1)
        self.assertLessEqual(result["true_peak_dbtp"], -0.7)
        with wave.open(str(project.path / "audio" / "mix.wav")) as clip:
            self.assertEqual(clip.getnframes(), round(timeline["total_frames"] * 48000 / 30))

    def test_library_sounds_and_original_music_are_audible(self):
        for name in sound_library.LIBRARY:
            with wave.open(str(sound_library.create(name, self.folder / f"{name}.wav", 0.6))) as clip:
                self.assertGreater(clip.getnframes(), 2000, name)
                self.assertGreater(max(memoryview(clip.readframes(clip.getnframes())).cast("h")), 8000, name)
        with wave.open(str(sound_library.kitchen_groove(self.folder / "base.wav", 5))) as clip:
            self.assertEqual(clip.getnframes(), 5 * 48000)

    def test_music_folder_prefers_the_track_that_leaves_room_for_the_voice(self):
        project = make_project(self.folder, "biblioteca")
        folder = self.folder / "canciones"
        folder.mkdir()
        for name, tone in (("grave", 90), ("medios", 1000)):
            ffmpeg(["-f", "lavfi", "-i", f"sine=frequency={tone}:duration=3", folder / f"{name}.wav"])
        audio = {"music_folder": str(folder), "music_track": ""}
        project = SimpleNamespace(path=project.path, log_dir=None, config={"audio": audio})
        self.assertEqual(library_track(project).name, "grave.wav")
        audio["music_track"] = "medios"
        self.assertEqual(library_track(project).name, "medios.wav")

    def _record(self, project, name):
        (project.path / "audio" / "voice_src").mkdir(parents=True, exist_ok=True)
        ffmpeg(["-f", "lavfi", "-i", "aevalsrc='0.3*sin(2*PI*180*t)*(1+sin(2*PI*4*t))/2':d=1.2:s=44100", project.path / "audio" / "voice_src" / f"{name}.wav"])

    def test_single_recording_is_split_at_pauses_and_marked_as_estimate(self):
        project = make_project(self.folder, "toma", voice="none")
        take = self.folder / "toma única.wav"
        ffmpeg(["-f", "lavfi", "-i", "aevalsrc='0.4*sin(2*PI*200*t)*(lt(t,1)+between(t,1.4,2.4)+between(t,2.8,3.8))':d=3.9:s=48000", take])
        result = synthesize(project, recording=take)
        self.assertEqual(result["timing_status"], "aligned_estimate")
        for beat in result["beats"].values():
            self.assertAlmostEqual(beat["seconds"], 1.2, delta=0.3)

    def test_no_sources_means_no_mix(self):
        project = make_project(self.folder, "mudo")
        write_json(project.path / "scripts" / "timeline.json", {**(data := read_json(project.path / "scripts" / "timeline.json")), "beats": [{k: v for k, v in b.items() if k != "sfx"} for b in data["beats"]]})
        self.assertIsNone(mix(project))


if __name__ == "__main__":
    unittest.main()
