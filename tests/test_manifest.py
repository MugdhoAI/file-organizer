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
            self.assertEqual(loaded["status"], "completed")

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
