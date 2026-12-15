"""
Unit tests for the file organizer: classification, collision handling,
file moves, and full organize() runs, including dry run, hidden files,
recursive mode, and repeated runs in one process.

Run from the repo root with:
    python -m unittest discover tests
"""

import argparse
import io
import logging
import os
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from main import (
    __version__,
    collect_files,
    main,
    organize,
    parse_older_than,
    parse_undo_moves,
    undo_last_run,
)
from src.classifier import (
    CATEGORIES,
    CATEGORY_MAP,
    classify,
    load_category_overrides,
)
from src.mover import move_file, resolve_destination


def make_file(directory: Path, name: str, content: str = "x") -> Path:
    path = directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


class TestClassify(unittest.TestCase):
    def test_known_extensions(self):
        cases = {
            "photo.jpg": "Images", "shot.PNG": "Images", "icon.svg": "Images",
            "report.pdf": "Documents", "notes.txt": "Documents",
            "sheet.xlsx": "Documents", "data.csv": "Documents",
            "clip.mp4": "Videos", "movie.mkv": "Videos",
            "song.mp3": "Audio", "track.flac": "Audio",
            "backup.zip": "Archives", "archive.tar.gz": "Archives",
            "script.py": "Code", "app.ts": "Code", "page.html": "Code",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(classify(Path(name)), expected)

    def test_new_extensions_added_to_map(self):
        cases = {
            "pic.bmp": "Images", "pic.tiff": "Images", "book.epub": "Documents",
            "clip.webm": "Videos", "podcast.ogg": "Audio",
            "bundle.tar.xz": "Archives", "app.go": "Code", "query.sql": "Code",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(classify(Path(name)), expected)

    def test_more_extensions_added_to_map(self):
        cases = {
            "photo.avif": "Images", "photo.jfif": "Images",
            "clip.m4v": "Videos", "clip.3gp": "Videos",
            "sound.aiff": "Audio", "audiobook.m4b": "Audio",
            "pack.zst": "Archives", "pack.tgz": "Archives",
            "notebook.ipynb": "Code", "app.swift": "Code",
            "main.kt": "Code",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(classify(Path(name)), expected)

    def test_unknown_extension_falls_back_to_other(self):
        self.assertEqual(classify(Path("weird.xyz")), "Other")

    def test_no_extension_falls_back_to_other(self):
        self.assertEqual(classify(Path("Makefile")), "Other")

    def test_extension_match_is_case_insensitive(self):
        self.assertEqual(classify(Path("PHOTO.JPG")), "Images")

    def test_categories_cover_every_mapped_value(self):
        self.assertEqual(set(CATEGORIES), set(CATEGORY_MAP.values()) | {"Other"})


class TestCategoryOverrides(unittest.TestCase):
    def test_load_overrides_from_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "rules.json"
            config.write_text('{".nef": "Images", ".blend": "Code"}')
            self.assertEqual(
                load_category_overrides(config),
                {".nef": "Images", ".blend": "Code"},
            )

    def test_load_overrides_lowercases_extensions(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "rules.json"
            config.write_text('{".NEF": "Images"}')
            self.assertEqual(
                load_category_overrides(config), {".nef": "Images"}
            )

    def test_load_overrides_rejects_non_object(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "rules.json"
            config.write_text('[".nef", "Images"]')
            with self.assertRaises(ValueError):
                load_category_overrides(config)

    def test_load_overrides_rejects_extension_without_dot(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "rules.json"
            config.write_text('{"nef": "Images"}')
            with self.assertRaises(ValueError):
                load_category_overrides(config)

    def test_load_overrides_rejects_empty_category(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "rules.json"
            config.write_text('{".nef": "  "}')
            with self.assertRaises(ValueError):
                load_category_overrides(config)

    def test_load_overrides_missing_file_raises_os_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(OSError):
                load_category_overrides(Path(tmp) / "missing.json")

    def test_load_overrides_invalid_json_raises_value_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "rules.json"
            config.write_text("{not json")
            with self.assertRaises(ValueError):
                load_category_overrides(config)

    def test_load_overrides_rejects_non_string_category(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "rules.json"
            config.write_text('{".nef": 42}')
            with self.assertRaises(ValueError):
                load_category_overrides(config)

    def test_load_overrides_strips_category_whitespace(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "rules.json"
            config.write_text('{".nef": "  Images  "}')
            self.assertEqual(
                load_category_overrides(config), {".nef": "Images"}
            )

    def test_load_overrides_rejects_category_with_path_separator(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "rules.json"
            for bad in ('"../Escaped"', '"a/b"', '"a\\\\b"', '".."', '"."'):
                config.write_text('{".jpg": ' + bad + "}")
                with self.subTest(category=bad):
                    with self.assertRaises(ValueError):
                        load_category_overrides(config)

    def test_load_overrides_allows_category_name_with_space(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "rules.json"
            config.write_text('{".nef": "My Photos"}')
            self.assertEqual(
                load_category_overrides(config), {".nef": "My Photos"}
            )

    def test_load_overrides_empty_object_is_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "rules.json"
            config.write_text("{}")
            self.assertEqual(load_category_overrides(config), {})

    def test_classify_prefers_override_over_builtin(self):
        self.assertEqual(
            classify(Path("script.py"), {".py": "Scripts"}), "Scripts"
        )

    def test_classify_override_adds_new_extension(self):
        self.assertEqual(
            classify(Path("raw.nef"), {".nef": "Images"}), "Images"
        )

    def test_classify_without_override_uses_builtin_map(self):
        self.assertEqual(
            classify(Path("script.py"), {".nef": "Images"}), "Code"
        )


class TestResolveDestination(unittest.TestCase):
    def test_no_collision_returns_plain_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertEqual(
                resolve_destination(folder, Path("photo.jpg")),
                folder / "photo.jpg",
            )

    def test_collision_appends_counter(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            make_file(folder, "photo.jpg")
            self.assertEqual(
                resolve_destination(folder, Path("photo.jpg")),
                folder / "photo_1.jpg",
            )

    def test_second_collision_increments_counter(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            make_file(folder, "photo.jpg")
            make_file(folder, "photo_1.jpg")
            self.assertEqual(
                resolve_destination(folder, Path("photo.jpg")),
                folder / "photo_2.jpg",
            )

    def test_taken_paths_count_as_occupied(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            taken = {folder / "photo.jpg"}
            self.assertEqual(
                resolve_destination(folder, Path("photo.jpg"), taken=taken),
                folder / "photo_1.jpg",
            )


class TestMoveFile(unittest.TestCase):
    def test_live_move_creates_category_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = make_file(root, "photo.jpg")
            dest = move_file(source, "Images", root, dry_run=False)
            self.assertEqual(dest, root / "Images" / "photo.jpg")
            self.assertTrue(dest.exists())
            self.assertFalse(source.exists())

    def test_dry_run_moves_nothing_and_creates_no_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = make_file(root, "photo.jpg")
            dest = move_file(source, "Images", root, dry_run=True)
            self.assertEqual(dest, root / "Images" / "photo.jpg")
            self.assertTrue(source.exists())
            self.assertFalse((root / "Images").exists())

    def test_dry_run_with_shared_taken_set_plans_unique_destinations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = make_file(root / "a", "report.pdf")
            second = make_file(root / "b", "report.pdf")
            taken = set()
            dest_a = move_file(first, "Documents", root, dry_run=True, taken=taken)
            dest_b = move_file(second, "Documents", root, dry_run=True, taken=taken)
            self.assertEqual(dest_a, root / "Documents" / "report.pdf")
            self.assertEqual(dest_b, root / "Documents" / "report_1.pdf")


class TestOrganize(unittest.TestCase):
    def test_live_run_sorts_files_and_returns_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "photo.jpg")
            make_file(root, "report.pdf")
            make_file(root, "song.mp3")
            summary = organize(str(root))
            self.assertEqual(summary, {
                "moved": 3, "skipped": 0, "dry_run": False,
                "by_category": {"Images": 1, "Documents": 1, "Audio": 1},
                "errors": [], "partial": False, "rolled_back": 0, "duplicates": [], "removed_folders": 0, "manifest": summary["manifest"],
            })
            self.assertTrue((root / "Images" / "photo.jpg").exists())
            self.assertTrue((root / "Documents" / "report.pdf").exists())
            self.assertTrue((root / "Audio" / "song.mp3").exists())

    def test_summary_reports_per_category_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "a.jpg")
            make_file(root, "b.jpg")
            make_file(root, "report.pdf")
            summary = organize(str(root))
            self.assertEqual(
                summary["by_category"], {"Images": 2, "Documents": 1}
            )

    def test_dry_run_moves_nothing_but_counts_the_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "photo.jpg")
            summary = organize(str(root), dry_run=True)
            self.assertEqual(summary, {
                "moved": 1, "skipped": 0, "dry_run": True,
                "by_category": {"Images": 1},
                "errors": [], "partial": False, "rolled_back": 0, "duplicates": [], "removed_folders": 0, "manifest": summary["manifest"],
            })
            self.assertTrue((root / "photo.jpg").exists())
            self.assertFalse((root / "Images").exists())

    def test_empty_directory_returns_zero_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = organize(tmp)
            self.assertEqual(summary, {
                "moved": 0, "skipped": 0, "dry_run": False,
                "by_category": {}, "errors": [], "partial": False, "rolled_back": 0, "duplicates": [], "removed_folders": 0,
                "manifest": summary["manifest"],
            })

    def test_invalid_path_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(NotADirectoryError):
                organize(str(Path(tmp) / "missing"))

    def test_collision_renames_instead_of_overwriting(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root / "Images", "photo.jpg", "original")
            make_file(root, "photo.jpg", "new")
            organize(str(root))
            self.assertEqual((root / "Images" / "photo.jpg").read_text(), "original")
            self.assertEqual((root / "Images" / "photo_1.jpg").read_text(), "new")

    def test_hidden_files_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, ".env")
            make_file(root, "photo.jpg")
            summary = organize(str(root))
            self.assertEqual(summary["moved"], 1)
            self.assertTrue((root / ".env").exists())

    def test_organize_applies_category_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "raw.nef")
            make_file(root, "script.py")
            summary = organize(
                str(root), overrides={".nef": "Images", ".py": "Scripts"}
            )
            self.assertEqual(summary["moved"], 2)
            self.assertTrue((root / "Images" / "raw.nef").exists())
            self.assertTrue((root / "Scripts" / "script.py").exists())

    def test_exclude_pattern_skips_matching_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "draft.tmp")
            make_file(root, "photo.jpg")
            summary = organize(str(root), exclude=["*.tmp"])
            self.assertEqual(summary["moved"], 1)
            self.assertTrue((root / "draft.tmp").exists())
            self.assertTrue((root / "Images" / "photo.jpg").exists())

    def test_exclude_accepts_several_patterns(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "draft.tmp")
            make_file(root, "wip-notes.txt")
            make_file(root, "photo.jpg")
            summary = organize(str(root), exclude=["*.tmp", "wip-*"])
            self.assertEqual(summary["moved"], 1)
            self.assertTrue((root / "draft.tmp").exists())
            self.assertTrue((root / "wip-notes.txt").exists())

    def test_non_organizer_log_files_are_organized(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "notes.log")
            make_file(root, "organizer_20260101_000000.log")
            summary = organize(str(root))
            self.assertEqual(summary["moved"], 1)
            self.assertTrue((root / "Other" / "notes.log").exists())
            self.assertTrue((root / "organizer_20260101_000000.log").exists())

    def test_quiet_run_prints_nothing_but_still_logs_to_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "photo.jpg")
            out = io.StringIO()
            with redirect_stdout(out):
                summary = organize(str(root), quiet=True)
            self.assertEqual(summary["moved"], 1)
            self.assertEqual(out.getvalue(), "")
            self.assertTrue((root / "Images" / "photo.jpg").exists())
            logs = list(root.glob("organizer_*.log"))
            self.assertEqual(len(logs), 1)
            self.assertIn("Moved: photo.jpg", logs[0].read_text())

    def test_second_run_does_not_duplicate_log_handlers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "photo.jpg")
            organize(str(root))
            organize(str(root))
            logger = logging.getLogger("file_organizer")
            self.assertEqual(len(logger.handlers), 2)

    def test_recursive_moves_nested_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root / "sub" / "deep", "song.mp3")
            make_file(root, "top.jpg")
            summary = organize(str(root), recursive=True)
            self.assertEqual(summary["moved"], 2)
            self.assertTrue((root / "Audio" / "song.mp3").exists())
            self.assertTrue((root / "Images" / "top.jpg").exists())

    def test_recursive_skips_files_already_in_category_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root / "Images", "old.jpg")
            summary = organize(str(root), recursive=True)
            self.assertEqual(summary["moved"], 0)
            self.assertTrue((root / "Images" / "old.jpg").exists())

    def test_non_recursive_leaves_nested_files_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nested = make_file(root / "sub", "song.mp3")
            summary = organize(str(root))
            self.assertEqual(summary["moved"], 0)
            self.assertTrue(nested.exists())

    def test_recursive_second_run_leaves_custom_category_files_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "raw.nef")
            overrides = {".nef": "Scripts"}
            first = organize(str(root), overrides=overrides)
            self.assertEqual(first["moved"], 1)
            self.assertTrue((root / "Scripts" / "raw.nef").exists())
            second = organize(
                str(root), recursive=True, overrides=overrides
            )
            self.assertEqual(second["moved"], 0)
            # The already sorted file keeps its name: a recursive run
            # used to collect it again and rename it to raw_1.nef,
            # then raw_2.nef on the next run, and so on.
            self.assertTrue((root / "Scripts" / "raw.nef").exists())
            self.assertFalse((root / "Scripts" / "raw_1.nef").exists())

    def test_permission_denied_move_is_skipped_not_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "locked.jpg")
            make_file(root, "photo.jpg")
            real_move = move_file

            def flaky_move(file_path, *args, **kwargs):
                if file_path.name == "locked.jpg":
                    raise PermissionError("denied")
                return real_move(file_path, *args, **kwargs)

            with mock.patch("main.move_file", side_effect=flaky_move):
                summary = organize(str(root))
            self.assertEqual(summary["moved"], 1)
            self.assertEqual(summary["skipped"], 1)
            self.assertTrue((root / "locked.jpg").exists())
            self.assertTrue((root / "Images" / "photo.jpg").exists())

    def test_os_error_move_is_skipped_not_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "gone.jpg")
            make_file(root, "photo.jpg")
            real_move = move_file

            def flaky_move(file_path, *args, **kwargs):
                if file_path.name == "gone.jpg":
                    raise OSError("device busy")
                return real_move(file_path, *args, **kwargs)

            with mock.patch("main.move_file", side_effect=flaky_move):
                summary = organize(str(root))
            self.assertEqual(summary["moved"], 1)
            self.assertEqual(summary["skipped"], 1)
            self.assertTrue((root / "gone.jpg").exists())
            self.assertTrue((root / "Images" / "photo.jpg").exists())

    def test_dry_run_recursive_plans_unique_destination_per_same_named_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root / "a", "report.pdf")
            make_file(root / "b", "report.pdf")
            out = io.StringIO()
            with redirect_stdout(out):
                summary = organize(str(root), dry_run=True, recursive=True)
            self.assertEqual(summary["moved"], 2)
            planned = [
                line.split("-> ")[-1].strip()
                for line in out.getvalue().splitlines()
                if "Would move" in line
            ]
            self.assertEqual(
                sorted(planned),
                ["Documents/report.pdf", "Documents/report_1.pdf"],
            )
            # A dry run still moves nothing.
            self.assertTrue((root / "a" / "report.pdf").exists())
            self.assertTrue((root / "b" / "report.pdf").exists())


