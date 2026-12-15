try:
    import tomllib
except ModuleNotFoundError:
    tomllib = None
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(tomllib, "tomllib needs Python 3.11+")
class TestPyproject(unittest.TestCase):
    def test_project_metadata_and_console_script(self):
        data = tomllib.loads((ROOT / "pyproject.toml").read_text())
        self.assertEqual(data["project"]["name"], "file-organizer")
        self.assertEqual(
            data["project"]["scripts"]["file-organizer"], "main:main")
        self.assertIn("main", data["tool"]["setuptools"]["py-modules"])
        self.assertIn("src", data["tool"]["setuptools"]["packages"])


if __name__ == "__main__":
    unittest.main()


class TestJsonOutput(unittest.TestCase):
    def test_json_flag_prints_only_the_summary(self):
        import io
        import json
        import sys
        import tempfile
        from contextlib import redirect_stdout
        from unittest import mock

        import main as organizer

        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "photo.jpg").write_text("image")
            out = io.StringIO()
            with mock.patch.object(
                    sys, "argv",
                    ["main.py", "--path", tmp, "--json"]), \
                    redirect_stdout(out):
                organizer.main()
            summary = json.loads(out.getvalue())
            self.assertEqual(summary["moved"], 1)
            self.assertEqual(summary["by_category"], {"Images": 1})


class TestExitCodes(unittest.TestCase):
    def test_partial_run_exits_with_code_2(self):
        import sys
        import tempfile
        from unittest import mock

        import main as organizer

        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "photo.jpg").write_text("image")
            real_move = organizer.move_file

            def flaky(*args, **kwargs):
                raise PermissionError("denied")

            with mock.patch.object(organizer, "move_file", flaky), \
                    mock.patch.object(
                        sys, "argv",
                        ["main.py", "--path", tmp, "--quiet"]):
                with self.assertRaises(SystemExit) as ctx:
                    organizer.main()
            self.assertEqual(ctx.exception.code, 2)
            self.assertIsNotNone(real_move)


class TestVersion(unittest.TestCase):
    def test_version_matches_pyproject(self):
        import main as organizer

        text = (ROOT / "pyproject.toml").read_text()
        declared = next(
            line.split('"')[1] for line in text.splitlines()
            if line.startswith("version ="))
        self.assertEqual(organizer.__version__, declared)
