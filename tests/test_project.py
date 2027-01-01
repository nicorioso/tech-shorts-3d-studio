"""Proyecto, configuración, esquemas, argumentos, catálogo, reanudación y protección contra sobrescritura."""
import json
import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor

from support import FIXTURES, SCRIPTS, SKILL, TempCase, fresh, mini_script, script

from asset_catalog import Catalog
from common.config import deep_merge, list_styles, load_config, load_profile, load_safe_zone, load_style
from common.paths import StudioError, ensure_inside, read_json, slugify, write_json, write_versioned
from common.project import Project, summarize
from common.validation import load_schema, require_valid, validate
from parse_request import parse
from validate_project import check_skill, frontmatter


class Creation(TempCase):
    def test_creates_structure_with_spaces_and_accents(self):
        project = Project.create("¿Cómo funciona la memoria RAM?", root=str(self.folder))
        self.assertEqual(project.slug, "como-funciona-la-memoria-ram")
        for name in ("research", "scripts", "storyboard", "renders", "exports", "publishing", "logs"):
            self.assertTrue((project.path / name).is_dir(), name)
        self.assertEqual(project.manifest["stages"]["render"]["state"], "PENDING")

    def test_never_overwrites_an_existing_project(self):
        Project.create("Repetido", root=str(self.folder))
        with self.assertRaisesRegex(StudioError, "Ya existe"):
            Project.create("Repetido", root=str(self.folder))

    def test_dry_run_leaves_no_files(self):
        script("project_manager.py", "--root", self.folder, "create", "Solo simulación", "--dry-run")
        self.assertFalse((self.folder / "output" / "solo-simulacion").exists())

    def test_root_is_accepted_after_the_subcommand(self):
        script("project_manager.py", "create", "Raíz al final", "--root", self.folder)
        self.assertTrue((self.folder / "output" / "raiz-al-final").is_dir())

    def test_create_from_every_example(self):
        for example in ("ram-explainer", "gpu-comparison", "tech-news"):
            script("project_manager.py", "--root", self.folder, "create", "--from", example, "--slug", example)
            project = Project.open(example, str(self.folder))
            self.assertEqual(project.manifest["stages"]["brief"]["state"], "COMPLETED")
            self.assertTrue((project.path / "scripts/script.json").is_file())

    def test_rejects_paths_outside_the_project(self):
        with self.assertRaises(StudioError):
            ensure_inside(self.folder / ".." / "fuera", self.folder)
        self.assertEqual(slugify("../../etc/passwd"), "etc-passwd")

    def test_output_can_live_outside_onedrive(self):
        target = self.folder / "otra salida"
        script("project_manager.py", "create", "Fuera", env={"TECH_SHORTS_OUTPUT": str(target)})
        self.assertTrue((target / "fuera" / "manifest.json").is_file())


class Resume(TempCase):
    def setUp(self):
        self.project = Project.create(self.id().split(".")[-1], root=str(self.folder))

    def test_detects_changed_and_missing_outputs(self):
        output = self.project.path / "scripts" / "script.md"
        output.write_text("uno", encoding="utf-8")
        self.project.set_stage("script", "COMPLETED", outputs=[output])
        self.project.set_stage("storyboard", "COMPLETED")
        self.assertEqual(self.project.verify_stages(), [])
        output.write_text("dos", encoding="utf-8")
        self.assertTrue(self.project.verify_stages())
        states = {k: v["state"] for k, v in Project.open(self.project.slug, str(self.folder)).manifest["stages"].items()}
        self.assertEqual((states["script"], states["storyboard"]), ("NEEDS_REVIEW", "NEEDS_REVIEW"))

    def test_interrupted_stage_returns_to_pending(self):
        self.project.set_stage("render", "RUNNING")
        script("project_manager.py", "--root", self.folder, "resume", self.project.slug)
        self.assertEqual(Project.open(self.project.slug, str(self.folder)).manifest["stages"]["render"]["state"], "PENDING")

    def test_next_stage_skips_finished_work(self):
        self.project.set_stage("brief", "COMPLETED")
        self.project.set_stage("research", "SKIPPED")
        self.assertEqual(self.project.next_stage(), "script")

    def test_final_render_needs_authorization(self):
        self.assertFalse(self.project.is_authorized("render:final"))
        self.project.authorize("render:final", "prueba")
        self.assertTrue(self.project.is_authorized("render:final"))
        self.assertFalse(self.project.is_authorized("render:cinematic"))

    def test_failure_note_is_one_line(self):
        note = summarize("e1: falló:\nTraceback (most recent call last):\n  File x\nmodulo.TargetError: sin pieza\n\nError: script failed")
        self.assertEqual(note, "e1: falló · modulo.TargetError: sin pieza")

    def test_versioned_write_keeps_the_previous_text(self):
        target = self.project.path / "scripts" / "nota.md"
        write_versioned(target, "uno")
        write_versioned(target, "dos")
        self.assertEqual(target.read_text(encoding="utf-8"), "dos")
        self.assertTrue(any("uno" == p.read_text(encoding="utf-8") for p in target.parent.rglob("nota*") if p != target))


