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
    """
    by_size: dict[int, list[Path]] = {}
    for path in files:
        by_size.setdefault(path.stat().st_size, []).append(path)

    groups: list[list[Path]] = []
    for same_size in by_size.values():
        if len(same_size) < 2:
            continue
        by_hash: dict[str, list[Path]] = {}
        for path in same_size:
            by_hash.setdefault(file_hash(path), []).append(path)
        for group in by_hash.values():
            if len(group) > 1:
                groups.append(sorted(group))
    return sorted(groups, key=lambda group: str(group[0]))
