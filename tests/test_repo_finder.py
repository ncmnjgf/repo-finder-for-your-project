import datetime as dt
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import repo_finder as rf


class FakeAPI:
    def repo(self, name):
        return {"full_name": name, "html_url": "https://github.com/" + name,
                "pushed_at": dt.datetime.now(rf.UTC).isoformat(),
                "license": {"spdx_id": "MIT"}, "archived": False}

    def search(self, term, language):
        return [self.repo("example/" + term)]


class FinderTests(unittest.TestCase):
    def test_empty_and_missing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(rf.inspect_project(d)["stacks"], [])
            with self.assertRaises(ValueError):
                rf.inspect_project(Path(d) / "missing")

    def test_monorepo_and_ignored_files(self):
        with tempfile.TemporaryDirectory(prefix="project space ") as d:
            root = Path(d)
            (root / "package.json").write_text(json.dumps({"devDependencies": {"vitest": "1"}}))
            (root / "tsconfig.json").write_text("{}")
            (root / "go.mod").write_text("module example")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "bad.rs").write_text("")
            (root / ".env").write_text("DO_NOT_READ=secret")
            info = rf.inspect_project(root)
            self.assertEqual(info["stacks"], ["Go", "TypeScript"])
            self.assertIn("vitest", info["dependencies"])
            self.assertNotIn("Rust", info["stacks"])
            result = rf.recommend(info, FakeAPI(), "testing")
            self.assertEqual(result, {})

    def test_health_unknown_and_archived(self):
        self.assertEqual(rf.health({})["rating"], "uncertain")
        self.assertEqual(rf.health({"archived": True})["rating"], "low")
        self.assertEqual(rf.health({"pushed_at": "2000-01-01T00:00:00Z"})["rating"], "low")

    def test_recommendation_and_report(self):
        info = {"stacks": ["Python"], "dependencies": [], "markers": []}
        picks = rf.recommend(info, FakeAPI(), "testing")
        self.assertEqual(picks["testing"]["pick"]["repo"], "pytest-dev/pytest")
        self.assertIn("Next step", rf.render(picks))
        self.assertNotIn("llm-usage", rf.recommend(info, FakeAPI()))

    def test_invalid_and_unavailable(self):
        with self.assertRaises(ValueError):
            rf.slug("../../anything")
        with self.assertRaises(ValueError):
            rf.recommend({}, FakeAPI(), "unknown")
        with patch.object(rf.urllib.request, "urlopen", side_effect=OSError()):
            with self.assertRaises(RuntimeError):
                rf.GitHub().repo("example/project")

    def test_fetch_cancelled_and_existing(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(rf, "confirm", return_value=False):
                self.assertEqual(rf.fetch("example/project", "tool", d, FakeAPI())["status"], "cancelled")
            self.assertFalse((Path(d) / "external-repos").exists())
            dest = Path(d) / "external-repos" / "example--project"
            dest.mkdir(parents=True)
            with self.assertRaises(ValueError):
                rf.fetch("example/project", "tool", d, FakeAPI())

    def test_audit_explicit_only(self):
        result = rf.audit({"links": ["example/project"]}, FakeAPI())
        self.assertEqual(result["repositories"][0]["license"], "MIT")

    def test_scan_limit(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(4):
                (Path(d) / str(i)).touch()
            self.assertTrue(rf.inspect_project(d, limit=2)["truncated"])

    def test_no_deployment_without_application(self):
        info = {"stacks": ["Python"], "dependencies": [], "markers": []}
        self.assertNotIn("deployment", rf.recommend(info, FakeAPI()))
        self.assertIn("deployment", rf.recommend(info, FakeAPI(), "deployment"))

    def test_application_and_library_signals(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "app.py").write_text("")
            (root / "requirements.txt").write_text("fastapi")
            info = rf.inspect_project(root)
            self.assertIn("application", info["signals"])
            self.assertIn("deployment", rf.recommend(info, FakeAPI()))

    def test_builtin_unittest_prevents_extra_test_dependency(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "test_sample.py").write_text("import unittest\n")
            info = rf.inspect_project(d)
            self.assertNotIn("testing", rf.recommend(info, FakeAPI()))

    def test_missing_canonical_never_selects_lookalike(self):
        api = FakeAPI()
        with patch.object(api, "repo", side_effect=LookupError()):
            with patch.object(api, "search") as search:
                info = {"stacks": ["Python"], "dependencies": [], "markers": []}
                self.assertEqual(rf.recommend(info, api, "testing"), {})
                search.assert_not_called()

    def test_copyleft_is_flagged(self):
        h = rf.health({"license": {"spdx_id": "GPL-3.0-only"}})
        self.assertTrue(any("copyleft" in r for r in h["reasons"]))

    def test_compare_has_fit_activity_and_license(self):
        table = rf.compare(["example/one", "example/two"],
                           {"stacks": ["Python"]}, FakeAPI())
        self.assertIn("Last push", table)
        self.assertIn("MIT", table)

    def test_library_docs_are_optional(self):
        info = {"stacks": ["Python"], "dependencies": [], "markers": [],
                "signals": ["library"]}
        self.assertIn("documentation", rf.recommend(info, FakeAPI()))

    def test_unknown_metadata_is_not_good(self):
        self.assertEqual(rf.health({"license": {"spdx_id": "NOASSERTION"}})["license"], "unknown")
        self.assertEqual(rf.health({"pushed_at": "invalid"})["rating"], "uncertain")

    def test_repository_metadata_cached_after_rename(self):
        api = rf.GitHub()
        with patch.object(api, "get", return_value={"full_name": "new/name"}) as get:
            self.assertEqual(api.repo("old/name"), api.repo("new/name"))
            get.assert_called_once()

    def test_sample_plan_offline(self):
        sample = Path(__file__).resolve().parents[1] / "examples" / "python-app"
        output = io.StringIO()
        with patch.object(rf, "GitHub", FakeAPI), contextlib.redirect_stdout(output):
            self.assertEqual(rf.main(["plan", "--project", str(sample)]), 0)
        self.assertIn("Repository recommendations", output.getvalue())
        self.assertIn("Deployment", output.getvalue())

    def test_future_push_is_unknown(self):
        self.assertEqual(rf.health({"pushed_at": "2999-01-01T00:00:00Z"})["rating"],
                         "uncertain")

    def test_manifest_dependencies_exclude_descriptions(self):
        content = '[project]\nname = "openai-example"\ndependencies = ["fastapi>=1", "pytest"]\n'
        self.assertEqual(rf.manifest_dependencies("pyproject.toml", content),
                         {"fastapi", "pytest"})

    def test_manifest_dependency_formats(self):
        self.assertEqual(rf.manifest_dependencies("Gemfile", 'gem "rspec"\n'), {"rspec"})
        self.assertEqual(rf.manifest_dependencies("go.mod", "require github.com/a/testify v1.0.0"),
                         {"github.com/a/testify"})


if __name__ == "__main__":
    unittest.main()
