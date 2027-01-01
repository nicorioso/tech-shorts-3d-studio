"""Pruebas del módulo de voz. Las que necesitan un motor instalado se omiten si falta, y lo dicen.

  py -m unittest discover -s voice/tests -v
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from xml.dom.minidom import parseString

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL))
from voice.engines.base import VoiceError, env_python, home, registry
from voice.engines.windows import ssml, visible_times
from voice.scripts import synthesize_voice as synth
from voice.scripts.prepare_text import integer, number, prepare, speak

SCRIPT = "¿Por qué tu computador necesita memoria RAM si ya tiene un disco enorme? Porque guardar datos y trabajar con ellos son dos tareas distintas. La RAM trabaja. El disco recuerda."
LAB = env_python("lab").is_file() and (home() / "models" / "whisper").is_dir()
WINDOWS = sys.platform == "win32"


class Spoken(unittest.TestCase):
    def test_numbers(self):
        for value, words in ((0, "cero"), (16, "dieciséis"), (21, "veintiuno"), (100, "cien"), (165, "ciento sesenta y cinco"), (1000, "mil"), (1080, "mil ochenta"), (21000, "veintiún mil"), (2_500_000, "dos millones quinientos mil"), (10**6, "un millón")):
            self.assertEqual(integer(value), words)
        self.assertEqual(number("7.000"), "siete mil")
        self.assertEqual(number("3,5"), number("3.5"))
        self.assertEqual(number("4.05"), "cuatro punto cero cinco")

    def test_requested_terms(self):
        cases = {"Ryzen 7 5700X": "ráizen siete cinco mil setecientos equis", "Radeon RX 6600": "rádeon erre equis seis mil seiscientos", "RTX 4070 Ti": "erre te equis cuarenta setenta ti", "32 GB de RAM": "treinta y dos gigas de ram",
                 "DDR5 a 6000 MT/s": "de de erre cinco a seis mil megatransferencias por segundo", "165 Hz": "ciento sesenta y cinco hercios", "1080p": "mil ochenta pe", "1440p": "mil cuatrocientos cuarenta pe", "4K": "cuatro ka",
                 "1 GB": "un giga", "21 GB": "veintiún gigas", "M.2": "eme punto dos", "PCI Express 4.0": "pe ce i exprés cuatro punto cero", "Core i7-14700K": "cor i siete catorce setecientos ka"}
        for shown, said in cases.items():
            self.assertEqual(speak(shown)[0], said, shown)

    def test_every_requested_acronym_is_covered(self):
        for term in "RAM VRAM CPU GPU AMD NVIDIA Intel Ryzen Radeon GeForce RTX RX GTX SSD HDD NVMe M.2 DDR4 DDR5 FPS DLSS FSR Hardware Software Windows Linux Minecraft Benchmark Overclocking Undervolting".split() + ["PCI Express", "Ray tracing"]:
            self.assertNotEqual(speak(term)[0], term, term)

    def test_visible_text_never_changes(self):
        text = "La RTX 4070 Ti usa 12 GB, no 8 GB."
        segment = prepare(text)[0]
        self.assertEqual(segment["text"], text)
        self.assertEqual(len(segment["word_map"]), len(text.split()))

    def test_word_map_covers_the_spoken_words_in_order(self):
        for text in (SCRIPT, "Un SSD NVMe M.2 por PCI Express 4.0 lee 7.000 MB/s.", "El Core i7-14700K cuesta $409 (+5%)."):
            said, ranges = speak(text)
            self.assertEqual(ranges[0][0], 0)
            self.assertEqual(ranges[-1][1], len(said.split()))
            for (_, end), (start, _) in zip(ranges, ranges[1:]):
                self.assertLessEqual(start, end)

    def test_words_that_contain_terms_are_untouched(self):
        self.assertEqual(speak("La programación de Ramón y el tiempo")[0], "La programación de Ramón y el tiempo")


class Direction(unittest.TestCase):
    def test_original_script(self):
        segments = prepare(SCRIPT)
        self.assertEqual([s["intent"] for s in segments], ["HOOK", "EXPLANATION", "PUNCHLINE", "PUNCHLINE"])
        self.assertTrue(segments[0]["question"])
        self.assertTrue(all(150 <= s["gap_ms"] <= 500 for s in segments[:-1]))
        self.assertEqual(segments[-1]["gap_ms"], 0)

    def test_marks(self):
        first, second = prepare("{IRONY} *Claro*, es gratis. [420ms] Sígueme para más.")
        self.assertEqual((first["intent"], first["emphasis"], first["gap_ms"], first["text"]), ("IRONY", ["Claro"], 420, "Claro, es gratis."))
        self.assertEqual(second["intent"], "CTA")

    def test_explicit_pause_may_exceed_the_limit(self):
        self.assertEqual(prepare("Espera. [800ms] Ahora sí.")[0]["gap_ms"], 800)

    def test_unknown_intent_is_rejected(self):
        with self.assertRaises(ValueError):
            prepare("{GRITO} Hola.")

    def test_decimals_do_not_split_sentences(self):
        self.assertEqual(len(prepare("Llega a 5.6 GHz con M.2 incluido. Nada mal.")), 2)


class Passages(unittest.TestCase):
    """Las escenas se narran en párrafos y se separan después."""

    def setUp(self):
        self.blocks = [{"id": f"b{i}", "text": t} for i, t in enumerate(("¿Para qué quiere RAM tu equipo?", "Porque guardar y trabajar son tareas distintas.", "El disco recuerda. La RAM trabaja."))]
        self.segments = prepare(self.blocks)

    def test_groups_respect_the_limit_and_the_order(self):
        self.assertEqual(list(synth.group(self.segments, 100)), ["b0-b2"])
        self.assertEqual(list(synth.group(self.segments, 14)), ["b0-b1", "b2"])
        self.assertEqual(list(synth.group(self.segments, 1)), ["b0", "b1", "b2"])

    def test_only_the_opening_is_a_hook(self):
        self.assertEqual([s["intent"] for s in self.segments], ["HOOK", "EXPLANATION", "PUNCHLINE", "PUNCHLINE"])

    def test_engine_override_only_affects_that_engine(self):
        self.assertEqual(speak("Un SSD")[0], "Un ese ese de")
        self.assertEqual(speak("Un SSD", "qwen3")[0], "Un ese-ese-dé")


class Ssml(unittest.TestCase):
    def setUp(self):
        self.profile = synth.profile("legacy-refined")
        self.segments = prepare(SCRIPT, "windows")

    def test_offsets_point_to_each_word(self):
        document, offsets = ssml(self.segments, self.profile)
        words = " ".join(s["spoken"] for s in self.segments).split()
        self.assertEqual([document[o:o + len(w)] for o, w in zip(offsets, words)], words)
        self.assertEqual(document.count("contour="), 1)

    def test_special_characters_are_escaped(self):
        document, _ = ssml(prepare("AMD & Intel < NVIDIA."), self.profile)
        parseString(document)

    def test_missing_marks_fall_back(self):
        _, offsets = ssml(self.segments, self.profile)
        self.assertIsNone(visible_times(self.segments, offsets, [{"start": 0.1, "offset": offsets[0]}], 5))


class Profiles(unittest.TestCase):
    def test_all_profiles_are_complete(self):
        engines, presets = registry(), json.loads((SKILL / "voice/config/processing-presets.json").read_text(encoding="utf-8"))["presets"]
        found = synth.profiles()
        self.assertEqual(set(found), {"legacy-refined", "neo-loquendo", "tech-creator", "cinematic-tech", "dynamic-explainer"})
        for name, data in found.items():
            self.assertIn(data["engine"], engines)
            self.assertIn(data["preset"], presets)
            self.assertTrue((SKILL / "voice/profiles" / f"{name}.json").is_file())
            if "reference" in data:
                self.assertTrue((SKILL / "voice/profiles" / data["reference"]["wav"]).is_file(), name)

    def test_selection_persists_and_can_be_undone(self):
        with tempfile.TemporaryDirectory() as temp:
            copy, original = Path(temp) / "voice-defaults.json", synth.DEFAULTS
            shutil.copy(original, copy)
            data = json.loads(copy.read_text(encoding="utf-8"))
            copy.write_text(json.dumps({**data, "active_profile": None, "history": []}), encoding="utf-8")
            synth.DEFAULTS = copy
            try:
                if WINDOWS:
                    synth.select("legacy-refined")
                    self.assertEqual(synth.defaults()["active_profile"], "legacy-refined")
                    self.assertIsNone(json.loads(copy.read_text(encoding="utf-8"))["active_profile"], "los valores compartidos no deben cambiar")
                    self.assertIsNone(synth.restore())
                with self.assertRaises(VoiceError):
                    synth.restore()
                with self.assertRaises(VoiceError):
                    synth.select("no-existe")
            finally:
                synth.DEFAULTS = original

    def test_missing_model_is_reported_as_blocked(self):
        with self.assertRaisesRegex(VoiceError, "BLOQUEADO"):
            registry()["qwen3"].render([], {"model": "no-existe", "engine": "qwen3"}, Path("."), 5)

    def test_judge_penalizes_measured_faults(self):
        segments = prepare(SCRIPT)
        good = {"word_match": 1, "f0": {"median_hz": 110}, "wpm_speech": 175, "clipped_samples": 0, "click_candidates": 0, "sentences": [{"final_st": 5, "mean_st": 0}] + [{"final_st": -5, "mean_st": 0}] * 3}
        bad = {**good, "word_match": 0.8, "f0": {"median_hz": 250}, "sentences": [{"final_st": -5, "mean_st": 0}] * 4}
        voice = {"f0_range_hz": [90, 135]}
        self.assertEqual(synth.judge(good, segments, voice, [155, 175])[0], 0)
        cost, notes = synth.judge(bad, segments, voice, [155, 175])
        self.assertGreater(cost, 4)
        self.assertEqual(len(notes), 2)


@unittest.skipUnless(WINDOWS and LAB, "necesita la voz de Windows y el entorno de análisis")
class EndToEnd(unittest.TestCase):
    """Genera voz real con el motor de Windows y la valida."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.temp.name)
        cls.report = synth.speak([{"id": "uno", "text": SCRIPT}, {"id": "dos", "text": "La RTX 4070 Ti usa 12 GB de VRAM. ¿Te alcanza?"}], synth.profile("legacy-refined"), cls.folder)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_files_and_raw_copies_exist(self):
        for clip in self.report["clips"]:
            self.assertTrue((self.folder / clip["file"]).is_file())
            self.assertTrue((self.folder / clip["raw"]).is_file())

    def test_scenes_share_a_take_and_start_at_zero(self):
        self.assertEqual({c["raw"] for c in self.report["clips"]}, {"raw/uno-dos-raw.wav"})
        for clip in self.report["clips"]:
            self.assertLess(clip["words"][0]["start"], 0.2)

    def test_word_times_match_the_visible_text(self):
        for clip, text in zip(self.report["clips"], (SCRIPT, "La RTX 4070 Ti usa 12 GB de VRAM. ¿Te alcanza?")):
            self.assertEqual([w["text"] for w in clip["words"]], text.split())
            starts = [w["start"] for w in clip["words"]]
            self.assertEqual(starts, sorted(starts))
            self.assertLessEqual(clip["words"][-1]["end"], clip["seconds"] + 0.01)

    def test_same_raw_take_gives_identical_audio(self):
        results = []
        raw = {"solo": self.folder / "raw/uno-dos-raw.wav"}
        for run in ("x", "y"):
            synth.speak([{"id": "solo", "text": SCRIPT + " La RTX 4070 Ti usa 12 GB de VRAM. ¿Te alcanza?"}], synth.profile("neo-loquendo"), self.folder / run, raw_takes=raw)
            results.append((self.folder / run / "solo.wav").read_bytes())
        self.assertEqual(*results)

    def test_objective_checks_pass(self):
        from voice.scripts.validate_voice import validate
        for clip in validate(self.folder):
            failed = [c for c in clip["checks"] if not c["ok"] and c["rule"] != "palabras"]
            self.assertEqual(failed, [], clip["clip"])