def make_old_file(directory: Path, name: str, days_ago: float,
                    content: str = "x") -> Path:
    path = make_file(directory, name, content)
    stamp = time.time() - days_ago * 86400
    os.utime(path, (stamp, stamp))
    return path


class TestParseOlderThan(unittest.TestCase):
    def test_plain_number_of_days(self):
        self.assertEqual(parse_older_than("30"), 30)

    def test_number_with_d_suffix(self):
        self.assertEqual(parse_older_than("30d"), 30)

    def test_zero_days_is_allowed(self):
        self.assertEqual(parse_older_than("0"), 0)

    def test_invalid_value_raises_argument_type_error(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            parse_older_than("soon")

    def test_negative_value_raises_argument_type_error(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            parse_older_than("-5")

    def test_uppercase_d_suffix_is_accepted(self):
        self.assertEqual(parse_older_than("30D"), 30)

    def test_surrounding_whitespace_is_ignored(self):
        self.assertEqual(parse_older_than("  30d  "), 30)

    def test_space_before_d_suffix_is_accepted(self):
        self.assertEqual(parse_older_than("30 d"), 30)

    def test_zero_with_d_suffix_is_allowed(self):
        self.assertEqual(parse_older_than("0d"), 0)

    def test_fractional_days_raise_argument_type_error(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            parse_older_than("1.5")

    def test_empty_value_raises_argument_type_error(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            parse_older_than("")

    def test_bare_d_suffix_raises_argument_type_error(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            parse_older_than("d")


class TestOlderThanOrganize(unittest.TestCase):
    def test_only_files_older_than_threshold_are_moved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_old_file(root, "old.jpg", days_ago=40)
            make_file(root, "new.jpg")
            summary = organize(str(root), older_than=30)
            self.assertEqual(summary["moved"], 1)
            self.assertTrue((root / "Images" / "old.jpg").exists())
            self.assertTrue((root / "new.jpg").exists())

    def test_without_older_than_recent_files_are_moved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "new.jpg")
            summary = organize(str(root))
            self.assertEqual(summary["moved"], 1)
            self.assertTrue((root / "Images" / "new.jpg").exists())

    def test_older_than_with_no_old_files_moves_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "new.jpg")
            summary = organize(str(root), older_than=30)
            self.assertEqual(summary["moved"], 0)
            self.assertTrue((root / "new.jpg").exists())


class TestUndo(unittest.TestCase):
    def test_undo_restores_files_to_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "photo.jpg")
            make_file(root, "report.pdf")
            organize(str(root))
            self.assertTrue((root / "Images" / "photo.jpg").exists())
            summary = undo_last_run(str(root))
            self.assertEqual(summary["undone"], 2)
            self.assertEqual(summary["missing"], 0)
            self.assertTrue((root / "photo.jpg").exists())
            self.assertTrue((root / "report.pdf").exists())

    def test_undo_counts_deleted_files_as_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "photo.jpg")
            make_file(root, "report.pdf")
            organize(str(root))
            (root / "Images" / "photo.jpg").unlink()
            summary = undo_last_run(str(root))
            self.assertEqual(summary["undone"], 1)
            self.assertEqual(summary["missing"], 1)
            self.assertTrue((root / "report.pdf").exists())

    def test_undo_restores_original_name_after_collision_rename(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root / "Images", "photo.jpg", "original")
            make_file(root, "photo.jpg", "new")
            organize(str(root))
            self.assertEqual(
                (root / "Images" / "photo_1.jpg").read_text(), "new"
            )
            summary = undo_last_run(str(root))
            self.assertEqual(summary["undone"], 1)
            self.assertEqual((root / "photo.jpg").read_text(), "new")
            self.assertEqual(
                (root / "Images" / "photo.jpg").read_text(), "original"
            )

    def test_undo_recursive_same_named_files_restore_true_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root / "a", "report.pdf", "from a")
            make_file(root / "b", "report.pdf", "from b")
            summary = organize(str(root), recursive=True)
            self.assertEqual(summary["moved"], 2)
            # The second file was renamed on the way in, because
            # Documents/report.pdf was already taken.
            self.assertEqual(
                (root / "Documents" / "report.pdf").read_text(), "from a"
            )
            self.assertEqual(
                (root / "Documents" / "report_1.pdf").read_text(), "from b"
            )
            undone = undo_last_run(str(root))
            self.assertEqual(undone["undone"], 2)
            self.assertEqual(undone["missing"], 0)
            # Each file is back in its own folder, under its true
            # original name, with its own contents.
            self.assertEqual((root / "a" / "report.pdf").read_text(), "from a")
            self.assertEqual((root / "b" / "report.pdf").read_text(), "from b")
            self.assertFalse((root / "report.pdf").exists())
            self.assertFalse((root / "report_1.pdf").exists())

    def test_parse_undo_moves_records_original_relative_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log = root / "organizer_20260101_000000.log"
            log.write_text(
                "08:00:00 | Moved: a/report.pdf -> Documents/report.pdf\n"
                "08:00:00 | Moved: b/report.pdf -> Documents/report_1.pdf\n"
            )
            self.assertEqual(
                parse_undo_moves(log),
                [
                    ("a/report.pdf", "Documents/report.pdf"),
                    ("b/report.pdf", "Documents/report_1.pdf"),
                ],
            )

    def test_undo_with_old_format_log_restores_bare_names_to_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root / "Documents", "report.pdf", "old log")
            log = root / "organizer_20260101_000000.log"
            log.write_text(
                "08:00:00 | Moved: report.pdf -> Documents/report.pdf\n"
            )
            summary = undo_last_run(str(root))
            self.assertEqual(summary["undone"], 1)
            self.assertEqual(summary["missing"], 0)
            self.assertEqual((root / "report.pdf").read_text(), "old log")

    def test_undo_without_any_log_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                undo_last_run(tmp)

    def test_undo_after_dry_run_undoes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "photo.jpg")
            organize(str(root), dry_run=True)
            summary = undo_last_run(str(root))
            self.assertEqual(summary, {
                "undone": 0, "missing": 0, "log": summary["log"],
                "manifest": summary["manifest"],
            })
            self.assertTrue((root / "photo.jpg").exists())


