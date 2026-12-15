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
