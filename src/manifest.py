"""
manifest.py

Structured record of one organize run. The human readable log is
for people; the manifest is for the tool itself, so undo reads
exact paths from JSON instead of parsing log lines that were never
meant to be a data format.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

MANIFEST_SCHEMA_VERSION = 1


def manifest_name(run_id: str) -> str:
    return f"organizer_{run_id}_manifest.json"


def new_run_id(now: datetime | None = None) -> str:
    moment = now or datetime.now()
    return moment.strftime("%Y%m%d_%H%M%S_%f")


def build_manifest(run_id: str, root: Path, dry_run: bool,
                   moves: list[dict], errors: list[dict],
                   summary: dict) -> dict:
    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "run_id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "root": str(root),
        "dry_run": dry_run,
        "status": "dry_run" if dry_run else ("partial" if errors else "completed"),
        "moves": moves,
        "errors": errors,
        "summary": summary,
    }


def write_manifest(root: Path, manifest: dict) -> Path:
    """Write a manifest atomically.

    The JSON goes to a hidden temp file in the same folder first,
    then os.replace swaps it into place. A crash mid-write can
    leave the temp file behind, never a half-written manifest
    that undo would fail to parse. The temp name starts with a
    dot so the organizer never tries to sort it.
    """
    path = root / manifest_name(manifest["run_id"])
    temp = root / f".{path.name}.tmp"
    temp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)
    return path


def read_manifest(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} does not contain a manifest object.")
    if data.get("schema_version") != MANIFEST_SCHEMA_VERSION:
        raise ValueError(
            f"{path} has unsupported manifest schema "
            f"{data.get('schema_version')!r}."
        )
    if not isinstance(data.get("moves"), list):
        raise ValueError(f"{path} manifest moves must be a list.")
    for move in data["moves"]:
        if not isinstance(move, dict):
            raise ValueError(f"{path} manifest move entries must be objects.")
        for key in ("source", "destination"):
            value = move.get(key)
            if not isinstance(value, str) or not value:
                raise ValueError(
                    f"{path} manifest move {key} must be a non-empty string.")
            parts = Path(value).parts
            if Path(value).is_absolute() or ".." in parts:
                raise ValueError(
                    f"{path} manifest move {key} escapes the target "
                    f"directory: {value!r}.")
    return data


def list_manifests(root: Path) -> list[Path]:
    return sorted(root.glob("organizer_*_manifest.json"))


def is_manifest_name(name: str) -> bool:
    return name.startswith("organizer_") and name.endswith("_manifest.json")
