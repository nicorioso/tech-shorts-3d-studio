"""Línea de tiempo, fotogramas, solapamientos y subtítulos."""
import unittest

from support import TempCase, fresh, mini_script

from common.config import load_config, load_safe_zone, load_style
from common.frames import pending_frames, runs
from common.paths import StudioError
from common.timecode import ass_time, boundaries, srt_time, to_blender, to_frame
from common.timeline import build_timeline, check_timeline, count_words, plain, retime_scenes, word_budget
from media.generate_subtitles import build_ass, group, screen_labels, timed_words, wrap
from media.synthesize_voice import map_words, spoken_form
from qa.retention_check import check as retention
from qa.validate_timeline import check_captions, contrast

CONFIG = load_config({"video": {"duration_seconds": 4}})


def timeline(voice=None):
    return build_timeline(fresh(mini_script()), CONFIG, "prueba", voice)


def draft(transition="cut"):
    scene = {"objective": "x", "start_frame": 0, "end_frame": 1, "assets": [], "camera": {"moves": []}, "acceptance": ["x"]}
    return {"schema_version": 1, "style": "tech-cinematic", "scenes": [{**scene, "id": "e1", "transition_out": {"type": transition, "seconds": 0.2}}, {**scene, "id": "e2"}]}


class Frames(unittest.TestCase):
    def test_rounding_does_not_drift(self):
        edges = boundaries([1 / 3] * 90, 30)
        self.assertEqual(edges[-1], 900)
        self.assertEqual(len(edges), 91)

    def test_conversions(self):
        self.assertEqual(to_frame(1.5, 30), 45)
        self.assertEqual(to_blender(45, 45), 1)
        self.assertEqual(srt_time(3661.5), "01:01:01,500")
        self.assertEqual(ass_time(61.25), "0:01:01.25")
        self.assertEqual(runs([1, 2, 3, 7, 9, 10]), [(1, 3), (7, 7), (9, 10)])

    def test_word_budget(self):
        self.assertEqual(word_budget(60, 150), 150)
        self.assertGreater(count_words("Tiene 16 GB"), 2)


class Building(unittest.TestCase):
    def test_beats_are_contiguous_and_marked_as_estimated(self):
        data = timeline()
        self.assertEqual(data["timing_status"], "estimated")
        self.assertEqual(check_timeline(data), [])
        self.assertEqual(data["beats"][0]["start_frame"], 0)
        self.assertEqual(data["beats"][-1]["end_frame"], data["total_frames"])

    def test_real_voice_sets_the_duration(self):
        voice = {"timing_status": "measured", "beats": {f"b{i}": {"file": f"{i}.wav", "seconds": 2.0} for i in (1, 2, 3)}}
        data = timeline(voice)
        self.assertEqual(data["timing_status"], "measured")
        self.assertAlmostEqual(data["duration"], 6 + 3 * 0.18 + 0.6, delta=0.05)
        del voice["beats"]["b3"]
        self.assertEqual(timeline(voice)["timing_status"], "estimated")

    def test_detects_overlap_gap_and_clipped_voice(self):
        data = timeline()
        data["beats"][1]["start_frame"] -= 3
        data["beats"][2]["start_frame"] += 2
        data["beats"][0]["voice_seconds"] = 99
        text = " ".join(i["problem"] for i in check_timeline(data))
        for expected in ("solapa", "hueco", "dura más"):
            self.assertIn(expected, text)

    def test_transition_keeps_the_total_and_adds_a_tail(self):
        data = timeline()
        cut, faded = retime_scenes(draft(), data), retime_scenes(draft("crossfade"), data)
        self.assertEqual(cut["total_frames"], faded["total_frames"])
        self.assertEqual(faded["scenes"][0]["handle_frames"], 6)
        self.assertEqual(faded["scenes"][0]["blender_range"][1], cut["scenes"][0]["blender_range"][1] + 6)

    def test_scene_mismatch_is_an_error(self):
        broken = draft()
        broken["scenes"][1]["id"] = "otra"
        with self.assertRaises(StudioError):
            retime_scenes(broken, timeline())


