import json
import tempfile
import unittest
from pathlib import Path

from src.classifier import load_rules_config


def write_config(root: Path, data) -> Path:
    path = root / "rules.json"
    path.write_text(json.dumps(data))
    return path


class TestLoadRulesConfig(unittest.TestCase):
    def test_flat_legacy_config_still_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            rules = load_rules_config(write_config(Path(tmp), {".nef": "Images"}))
            self.assertEqual(rules["extensions"], {".nef": "Images"})
            self.assertEqual(rules["name_rules"], [])

    def test_structured_config_loads_all_rule_kinds(self):
        with tempfile.TemporaryDirectory() as tmp:
            rules = load_rules_config(write_config(Path(tmp), {
                "extensions": {".NEF": "Images"},
                "name_rules": [{"pattern": "^invoice", "category": "Invoices"}],
                "size_rules": [{"min_bytes": 100, "category": "Large Files"}],
            }))
            self.assertEqual(rules["extensions"], {".nef": "Images"})
            self.assertEqual(len(rules["name_rules"]), 1)
            self.assertEqual(len(rules["size_rules"]), 1)

    def test_unknown_key_is_rejected_with_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "Unknown rule keys"):
                load_rules_config(write_config(
                    Path(tmp), {"extensions": {}, "extenions": {}}))

    def test_bad_extension_in_structured_config_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "must start with a dot"):
                load_rules_config(write_config(
                    Path(tmp), {"extensions": {"nef": "Images"}}))


if __name__ == "__main__":
    unittest.main()