class Configuration(unittest.TestCase):
    def test_all_styles_profiles_and_zones_load(self):
        self.assertGreaterEqual(len(list_styles()), 4)
        for style in list_styles():
            self.assertIn("palette", load_style(style))
        for profile in ("draft", "preview", "final", "cinematic"):
            data = load_profile(profile)
            self.assertAlmostEqual(data["width"] / data["height"], 9 / 16, places=3)
            self.assertEqual(data["requires_authorization"], profile in ("final", "cinematic"))
        for zone in ("tiktok", "shorts", "reels", "combined"):
            self.assertGreater(load_safe_zone(zone)["bottom"], 0)

    def test_invalid_values_are_rejected(self):
        for wrong in ({"video": {"fps": 0}}, {"video": {"width": 1920}}, {"style": "inexistente"}):
            with self.assertRaises(StudioError, msg=str(wrong)):
                load_config(wrong)

    def test_merge_does_not_modify_the_base(self):
        base = {"a": {"b": 1}}
        self.assertEqual(deep_merge(base, {"a": {"c": 2}}), {"a": {"b": 1, "c": 2}})
        self.assertEqual(base, {"a": {"b": 1}})


class Schemas(unittest.TestCase):
    def test_examples_and_templates_match_their_schemas(self):
        kinds = {"sources.json": "sources", "script.json": "script", "scenes_draft.json": "scenes", "publishing.json": "publishing"}
        for name, schema in kinds.items():
            for path in (SKILL / "examples").glob(f"*/{name}"):
                require_valid(read_json(path), schema, str(path))
        require_valid(read_json(SKILL / "templates" / "timeline.json"), "timeline")
        for name in ("script.json", "sources.json"):
            require_valid(read_json(SKILL / "templates" / name), name[:-5])
        scene = read_json(SKILL / "templates" / "scene.json")
        require_valid({"schema_version": 1, "fps": 30, "style": "tech-cinematic", "scenes": [scene]}, "scenes")
        require_valid(read_json(SKILL / "templates" / "project.json"), "project")

    def test_reports_location_of_each_error(self):
        broken = fresh(mini_script())
        del broken["beats"][0]["visual"]
        broken["beats"][1]["section"] = "intro"
        errors = " ".join(validate(broken, load_schema("script")))
        self.assertIn("beats[0]", errors)
        self.assertIn("beats[1]", errors)

    def test_fact_check_blocks_unverified_claims(self):
        from editorial.fact_check import check
        claim = {"id": "c01", "claim": "x", "kind": "rumor", "confidence": "high", "status": "pending", "sources": []}
        text = fresh(mini_script())
        text["beats"][0]["claims"] = ["c01", "c99"]
        found = check({"claims": [claim]}, text)
        self.assertEqual(sum(level == "ERROR" for level, *_ in found), 2)
        self.assertIn("WARNING", [level for level, *_ in found])


