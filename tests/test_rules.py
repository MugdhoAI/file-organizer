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


class TestNameRules(unittest.TestCase):
    def test_name_rule_matches_case_insensitively(self):
        from src.classifier import match_name_rules
        rules = [{"pattern": "^invoice", "category": "Invoices"}]
        self.assertEqual(
            match_name_rules(Path("Invoice_2026.pdf"), rules), "Invoices")
        self.assertIsNone(match_name_rules(Path("photo.jpg"), rules))

    def test_first_matching_name_rule_wins(self):
        from src.classifier import match_name_rules
        rules = [
            {"pattern": "report", "category": "Reports"},
            {"pattern": ".*", "category": "Everything"},
        ]
        self.assertEqual(
            match_name_rules(Path("report.pdf"), rules), "Reports")

    def test_bad_regex_is_rejected_at_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "Bad regex"):
                load_rules_config(write_config(Path(tmp), {
                    "name_rules": [{"pattern": "[unclosed",
                                    "category": "Broken"}]}))

    def test_name_rule_category_cannot_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "plain folder name"):
                load_rules_config(write_config(Path(tmp), {
                    "name_rules": [{"pattern": "x",
                                    "category": "../Escaped"}]}))


class TestSizeRules(unittest.TestCase):
    def test_size_rule_bounds_are_inclusive(self):
        from src.classifier import match_size_rules
        rules = [{"min_bytes": 100, "max_bytes": 200, "category": "Medium"}]
        self.assertEqual(match_size_rules(100, rules), "Medium")
        self.assertEqual(match_size_rules(200, rules), "Medium")
        self.assertIsNone(match_size_rules(99, rules))
        self.assertIsNone(match_size_rules(201, rules))

    def test_size_rule_without_bounds_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "needs min_bytes"):
                load_rules_config(write_config(Path(tmp), {
                    "size_rules": [{"category": "Anything"}]}))

    def test_inverted_size_range_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "can never match"):
                load_rules_config(write_config(Path(tmp), {
                    "size_rules": [{"min_bytes": 200, "max_bytes": 100,
                                    "category": "Never"}]}))


class TestRulePrecedence(unittest.TestCase):
    RULES = {
        "extensions": {".pdf": "Documents"},
        "name_rules": [{"pattern": "^invoice", "category": "Invoices"}],
        "size_rules": [{"min_bytes": 1000, "category": "Large Files"}],
    }

    def test_name_rule_beats_size_and_extension(self):
        from src.classifier import classify_with_rules
        self.assertEqual(
            classify_with_rules(Path("invoice.pdf"), self.RULES, 5000),
            "Invoices")

    def test_size_rule_beats_extension(self):
        from src.classifier import classify_with_rules
        self.assertEqual(
            classify_with_rules(Path("report.pdf"), self.RULES, 5000),
            "Large Files")

    def test_extension_used_when_nothing_else_matches(self):
        from src.classifier import classify_with_rules
        self.assertEqual(
            classify_with_rules(Path("report.pdf"), self.RULES, 10),
            "Documents")

    def test_organize_applies_full_rules(self):
        from main import organize
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "invoice_1.pdf").write_text("x")
            (root / "big.bin").write_text("x" * 2000)
            summary = organize(str(root), quiet=True, rules=self.RULES)
            self.assertEqual(summary["by_category"],
                             {"Invoices": 1, "Large Files": 1})


class TestRulesRecursiveSkip(unittest.TestCase):
    def test_recursive_run_leaves_rule_folders_alone(self):
        from main import organize
        rules = {
            "extensions": {},
            "name_rules": [{"pattern": "^invoice", "category": "Invoices"}],
            "size_rules": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "invoice_1.pdf").write_text("x")
            organize(str(root), quiet=True, rules=rules)
            summary = organize(str(root), quiet=True, recursive=True,
                               rules=rules)
            self.assertEqual(summary["moved"], 0)
            self.assertTrue((root / "Invoices" / "invoice_1.pdf").exists())


class TestExampleConfig(unittest.TestCase):
    def test_shipped_example_config_loads(self):
        example = Path(__file__).resolve().parent.parent / "examples" / "rules.json"
        rules = load_rules_config(example)
        self.assertEqual(rules["extensions"][".nef"], "Images")
        self.assertEqual(len(rules["name_rules"]), 2)
        self.assertEqual(rules["size_rules"][0]["category"], "Large Files")


class TestHumanSizes(unittest.TestCase):
    def test_parse_size_units(self):
        from src.classifier import parse_size
        self.assertEqual(parse_size(2048), 2048)
        self.assertEqual(parse_size("512KB"), 512 * 1024)
        self.assertEqual(parse_size("100 MB"), 100 * 1024 ** 2)
        self.assertEqual(parse_size("1.5GB"), int(1.5 * 1024 ** 3))
        with self.assertRaises(ValueError):
            parse_size("lots")

    def test_size_rule_accepts_human_sizes(self):
        with tempfile.TemporaryDirectory() as tmp:
            rules = load_rules_config(write_config(Path(tmp), {
                "size_rules": [{"min_size": "100MB",
                                "category": "Large Files"}]}))
            self.assertEqual(
                rules["size_rules"][0]["min_bytes"], 100 * 1024 ** 2)