class TestCollectFiles(unittest.TestCase):
    def test_non_recursive_only_sees_top_level(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "top.jpg")
            make_file(root / "sub", "nested.jpg")
            names = {f.name for f in collect_files(root, recursive=False)}
            self.assertEqual(names, {"top.jpg"})

    def test_recursive_skips_hidden_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root / ".hidden", "secret.jpg")
            make_file(root, "top.jpg")
            names = {f.name for f in collect_files(root, recursive=True)}
            self.assertEqual(names, {"top.jpg"})

    def test_files_come_back_in_sorted_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("zebra.jpg", "apple.jpg", "mango.jpg"):
                make_file(root, name)
            names = [f.name for f in collect_files(root, recursive=False)]
            self.assertEqual(names, ["apple.jpg", "mango.jpg", "zebra.jpg"])

    def test_recursive_skips_custom_category_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root / "Scripts", "sorted.py")
            make_file(root, "top.jpg")
            names = {
                f.name
                for f in collect_files(
                    root, recursive=True, extra_categories={"Scripts"}
                )
            }
            self.assertEqual(names, {"top.jpg"})

    def test_recursive_skips_broken_symlink_in_subfolder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sub = root / "sub"
            sub.mkdir()
            (sub / "dangling.jpg").symlink_to(root / "missing.jpg")
            make_file(root, "top.jpg")
            names = {f.name for f in collect_files(root, recursive=True)}
            self.assertEqual(names, {"top.jpg"})

    def test_recursive_skips_symlink_to_real_file_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = make_file(root / "elsewhere", "real.jpg")
            sub = root / "sub"
            sub.mkdir()
            (sub / "link.jpg").symlink_to(target)
            names = {f.name for f in collect_files(root, recursive=True)}
            self.assertEqual(names, {"real.jpg"})
            followed = {
                f.name for f in collect_files(
                    root, recursive=True, follow_symlinks=True)
            }
            self.assertEqual(followed, {"real.jpg", "link.jpg"})

    def test_recursive_files_come_back_in_sorted_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root / "b", "zebra.jpg")
            make_file(root / "a", "apple.jpg")
            make_file(root, "mango.jpg")
            names = [
                str(f.relative_to(root))
                for f in collect_files(root, recursive=True)
            ]
            self.assertEqual(
                names, ["a/apple.jpg", "b/zebra.jpg", "mango.jpg"]
            )


