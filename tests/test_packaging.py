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
