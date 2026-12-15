import tempfile
import unittest
from pathlib import Path

from src.mover import resolve_destination


class TestCollisionNamingProperties(unittest.TestCase):
    def test_many_collisions_stay_unique_and_sequential(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            taken = set()
            names = []
            for _ in range(50):
                dest = resolve_destination(folder, Path("photo.jpg"), taken)
                taken.add(dest)
                names.append(dest.name)
            self.assertEqual(len(set(names)), 50)
            self.assertEqual(names[0], "photo.jpg")
            self.assertEqual(names[1], "photo_1.jpg")
            self.assertEqual(names[49], "photo_49.jpg")

    def test_existing_files_on_disk_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("report.pdf", "report_1.pdf", "report_3.pdf"):
                (folder / name).write_text("x")
            dest = resolve_destination(folder, Path("report.pdf"))
            self.assertEqual(dest.name, "report_2.pdf")

    def test_multi_dot_names_keep_final_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "archive.tar.gz").write_text("x")
            dest = resolve_destination(folder, Path("archive.tar.gz"))
            self.assertEqual(dest.name, "archive.tar_1.gz")


if __name__ == "__main__":
    unittest.main()


class TestManifestRoundTrip(unittest.TestCase):
    def test_manifest_survives_write_and_read(self):
        from src.manifest import build_manifest, read_manifest, write_manifest

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            moves = [{
                "source": "sub/photo.jpg",
                "destination": "Images/photo.jpg",
                "category": "Images",
                "action": "move",
            }]
            summary = {"moved": 1, "skipped": 0, "dry_run": False}
            manifest = build_manifest(
                "20261215_120000_000001", root, False, moves, [], summary)
            path = write_manifest(root, manifest)
            loaded = read_manifest(path)
            self.assertEqual(loaded["moves"], moves)
            self.assertEqual(loaded["summary"], summary)
            self.assertEqual(loaded["status"], "completed")

    def test_manifest_rejects_escaping_paths(self):
        import json

        from src.manifest import read_manifest

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "organizer_x_manifest.json"
            path.write_text(json.dumps({
                "schema_version": 1,
                "moves": [{"source": "../secret.txt",
                           "destination": "Other/secret.txt"}],
            }))
            with self.assertRaises(ValueError):
                read_manifest(path)


class TestUndoAfterPartialFailure(unittest.TestCase):
    def test_undo_restores_successful_moves_only(self):
        from unittest import mock

        import main as organizer

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.jpg").write_text("a")
            (root / "b.jpg").write_text("b")
            real_move = organizer.move_file

            def flaky(file_path, category, target, dry_run, taken=None,
                      **kwargs):
                if file_path.name == "b.jpg":
                    raise PermissionError("denied")
                return real_move(file_path, category, target, dry_run,
                                 taken=taken, **kwargs)

            with mock.patch.object(organizer, "move_file", flaky):
                summary = organizer.organize(str(root), quiet=True)
            self.assertTrue(summary["partial"])
            self.assertTrue((root / "Images" / "a.jpg").exists())
            self.assertTrue((root / "b.jpg").exists())

            undone = organizer.undo_last_run(str(root))
            self.assertEqual(undone["undone"], 1)
            self.assertTrue((root / "a.jpg").exists())
            self.assertTrue((root / "b.jpg").exists())
            self.assertFalse((root / "Images" / "a.jpg").exists())
