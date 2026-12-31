"""
duplicates.py

Find files with identical content by hashing. Files are grouped by
size first, so only same-size files are ever read and hashed.
"""

import hashlib
from pathlib import Path

CHUNK_SIZE = 65536


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_duplicates(files: list[Path]) -> list[list[Path]]:
    """Return groups of two or more files with identical content.

    Groups and the files inside them are sorted, so reports are
    deterministic for the same input.

    Empty files are ignored: every zero byte file hashes the same,
    but two empty placeholders are not duplicates worth reporting
    or quarantining. Files that vanish or cannot be read are
    skipped here and surface as per-file errors when the move
    loop reaches them.
    """
    by_size: dict[int, list[Path]] = {}
    for path in files:
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size == 0:
            continue
        by_size.setdefault(size, []).append(path)

    groups: list[list[Path]] = []
    for same_size in by_size.values():
        if len(same_size) < 2:
            continue
        by_hash: dict[str, list[Path]] = {}
        for path in same_size:
            try:
                digest = file_hash(path)
            except OSError:
                continue
            by_hash.setdefault(digest, []).append(path)
        for group in by_hash.values():
            if len(group) > 1:
                groups.append(sorted(group))
    return sorted(groups, key=lambda group: str(group[0]))