class TestCli(unittest.TestCase):
    def test_main_version_flag_prints_version_and_exits_zero(self):
        out = io.StringIO()
        with mock.patch("sys.argv", ["main.py", "--version"]):
            with redirect_stdout(out):
                with self.assertRaises(SystemExit) as ctx:
                    main()
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn(__version__, out.getvalue())

    def test_main_dry_run_moves_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "photo.jpg")
            with mock.patch("sys.argv", ["main.py", "--path", tmp, "--dry-run"]):
                main()
            self.assertTrue((root / "photo.jpg").exists())
            self.assertFalse((root / "Images").exists())

    def test_main_recursive_flag_reaches_organize(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root / "sub", "song.mp3")
            with mock.patch(
                "sys.argv", ["main.py", "--path", tmp, "--recursive"]
            ):
                main()
            self.assertTrue((root / "Audio" / "song.mp3").exists())

    def test_main_exclude_flag_reaches_organize(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "draft.tmp")
            make_file(root, "photo.jpg")
            with mock.patch(
                "sys.argv",
                ["main.py", "--path", tmp, "--exclude", "*.tmp"],
            ):
                main()
            self.assertTrue((root / "draft.tmp").exists())
            self.assertTrue((root / "Images" / "photo.jpg").exists())

    def test_main_config_flag_reaches_organize(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "rules.json"
            config.write_text('{".nef": "Images"}')
            make_file(root, "raw.nef")
            with mock.patch(
                "sys.argv",
                ["main.py", "--path", tmp, "--config", str(config)],
            ):
                main()
            self.assertTrue((root / "Images" / "raw.nef").exists())

    def test_main_bad_config_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "rules.json"
            config.write_text('{"nef": "Images"}')
            with mock.patch(
                "sys.argv",
                ["main.py", "--path", tmp, "--config", str(config)],
            ):
                with self.assertRaises(SystemExit) as ctx:
                    main()
            self.assertEqual(ctx.exception.code, 1)

    def test_main_missing_config_file_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "missing.json")
            with mock.patch(
                "sys.argv",
                ["main.py", "--path", tmp, "--config", missing],
            ):
                with self.assertRaises(SystemExit) as ctx:
                    main()
            self.assertEqual(ctx.exception.code, 1)

    def test_main_older_than_flag_reaches_organize(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_old_file(root, "old.jpg", days_ago=40)
            make_file(root, "new.jpg")
            with mock.patch(
                "sys.argv",
                ["main.py", "--path", tmp, "--older-than", "30d"],
            ):
                main()
            self.assertTrue((root / "Images" / "old.jpg").exists())
            self.assertTrue((root / "new.jpg").exists())

    def test_main_older_than_invalid_value_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch(
                "sys.argv",
                ["main.py", "--path", tmp, "--older-than", "soon"],
            ):
                with self.assertRaises(SystemExit) as ctx:
                    main()
            self.assertEqual(ctx.exception.code, 2)

    def test_main_quiet_flag_suppresses_console_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "photo.jpg")
            out = io.StringIO()
            with mock.patch(
                "sys.argv", ["main.py", "--path", tmp, "--quiet"]
            ):
                with redirect_stdout(out):
                    main()
            self.assertEqual(out.getvalue(), "")
            self.assertTrue((root / "Images" / "photo.jpg").exists())

    def test_main_undo_flag_restores_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_file(root, "photo.jpg")
            with mock.patch("sys.argv", ["main.py", "--path", tmp]):
                main()
            self.assertTrue((root / "Images" / "photo.jpg").exists())
            with mock.patch(
                "sys.argv", ["main.py", "--path", tmp, "--undo"]
            ):
                main()
            self.assertTrue((root / "photo.jpg").exists())

    def test_main_undo_without_log_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch(
                "sys.argv", ["main.py", "--path", tmp, "--undo"]
            ):
                with self.assertRaises(SystemExit) as ctx:
                    main()
            self.assertEqual(ctx.exception.code, 1)

    def test_main_invalid_path_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = str(Path(tmp) / "missing")
            with mock.patch("sys.argv", ["main.py", "--path", bad]):
                with self.assertRaises(SystemExit) as ctx:
                    main()
            self.assertEqual(ctx.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