class Pending(TempCase):
    def test_truncated_or_wrong_size_frames_are_repeated(self):
        from common.ffmpeg import ffmpeg
        from common.paths import find_tool
        if not find_tool("ffmpeg"):
            self.skipTest("BLOQUEADO: sin FFmpeg")
        ffmpeg(["-f", "lavfi", "-i", "color=red:s=36x64:r=5:d=1", self.folder / "frame_%04d.png"])
        self.assertEqual(pending_frames(self.folder, 5, (36, 64)), [])
        broken = self.folder / "frame_0003.png"
        broken.write_bytes(broken.read_bytes()[:-20])
        (self.folder / "frame_0005.png").unlink()
        self.assertEqual(pending_frames(self.folder, 5, (36, 64)), [3, 5])
        self.assertEqual(len(pending_frames(self.folder, 5, (72, 128))), 5)


class Subtitles(unittest.TestCase):
    def setUp(self):
        self.timeline = timeline()
        self.captions = group(timed_words(self.timeline, 0.18), CONFIG["subtitles"])

    def test_blocks_respect_limits_without_overlap(self):
        for first, second in zip(self.captions, self.captions[1:]):
            self.assertLessEqual(first["end"], second["start"] + 0.001)
        for caption in self.captions:
            self.assertLessEqual(len(caption["lines"]), 2)
            self.assertGreater(caption["end"], caption["start"])
        spoken = " ".join(w["text"] for c in self.captions for w in c["words"])
        self.assertEqual(spoken, " ".join(b["narration"] for b in self.timeline["beats"]))

    def test_wrap_balances_lines(self):
        words = "la memoria trabaja con el procesador".split()
        self.assertEqual(len(wrap(words, 22, 2)), 2)
        self.assertIsNone(wrap(words, 8, 2))

    def test_ass_is_safe_and_inside_the_zone(self):
        self.captions[0]["words"][0]["text"] = "{\\pos(0,0)}hola"
        zone = load_safe_zone("combined")
        text = build_ass(self.timeline, self.captions, load_style("tech-cinematic"), zone, "dynamic")
        self.assertNotIn("\\pos", text)
        self.assertIn("PlayResY: 1920", text)
        style = next(line for line in text.splitlines() if line.startswith("Style: Subtitulo")).split(",")
        self.assertGreaterEqual(int(style[21]), zone["bottom"])
        self.assertGreater(text.count("Dialogue:"), len(self.captions))

    def test_quality_rules(self):
        base = {"duration": 4, "timing_status": "measured", "colors": {"text": "#FFFFFF", "highlight": "#FFFF00", "outline": "#000000"}}
        good = {"start": 0, "end": 1.5, "text": "Hola a todos", "lines": 1, "beat": "b1"}
        self.assertEqual(check_captions({**base, "captions": [good]}, CONFIG), [])
        bad = [good, {**good, "start": 1, "end": 1.1, "text": "Texto muy largo para tan poco tiempo"}, {**good, "start": 3, "end": 9}]
        text = " ".join(f["problem"] for f in check_captions({**base, "captions": bad, "colors": {**base["colors"], "text": "#222222"}, "timing_status": "estimated"}, CONFIG))
        for expected in ("solapados", "lectura", "fuera", "Contraste", "estimados"):
            self.assertIn(expected, text)
        self.assertAlmostEqual(contrast("#FFFFFF", "#000000"), 21, places=1)


