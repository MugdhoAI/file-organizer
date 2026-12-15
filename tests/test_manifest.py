import json
import tempfile
import unittest
from pathlib import Path

from src.manifest import (
    build_manifest,
    is_manifest_name,
    list_manifests,
    manifest_name,
    new_run_id,
    read_manifest,
    write_manifest,
)


class TestManifest(unittest.TestCase):
    def test_manifest_round_trip_preserves_moves_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = build_manifest(
                "20261215_220000_000001", root, False,
                [{"source": "a.jpg", "destination": "Images/a.jpg",
                  "category": "Images", "action": "move"}],
                [{"source": "b.jpg", "error": "denied"}],
                {"moved": 1, "skipped": 1},
            )
            path = write_manifest(root, manifest)
            loaded = read_manifest(path)
            self.assertEqual(loaded["moves"], manifest["moves"])
            self.assertEqual(loaded["errors"], manifest["errors"])
            self.assertEqual(loaded["status"], "partial")

    def test_dry_run_manifest_is_marked_dry_run(self):
        manifest = build_manifest("x", Path("/tmp"), True, [], [], {})
        self.assertEqual(manifest["status"], "dry_run")

    def test_read_manifest_rejects_unknown_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / manifest_name("20260101_000000_000000")
            path.write_text(json.dumps({"schema_version": 99, "moves": []}))
            with self.assertRaises(ValueError):
                read_manifest(path)

    def test_list_manifests_sorted_and_name_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for run_id in ("20260102_000000_000000", "20260101_000000_000000"):
                write_manifest(root, build_manifest(run_id, root, False, [], [], {}))
            names = [p.name for p in list_manifests(root)]
            self.assertEqual(names, sorted(names))
            self.assertTrue(is_manifest_name(names[0]))
            self.assertFalse(is_manifest_name("organizer_20260101.log"))

    def test_run_id_is_timestamp_shaped(self):
        self.assertRegex(new_run_id(), r"^\d{8}_\d{6}_\d{6}$")


if __name__ == "__main__":
    unittest.main()


class TestOrganizeWritesManifest(unittest.TestCase):
    def test_live_run_writes_manifest_with_moves(self):
        from main import organize
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "photo.jpg").write_text("x")
            summary = organize(str(root), quiet=True)
            manifest = read_manifest(root / summary["manifest"])
            self.assertEqual(manifest["moves"][0]["source"], "photo.jpg")
            self.assertEqual(
                manifest["moves"][0]["destination"], "Images/photo.jpg")
            self.assertEqual(summary["errors"], [])

    def test_manifest_files_are_not_organized_on_next_run(self):
        from main import organize
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "photo.jpg").write_text("x")
            organize(str(root), quiet=True)
            summary = organize(str(root), quiet=True)
            self.assertEqual(summary["moved"], 0)


class TestUndoFromManifest(unittest.TestCase):
    def test_undo_uses_manifest_not_log_text(self):
        from main import organize, undo_last_run
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "photo.jpg").write_text("x")
            organize(str(root), quiet=True)
            for log in root.glob("organizer_*.log"):
                log.write_text("corrupted log with no move lines\n")
            summary = undo_last_run(str(root))
            self.assertEqual(summary["undone"], 1)
            self.assertTrue((root / "photo.jpg").exists())
            self.assertTrue(summary["manifest"].endswith("_manifest.json"))


class TestMultiLevelUndo(unittest.TestCase):
    def test_repeated_undo_walks_back_through_runs(self):
        from main import organize, undo_last_run
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "one.jpg").write_text("1")
            organize(str(root), quiet=True)
            (root / "two.pdf").write_text("2")
            organize(str(root), quiet=True)
            first = undo_last_run(str(root))
            self.assertEqual(first["undone"], 1)
            self.assertTrue((root / "two.pdf").exists())
            self.assertTrue((root / "Images" / "one.jpg").exists())
            second = undo_last_run(str(root))
            self.assertEqual(second["undone"], 1)
            self.assertTrue((root / "one.jpg").exists())
            third = undo_last_run(str(root))
            self.assertEqual(third["undone"], 0)

    def test_undone_manifest_records_status(self):
        from main import organize, undo_last_run
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "one.jpg").write_text("1")
            summary = organize(str(root), quiet=True)
            undo_last_run(str(root))
            manifest = read_manifest(root / summary["manifest"])
            self.assertEqual(manifest["status"], "undone")
            self.assertIn("undone_at", manifest)