class Requests(TempCase):
    def test_modes_options_and_natural_language(self):
        cases = {"ideas sobre hardware": "ideas", 'full "Por qué la RAM importa" --duration 30': "full", "inspect ./modelo.blend": "inspect", "qa mi-video": "qa", "doctor": "doctor", "resume mi-video": "resume",
                 "Crea un Short de 45 segundos explicando la RAM": "full", "Escribe un guion sobre procesadores": "script"}
        for text, mode in cases.items():
            self.assertEqual(parse(text)["mode"], mode, text)

    def test_natural_requests_from_the_evaluations(self):
        modes = "full research inspect animate resume full edit ideas script storyboard model publish-pack full".split()
        cases = [c for c in json.loads((SKILL / "tests" / "skill-evals.json").read_text(encoding="utf-8"))["cases"] if c["category"] == "should_trigger"]
        self.assertEqual([parse(c["prompt"])["mode"] for c in cases], modes)

    def test_standard_input_is_utf8(self):
        command = [sys.executable, str(SCRIPTS / "parse_request.py"), "--stdin"]
        result = subprocess.run(command, input="Genera una animación de una memoria RAM".encode(), capture_output=True, timeout=30)
        self.assertEqual(json.loads(result.stdout)["target"], "Genera una animación de una memoria RAM")

    def test_missing_dependency_exits_with_its_own_code(self):
        script("blender_run.py", "model", "ram", "--root", self.folder, code=4, env={"BLENDER_BIN": str(self.folder / "no.exe")})

    def test_bad_arguments_exit_with_usage_code(self):
        script("produce.py", code=2)
        script("project_manager.py", "create", "x", "--fps", "muchos", code=2)

    def test_every_script_has_help(self):
        names = [p.relative_to(SCRIPTS).as_posix() for p in SCRIPTS.rglob("*.py") if p.parent.name not in ("common", "blender", "generators") and p.name != "__init__.py"]
        with ThreadPoolExecutor(6) as pool:
            for name, result in zip(names, pool.map(lambda n: script(n, "--help"), names)):
                self.assertIn("usage", result.stdout, name)


class Assets(TempCase):
    def add(self, name, text, **extra):
        source = self.folder / f"{name}.obj"
        source.write_text(text, encoding="utf-8")
        return Catalog(str(self.folder)).add(source, name=name, category="prueba", origin="propio", **{"license": "CC0", **extra})

    def test_duplicates_licenses_and_integrity(self):
        first, created = self.add("cubo", "v 0 0 0")
        self.assertTrue(created)
        again, created = self.add("copia", "v 0 0 0")
        self.assertFalse(created)
        self.assertEqual(first["id"], again["id"])
        with self.assertRaises(StudioError):
            self.add("dudoso", "v 1 1 1", license="desconocida")
        catalog = Catalog(str(self.folder))
        self.assertEqual(catalog.verify(), [])
        catalog.path(first).write_text("v 9 9 9", encoding="utf-8")
        self.assertTrue(catalog.verify())

    def test_simultaneous_additions_are_all_kept(self):
        before = len(Catalog(str(self.folder)).assets)
        with ThreadPoolExecutor(6) as pool:
            list(pool.map(lambda i: self.add(f"pieza{i}", f"v {i} 2 3"), range(12)))
        self.assertEqual(len(Catalog(str(self.folder)).assets), before + 12)


class Skill(unittest.TestCase):
    def test_skill_is_consistent(self):
        self.assertEqual(check_skill(), [])

    def test_frontmatter_and_size(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertEqual(frontmatter(text)["name"], "tech-shorts-3d-studio")
        self.assertLess(len(text.splitlines()), 300)
        self.assertIn("$ARGUMENTS", text)
        self.assertIn("${CLAUDE_SKILL_DIR}", text)

    def test_evals_have_the_required_mix(self):
        cases = read_json(SKILL / "tests" / "skill-evals.json")["cases"]
        count = {}
        for case in cases:
            count[case["category"]] = count.get(case["category"], 0) + 1
            self.assertTrue(case["prompt"] and case["expected"], case["id"])
        for name, minimum in {"should_trigger": 10, "should_not_trigger": 10, "ambiguous": 5, "missing_dependency": 5, "production_error": 5}.items():
            self.assertGreaterEqual(count.get(name, 0), minimum, name)


if __name__ == "__main__":
    unittest.main()