class Events(unittest.TestCase):
    """Los eventos se atan a palabras: si cambia la voz, la imagen y el sonido se mueven con ella."""

    def setUp(self):
        self.timeline = timeline()
        self.beat = self.timeline["beats"][0]
        self.word = max(self.beat["narration"].split(), key=len)
        self.draft = draft()
        self.draft["style"] = "tech-cinematic-explainer"
        self.draft["scenes"][0]["events"] = [{"event_id": "e1", "type": "visual", "trigger": {"word": self.word}, "duration": 0.3, "visual": {"animation": "highlight", "target": "a"}, "audio": {"sfx": "tick"}}]
        self.draft["scenes"][0]["on_screen"] = [{"text": "RAM", "trigger": {"word": self.word}}]

    def test_word_trigger_sets_picture_sound_and_label(self):
        result = retime_scenes(self.draft, self.timeline)
        spoken = next(w for w in timed_words(self.timeline, 0.18) if w["text"] == self.word)
        frame = round(spoken["start"] * self.timeline["fps"])
        self.assertEqual(result["sound_events"][0]["frame"], frame)
        self.assertEqual(result["scenes"][0]["on_screen"][0]["start_frame"], frame)
        self.assertEqual(result["scenes"][0]["animations"][0]["event"], "e1")
        again = retime_scenes(result, self.timeline)
        self.assertEqual(again["scenes"], result["scenes"])

    def test_unknown_word_is_an_error(self):
        self.draft["scenes"][0]["events"][0]["trigger"] = {"word": "inexistente"}
        with self.assertRaises(StudioError):
            retime_scenes(self.draft, self.timeline)

    def test_shots_share_the_narration_of_their_scene(self):
        first = self.draft["scenes"][0]
        first.pop("events"), first.pop("on_screen")
        self.draft["scenes"].insert(1, {"id": "extra", "part_of": first["id"], "start": {"word": self.word}, **{k: first[k] for k in ("objective", "start_frame", "end_frame", "assets", "camera", "acceptance")}})
        result = retime_scenes(self.draft, self.timeline)
        self.assertEqual(result["scenes"][0]["end_frame"], result["scenes"][1]["start_frame"])
        self.assertEqual(result["scenes"][-1]["end_frame"], self.timeline["total_frames"])

    def test_retention_warns_about_a_still_opening(self):
        self.draft["scenes"][0].pop("events")
        text = " ".join(f["problem"] for f in retention(retime_scenes(self.draft, self.timeline), self.timeline))
        self.assertIn("primer segundo", text)

    def test_semantic_captions_colour_only_meaningful_words(self):
        self.beat["emphasis"] = ["la " + self.word]
        captions = group(timed_words(self.timeline, 0.18), CONFIG["subtitles"])
        style = load_style("tech-cinematic-explainer")
        labels = screen_labels(retime_scenes(self.draft, self.timeline))
        text = build_ass(self.timeline, captions, style, load_safe_zone("combined"), "semantic", labels)
        self.assertIn("RAM", text)
        mark = "{\\c&H3DC8FF&}"
        marked = {plain(part.split("{")[0]) for line in text.splitlines() if "Subtitulo," in line for part in line.split(mark)[1:]}
        self.assertEqual(marked, {plain(self.word)})


class Voice(unittest.TestCase):
    def test_pronunciation_keeps_original_words(self):
        said, ranges = spoken_form("¿Cuánta RAM, y GPU?", {"GPU": "ge pe u"})
        self.assertEqual(said, "¿Cuánta RAM, y ge pe u?")
        cues = [{"offset": said.index(w), "start": t} for w, t in (("Cuánta", 0.1), ("RAM", 0.5), ("ge", 1.0), ("pe", 1.2))]
        words = map_words("¿Cuánta RAM, y GPU?", ranges, cues, 2.0)
        self.assertEqual([w["text"] for w in words], ["¿Cuánta", "RAM,", "y", "GPU?"])
        self.assertEqual((words[1]["start"], words[3]["start"], words[3]["end"]), (0.5, 1.0, 2.0))
        self.assertTrue(0.5 < words[2]["start"] < 1.0)


if __name__ == "__main__":
    unittest.main()
