"""Tests for the v2.1 improvements."""

import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from main import organize, parse_max_depth
from src.classifier import classify, load_category_overrides


class TestCompoundExtensions(unittest.TestCase):
    def test_tarball_variants_are_archives(self):
        for name in ("a.tar.gz", "a.tar.bz2", "a.tar.xz", "a.tar.zst"):
            self.assertEqual(classify(Path(name)), "Archives", name)

    def test_compound_override_wins_over_single_suffix(self):
        overrides = {".tar.gz": "Backups", ".gz": "Archives"}
        self.assertEqual(classify(Path("a.tar.gz"), overrides), "Backups")

    def test_compound_override_does_not_capture_plain_gzip(self):
        overrides = {".tar.gz": "Backups"}
        self.assertEqual(classify(Path("a.gz"), overrides), "Archives")

    def test_bare_dot_extension_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "rules.json"
            config.write_text(json.dumps({".": "Other"}))
            with self.assertRaises(ValueError):
                load_category_overrides(config)


class TestMoreExtensions(unittest.TestCase):
    def test_common_download_formats(self):
        expected = {
            "book.azw3": "Documents", "clip.mts": "Videos",
            "song.wma": "Audio", "app.deb": "Archives",
            "setup.msi": "Archives", "script.lua": "Code",
            "build.kts": "Code", "comic.cbz": "Archives",
        }
        for name, category in expected.items():
            self.assertEqual(classify(Path(name)), category, name)


class TestArgumentValidation(unittest.TestCase):
    def test_negative_older_than_rejected_before_any_move(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "photo.jpg"
            target.write_text("x")
            with self.assertRaises(ValueError):
                organize(tmp, older_than=-1, quiet=True)
            self.assertTrue(target.exists())

    def test_negative_max_depth_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                organize(tmp, recursive=True, max_depth=-1, quiet=True)

    def test_parse_max_depth(self):
        self.assertEqual(parse_max_depth("0"), 0)
        self.assertEqual(parse_max_depth("3"), 3)
        for bad in ("-1", "deep", "1.5"):
            with self.assertRaises(Exception, msg=bad):
                parse_max_depth(bad)


class TestVanishedFile(unittest.TestCase):
    def test_missing_file_is_skipped_not_fatal_in_by_date_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "real.jpg"
            real.write_text("x")
            ghost = Path(tmp) / "ghost.jpg"
            with mock.patch("main.collect_files",
                            return_value=[ghost, real]):
                summary = organize(tmp, by_date=True, quiet=True)
            self.assertEqual(summary["moved"], 1)
            self.assertEqual(summary["skipped"], 1)
            self.assertTrue(summary["partial"])


class TestDuplicatesHardening(unittest.TestCase):
    def test_empty_files_are_not_duplicates(self):
        from src.duplicates import find_duplicates
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for name in ("a.txt", "b.txt"):
                path = Path(tmp) / name
                path.write_bytes(b"")
                paths.append(path)
            self.assertEqual(find_duplicates(paths), [])

    def test_missing_file_does_not_crash_detection(self):
        from src.duplicates import find_duplicates
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "real.txt"
            real.write_text("same")
            twin = Path(tmp) / "twin.txt"
            twin.write_text("same")
            groups = find_duplicates([real, twin, Path(tmp) / "gone.txt"])
            self.assertEqual(groups, [[real, twin]])


class TestAtomicManifest(unittest.TestCase):
    def test_write_leaves_no_temp_file_and_round_trips(self):
        from src.manifest import build_manifest, read_manifest, write_manifest
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = build_manifest("20270101_000800_000001", root,
                                      False, [], [], {})
            path = write_manifest(root, manifest)
            self.assertTrue(path.exists())
            self.assertEqual(list(root.glob(".*.tmp")), [])
            self.assertEqual(read_manifest(path)["run_id"],
                             "20270101_000800_000001")


if __name__ == "__main__":
    unittest.main()