@unittest.skipUnless(WINDOWS and LAB, "necesita la voz de Windows y el entorno de análisis")
class Pipeline(unittest.TestCase):
    """La etapa de voz de la skill usa el perfil y deja los archivos que esperan las demás etapas."""

    def test_studio_engine_writes_the_project_contract(self):
        sys.path.insert(0, str(SKILL / "scripts"))
        from media import synthesize_voice as stage

        class Fake:
            config = {"voice": {"engine": "auto", "voice_name": None, "pronunciation": {}}}
            warnings = []

            def warn(self, area, text):
                self.warnings.append(text)

        with tempfile.TemporaryDirectory() as temp:
            project = Fake()
            project.path = Path(temp)
            (project.path / "scripts").mkdir()
            beats = [{"id": "b01", "narration": "¿Cuánta VRAM necesitas?"}, {"id": "b02", "narration": ""}, {"id": "b03", "narration": "Con 8 GB alcanza."}]
            (project.path / "scripts/script.json").write_text(json.dumps({"beats": beats}), encoding="utf-8")
            result = stage.synthesize(project, "studio", "legacy-refined")
            self.assertEqual((result["engine"], result["voice"], list(result["beats"])), ("studio", "legacy-refined", ["b01", "b03"]))
            for name, beat in result["beats"].items():
                self.assertTrue((project.path / beat["file"]).is_file())
                self.assertEqual([w["text"] for w in beat["words"]], next(b["narration"] for b in beats if b["id"] == name).split())
            self.assertTrue((project.path / "audio/voice.json").is_file() and (project.path / "audio/voice-report.json").is_file())


if __name__ == "__main__":
    unittest.main()