class TestPartialFailureReport(unittest.TestCase):
    def test_failed_move_is_reported_per_file(self):
        from unittest import mock
        import main as organizer
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "good.jpg").write_text("x")
            (root / "bad.pdf").write_text("x")
            real_move = organizer.move_file
            def flaky(path, category, target, dry_run, taken=None, **kwargs):
                if path.name == "bad.pdf":
                    raise PermissionError("locked")
                return real_move(path, category, target, dry_run, taken=taken)
            with mock.patch.object(organizer, "move_file", flaky):
                summary = organizer.organize(str(root), quiet=True)
            self.assertTrue(summary["partial"])
            self.assertEqual(summary["moved"], 1)
            self.assertEqual(summary["errors"],
                             [{"source": "bad.pdf", "error": "permission denied"}])
            manifest = read_manifest(root / summary["manifest"])
            self.assertEqual(manifest["status"], "partial")
            self.assertEqual(manifest["errors"], summary["errors"])


class TestRollbackOnError(unittest.TestCase):
    def test_rollback_restores_successful_moves_after_failure(self):
        from unittest import mock
        import main as organizer
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "good.jpg").write_text("x")
            (root / "bad.pdf").write_text("x")
            real_move = organizer.move_file
            def flaky(path, category, target, dry_run, taken=None, **kwargs):
                if path.name == "bad.pdf":
                    raise OSError("locked")
                return real_move(path, category, target, dry_run, taken=taken)
            with mock.patch.object(organizer, "move_file", flaky):
                summary = organizer.organize(
                    str(root), quiet=True, rollback_on_error=True)
            self.assertEqual(summary["rolled_back"], 1)
            self.assertTrue((root / "good.jpg").exists())
            self.assertTrue((root / "bad.pdf").exists())


class TestFollowSymlinksFlag(unittest.TestCase):
    def test_symlink_left_alone_by_default_and_moved_when_followed(self):
        from main import organize
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "elsewhere" / "real.jpg"
            target.parent.mkdir()
            target.write_text("x")
            (root / "link.jpg").symlink_to(target)
            summary = organize(str(root), quiet=True)
            self.assertEqual(summary["moved"], 0)
            self.assertTrue((root / "link.jpg").is_symlink())
            summary = organize(str(root), quiet=True, follow_symlinks=True)
            self.assertEqual(summary["moved"], 1)
            self.assertTrue((root / "Images" / "link.jpg").exists())


class TestManifestValidation(unittest.TestCase):
    def _write(self, root, moves):
        path = root / manifest_name("20260101_000000_000000")
        path.write_text(json.dumps(
            {"schema_version": 1, "moves": moves}))
        return path

    def test_manifest_rejects_escaping_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(Path(tmp), [
                {"source": "a.jpg", "destination": "../a.jpg"}])
            with self.assertRaises(ValueError):
                read_manifest(path)

    def test_manifest_rejects_absolute_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(Path(tmp), [
                {"source": "/etc/passwd", "destination": "Other/passwd"}])
            with self.assertRaises(ValueError):
                read_manifest(path)

    def test_manifest_rejects_move_without_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(Path(tmp), [{"source": "a.jpg"}])
            with self.assertRaises(ValueError):
                read_manifest(path)


class TestIncludePatterns(unittest.TestCase):
    def test_include_limits_which_files_are_organized(self):
        from main import organize
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "keep.pdf").write_text("x")
            (root / "skip.jpg").write_text("x")
            summary = organize(str(root), quiet=True, include=["*.pdf"])
            self.assertEqual(summary["moved"], 1)
            self.assertTrue((root / "skip.jpg").exists())

    def test_exclude_wins_over_include(self):
        from main import organize
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "draft.pdf").write_text("x")
            summary = organize(str(root), quiet=True,
                               include=["*.pdf"], exclude=["draft*"])
            self.assertEqual(summary["moved"], 0)


class TestMaxDepth(unittest.TestCase):
    def test_max_depth_limits_recursive_descent(self):
        from main import collect_files
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "top.jpg").write_text("x")
            (root / "a").mkdir(); (root / "a" / "one.jpg").write_text("x")
            (root / "a" / "b").mkdir(); (root / "a" / "b" / "two.jpg").write_text("x")
            names = {f.name for f in collect_files(root, True, max_depth=1)}
            self.assertEqual(names, {"top.jpg", "one.jpg"})
            names = {f.name for f in collect_files(root, True, max_depth=0)}
            self.assertEqual(names, {"top.jpg"})
