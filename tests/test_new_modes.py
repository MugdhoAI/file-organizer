import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from main import organize


def make_file(directory, name, content="x", mtime=None):
    path = Path(directory) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


class TestByDate(unittest.TestCase):
    def test_sorts_into_year_month_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            stamp = datetime(2025, 3, 14, 12, 0).timestamp()
            make_file(tmp, "photo.jpg", mtime=stamp)
            make_file(tmp, "notes.txt", mtime=datetime(2026, 12, 1, 12, 0).timestamp())
            summary = organize(tmp, by_date=True, quiet=True)
            self.assertEqual(summary["moved"], 2)
            self.assertTrue((Path(tmp) / "2025" / "03" / "photo.jpg").exists())
            self.assertTrue((Path(tmp) / "2026" / "12" / "notes.txt").exists())
            self.assertEqual(summary["by_category"], {"2025/03": 1, "2026/12": 1})

    def test_recursive_run_skips_year_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            stamp = datetime(2025, 3, 14, 12, 0).timestamp()
            make_file(tmp, "photo.jpg", mtime=stamp)
            organize(tmp, by_date=True, quiet=True)
            summary = organize(tmp, by_date=True, recursive=True, quiet=True)
            self.assertEqual(summary["moved"], 0)
            self.assertTrue((Path(tmp) / "2025" / "03" / "photo.jpg").exists())


if __name__ == "__main__":
    unittest.main()


class TestFindDuplicates(unittest.TestCase):
    def test_groups_identical_content(self):
        from src.duplicates import find_duplicates
        with tempfile.TemporaryDirectory() as tmp:
            a = make_file(tmp, "a.txt", "same content")
            b = make_file(tmp, "sub/b.txt", "same content")
            make_file(tmp, "c.txt", "different!")
            make_file(tmp, "d.txt", "same contenX")
            groups = find_duplicates(sorted(Path(tmp).rglob("*.txt")))
            self.assertEqual(groups, [[a, b]])

    def test_no_duplicates_returns_empty(self):
        from src.duplicates import find_duplicates
        with tempfile.TemporaryDirectory() as tmp:
            make_file(tmp, "a.txt", "one")
            make_file(tmp, "b.txt", "two")
            self.assertEqual(find_duplicates(sorted(Path(tmp).glob("*.txt"))), [])


class TestDuplicatesReport(unittest.TestCase):
    def test_report_lists_groups_and_still_organizes(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_file(tmp, "a.txt", "same content")
            make_file(tmp, "b.txt", "same content")
            make_file(tmp, "c.txt", "unique")
            summary = organize(tmp, quiet=True, duplicates="report")
            self.assertEqual(summary["duplicates"], [["a.txt", "b.txt"]])
            self.assertEqual(summary["moved"], 3)

    def test_unknown_mode_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                organize(tmp, quiet=True, duplicates="delete")


class TestDuplicatesSkip(unittest.TestCase):
    def test_skip_leaves_later_copies_in_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_file(tmp, "a.txt", "same content")
            make_file(tmp, "b.txt", "same content")
            summary = organize(tmp, quiet=True, duplicates="skip")
            self.assertEqual(summary["moved"], 1)
            self.assertTrue((Path(tmp) / "Documents" / "a.txt").exists())
            self.assertTrue((Path(tmp) / "b.txt").exists())


class TestDuplicatesQuarantine(unittest.TestCase):
    def test_quarantine_sorts_later_copies_into_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_file(tmp, "a.txt", "same content")
            make_file(tmp, "b.txt", "same content")
            summary = organize(tmp, quiet=True, duplicates="quarantine")
            self.assertEqual(summary["moved"], 2)
            self.assertTrue((Path(tmp) / "Documents" / "a.txt").exists())
            self.assertTrue((Path(tmp) / "Duplicates" / "b.txt").exists())
            again = organize(tmp, quiet=True, recursive=True,
                             duplicates="quarantine")
            self.assertEqual(again["moved"], 0)


class TestCopyMode(unittest.TestCase):
    def test_copy_keeps_original_and_undo_removes_copy(self):
        from main import undo_last_run
        with tempfile.TemporaryDirectory() as tmp:
            make_file(tmp, "photo.jpg", "image bytes")
            summary = organize(tmp, quiet=True, copy=True)
            self.assertEqual(summary["moved"], 1)
            self.assertTrue((Path(tmp) / "photo.jpg").exists())
            self.assertTrue((Path(tmp) / "Images" / "photo.jpg").exists())
            undone = undo_last_run(tmp)
            self.assertEqual(undone["undone"], 1)
            self.assertTrue((Path(tmp) / "photo.jpg").exists())
            self.assertFalse((Path(tmp) / "Images" / "photo.jpg").exists())


class TestCleanupEmpty(unittest.TestCase):
    def test_removes_folders_emptied_by_recursive_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_file(tmp, "inbox/deep/photo.jpg", "image")
            make_file(tmp, "keep/readme.txt", "stay")
            (Path(tmp) / "keep" / ".hidden").mkdir()
            summary = organize(tmp, quiet=True, recursive=True,
                               cleanup_empty=True,
                               exclude=["readme.txt"])
            self.assertEqual(summary["removed_folders"], 2)
            self.assertFalse((Path(tmp) / "inbox").exists())
            self.assertTrue((Path(tmp) / "keep").exists())
            self.assertTrue((Path(tmp) / "Images" / "photo.jpg").exists())

    def test_cleanup_is_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_file(tmp, "inbox/photo.jpg", "image")
            organize(tmp, quiet=True, recursive=True)
            self.assertTrue((Path(tmp) / "inbox").exists())
