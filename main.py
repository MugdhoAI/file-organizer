#!/usr/bin/env python3
"""
File Organizer
---------------
Scans a target directory and sorts its files into category subfolders
(Images, Documents, Videos, Audio, Archives, Code, Other) based on
file extension.

Usage:
    python main.py --path ~/Downloads
    python main.py --path ~/Downloads --dry-run
    python main.py --path ~/Downloads --recursive
"""

import argparse
import fnmatch
import json
import re
import logging
import os
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

from src.classifier import (
    CATEGORIES,
    classify,
    classify_with_rules,
    load_category_overrides,
    load_rules_config,
)
from src.manifest import (
    build_manifest,
    is_manifest_name,
    list_manifests,
    new_run_id,
    read_manifest,
    write_manifest,
)
from src.duplicates import find_duplicates
from src.mover import move_file, resolve_destination

try:
    from importlib.metadata import PackageNotFoundError, version

    __version__ = version("file-organizer")
except PackageNotFoundError:
    __version__ = "2.1.0"


def setup_logging(target_root: Path, quiet: bool = False) -> logging.Logger:
    """
    Configure logging to write to both a .log file inside the target
    directory and to the console, so every run leaves an audit trail
    of what moved where. With quiet=True only the log file is
    written, for scheduled runs where console output is just noise.
    """
    log_file = target_root / f"organizer_{datetime.now():%Y%m%d_%H%M%S}.log"

    logger = logging.getLogger("file_organizer")
    logger.setLevel(logging.INFO)

    # Remove handlers left by any earlier organize() call in this
    # process, otherwise every line would be written once per call.
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    file_handler = logging.FileHandler(log_file)

    formatter = logging.Formatter("%(asctime)s | %(message)s", datefmt="%H:%M:%S")
    file_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    if not quiet:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)
    return logger


def is_organizer_log(name: str) -> bool:
    """
    True for log files written by earlier runs of this tool.

    Only the organizer's own timestamped logs are skipped. Other
    .log files, such as app.log from another program, are ordinary
    files and get organized like anything else.
    """
    return name.startswith("organizer_") and name.endswith(".log")


def collect_files(target_root: Path, recursive: bool,
                  extra_categories: set[str] | None = None,
                  follow_symlinks: bool = False,
                  max_depth: int | None = None) -> list[Path]:
    """
    Gather the files to organize, in sorted order so runs are
    deterministic: the log lines and the summary come out the same
    way every time for the same directory.

    Non-recursive mode only looks at files directly in target_root.
    Recursive mode walks subdirectories but never descends into
    category folders created by earlier runs, or into hidden folders.
    Category folders include any custom categories named by
    extra_categories (for example from user overrides): without them
    a recursive run would collect files an earlier run already sorted
    into a custom folder and rename them again on every run.
    """
    if not recursive:
        return sorted(
            f for f in target_root.iterdir()
            if f.is_file() and (follow_symlinks or not f.is_symlink())
        )

    skip = set(CATEGORIES) | set(extra_categories or ())
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(target_root):
        depth = len(Path(dirpath).relative_to(target_root).parts)
        if Path(dirpath) == target_root:
            depth = 0
        dirnames[:] = [
            d for d in dirnames if d not in skip and not d.startswith(".")
            and not (depth == 0 and re.fullmatch(r"\d{4}", d))
        ]
        if max_depth is not None and depth >= max_depth:
            dirnames[:] = []
        for name in sorted(filenames):
            path = Path(dirpath) / name
            # Regular files only, matching non-recursive mode: a
            # broken symlink or a fifo is not something to sort,
            # and moving one would be a surprise.
            if path.is_file() and (follow_symlinks or not path.is_symlink()):
                files.append(path)
    return sorted(files)


def parse_older_than(value: str) -> int:
    """
    Parse an --older-than value into a number of days.

    Accepts a plain number of days, such as "30", or the same with a
    trailing "d", such as "30d". Used as the argparse type for the
    --older-than flag, so bad values are rejected by argparse itself.

    Raises:
        argparse.ArgumentTypeError: If the value is not a non-negative
            whole number of days.
    """
    text = value.strip().lower()
    if text.endswith("d"):
        text = text[:-1].strip()
    try:
        days = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"invalid older-than value: {value!r} "
            "(expected a number of days, e.g. 30 or 30d)"
        )
    if days < 0:
        raise argparse.ArgumentTypeError(
            "older-than must be zero or more days"
        )
    return days


def parse_max_depth(value: str) -> int:
    """Argparse type for --max-depth: a non-negative whole number."""
    try:
        depth = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"invalid max-depth value: {value!r} "
            "(expected a whole number, e.g. 0, 1, or 2)"
        )
    if depth < 0:
        raise argparse.ArgumentTypeError("max-depth must be zero or more")
    return depth


def organize(target_path: str, dry_run: bool = False, recursive: bool = False,
             exclude: list[str] | None = None,
             overrides: dict[str, str] | None = None,
             older_than: int | None = None, quiet: bool = False,
             rollback_on_error: bool = False,
             follow_symlinks: bool = False,
             include: list[str] | None = None,
             max_depth: int | None = None,
             rules: dict | None = None, by_date: bool = False,
             duplicates: str = "off", copy: bool = False,
             cleanup_empty: bool = False) -> dict:
    """
    Run the organizer against a target directory.

    Args:
        target_path: Path to the directory to organize, as a string
            (e.g. from CLI args).
        dry_run: If True, prints/logs the plan without moving files.
        recursive: If True, also organize files in subdirectories.
        exclude: Optional list of glob patterns, matched against file
            names. Files matching any pattern are left exactly where
            they are, e.g. ["*.tmp", "draft*"].
        overrides: Optional user-defined category rules, as returned
            by load_category_overrides. They win over the built-in
            extension map.
        older_than: Optional number of days. When given, only files
            whose last modification time is at least this many days
            ago are organized. More recently modified files are left
            exactly where they are.
        quiet: If True, log lines go to the run log file only and
            nothing is printed to the console.

    Returns:
        A summary dict with moved count, skipped count, dry_run flag,
        and per-category counts under "by_category".

    Raises:
        NotADirectoryError: If target_path doesn't point to a real directory.
    """
    if duplicates not in ("off", "report", "skip", "quarantine"):
        raise ValueError(f"unknown duplicates mode: {duplicates!r}")
    if older_than is not None and older_than < 0:
        raise ValueError("older_than must be zero or more days")
    if max_depth is not None and max_depth < 0:
        raise ValueError("max_depth must be zero or more")
    target_root = Path(target_path).expanduser().resolve()

    if not target_root.is_dir():
        raise NotADirectoryError(f"{target_root} is not a valid directory.")

    logger = setup_logging(target_root, quiet=quiet)
    mode_label = "DRY RUN" if dry_run else "LIVE"
    logger.info(f"Starting organizer on {target_root} [{mode_label}]")

    # Hidden files (dotfiles) are never moved: sorting .env or .bashrc
    # into Other would be a nasty surprise. The organizer's own log
    # files from earlier runs are skipped too.
    extra_categories = set(overrides.values()) if overrides else set()
    if duplicates == "quarantine":
        extra_categories.add("Duplicates")
    if rules:
        extra_categories |= set(rules.get("extensions", {}).values())
        extra_categories |= {
            rule["category"] for rule in rules.get("name_rules", [])}
        extra_categories |= {
            rule["category"] for rule in rules.get("size_rules", [])}
    candidates = collect_files(
        target_root, recursive,
        extra_categories=extra_categories or None,
        follow_symlinks=follow_symlinks, max_depth=max_depth,
    )
    files = [
        f for f in candidates
        if not f.name.startswith(".") and not is_organizer_log(f.name)
        and not is_manifest_name(f.name)
    ]

    # Excluded files stay exactly where they are: a temp file or a
    # work-in-progress draft should never be swept into a folder.
    if include:
        files = [
            f for f in files
            if any(fnmatch.fnmatch(f.name, pattern) for pattern in include)
        ]

    patterns = exclude or []
    files = [
        f for f in files
        if not any(fnmatch.fnmatch(f.name, pattern) for pattern in patterns)
    ]

    # Recently modified files stay where they are when --older-than
    # is given: a file still being worked on should not be swept away.
    if older_than is not None:
        cutoff = time.time() - older_than * 86400
        def is_old_enough(path: Path) -> bool:
            try:
                return path.stat().st_mtime <= cutoff
            except OSError:
                # Vanished between listing and filtering: keep it
                # in the list so the move loop records the error
                # by name instead of silently dropping it.
                return True

        files = [f for f in files if is_old_enough(f)]

    duplicate_groups: list[list[str]] = []
    if duplicates != "off":
        for group in find_duplicates(files):
            duplicate_groups.append([
                f.relative_to(target_root).as_posix() for f in group
            ])
            logger.info(
                "Duplicates: " + ", ".join(duplicate_groups[-1]))
        if duplicates == "skip":
            later_copies = {
                rel for group in duplicate_groups for rel in group[1:]}
            files = [
                f for f in files
                if f.relative_to(target_root).as_posix() not in later_copies
            ]

    run_id = new_run_id()
    moves: list[dict] = []
    errors: list[dict] = []

    if not files:
        logger.info("No files found to organize.")
        summary = {"moved": 0, "skipped": 0, "dry_run": dry_run,
                   "by_category": {}, "errors": errors, "partial": False, "rolled_back": 0,
                   "duplicates": duplicate_groups, "removed_folders": 0}
        manifest = build_manifest(run_id, target_root, dry_run, moves, errors, summary)
        summary["manifest"] = write_manifest(target_root, manifest).name
        return summary

    moved_count = 0
    skipped_count = 0
    by_category: dict[str, int] = {}

    # Destinations claimed so far in this run. In a live run the disk
    # alone would reveal them, but a dry run moves nothing, so without
    # this set two same-named files would be planned onto one path.
    planned_destinations: set[Path] = set()
    quarantined = {
        rel for group in duplicate_groups for rel in group[1:]
    } if duplicates == "quarantine" else set()

    for file_path in files:
        try:
            # Classification stats the file in by-date and rules
            # modes. Keep it inside the try so a file deleted or
            # made unreadable mid-run is one skipped error in the
            # summary, not a crash that loses the whole run.
            if file_path.relative_to(target_root).as_posix() in quarantined:
                category = "Duplicates"
            elif by_date:
                modified = datetime.fromtimestamp(file_path.stat().st_mtime)
                category = f"{modified:%Y}/{modified:%m}"
            elif rules:
                category = classify_with_rules(
                    file_path, rules, size_bytes=file_path.stat().st_size)
            else:
                category = classify(file_path, overrides)
            destination = move_file(
                file_path, category, target_root, dry_run,
                taken=planned_destinations, copy=copy,
            )
            verb = ("Would copy" if copy else "Would move") if dry_run else ("Copied" if copy else "Moved")
            # Record the original path relative to the target root,
            # not just the bare name. Undo needs the folder a file
            # came from: two same-named files from different folders
            # in a recursive run would otherwise both be restored to
            # the root, and the second would be renamed, for example
            # report.pdf would come back as report_1.pdf.
            try:
                source_rel = file_path.relative_to(target_root).as_posix()
            except ValueError:
                source_rel = file_path.name
            logger.info(f"{verb}: {source_rel} -> {category}/{destination.name}")
            moves.append({
                "source": source_rel,
                "destination": destination.relative_to(target_root).as_posix(),
                "category": category,
                "action": "copy" if copy else "move",
            })
            moved_count += 1
            by_category[category] = by_category.get(category, 0) + 1
        except PermissionError:
            logger.warning(f"Skipped (permission denied): {file_path.name}")
            errors.append({"source": file_path.name, "error": "permission denied"})
            skipped_count += 1
        except OSError as e:
            logger.warning(f"Skipped ({e}): {file_path.name}")
            errors.append({"source": file_path.name, "error": str(e)})
            skipped_count += 1

    logger.info(f"Done. {moved_count} file(s) organized, {skipped_count} skipped.")
    if by_category:
        breakdown = ", ".join(
            f"{category} {count}"
            for category, count in sorted(by_category.items())
        )
        logger.info(f"By category: {breakdown}.")
    rolled_back = 0
    if rollback_on_error and errors and moves and not dry_run:
        rolled_back, _ = _restore_moves(
            target_root,
            [(m["source"], m["destination"]) for m in moves
             if m.get("action", "move") == "move"],
        )
        logger.warning(
            f"Rolled back {rolled_back} move(s) after partial failure.")
    removed_folders = 0
    if cleanup_empty and recursive and not dry_run and not copy:
        for dirpath, dirnames, filenames in os.walk(
                target_root, topdown=False):
            folder = Path(dirpath)
            if folder == target_root or folder.name.startswith("."):
                continue
            if not any(folder.iterdir()):
                folder.rmdir()
                removed_folders += 1
        if removed_folders:
            logger.info(f"Removed {removed_folders} empty folder(s).")
    summary = {
        "moved": moved_count,
        "skipped": skipped_count,
        "dry_run": dry_run,
        "by_category": by_category,
        "errors": errors,
        "partial": bool(errors),
        "rolled_back": rolled_back,
        "duplicates": duplicate_groups,
        "removed_folders": removed_folders,
    }
    manifest = build_manifest(run_id, target_root, dry_run, moves, errors, summary)
    summary["manifest"] = write_manifest(target_root, manifest).name
    return summary


def parse_undo_moves(log_path: Path) -> list[tuple[str, str]]:
    """
    Read the moves recorded in one run log.

    Returns a list of (original path relative to the target root,
    destination relative to the target root) pairs, in the order
    they were logged. Only "Moved:" lines count: a dry run logs
    "Would move:" lines instead, and undoing a dry run correctly
    undoes nothing.

    Logs written before the original path was recorded hold only
    the bare file name, for example "report.pdf". Those entries
    still parse the same way: a bare name has no folder part, so
    undo restores such files to the target root, exactly as before.
    """
    moves: list[tuple[str, str]] = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        if " | Moved: " not in line:
            continue
        _, _, rest = line.partition(" | Moved: ")
        source, _, dest = rest.partition(" -> ")
        if source and dest:
            moves.append((source.strip(), dest.strip()))
    return moves


def _restore_moves(target_root: Path, moves: list[tuple[str, str]]) -> tuple[int, int]:
    undone_count = 0
    missing_count = 0
    for source_rel, dest_rel in moves:
        moved_path = target_root / dest_rel
        if not moved_path.exists():
            missing_count += 1
            continue
        original = Path(source_rel)
        restore_folder = target_root / original.parent
        restore_folder.mkdir(parents=True, exist_ok=True)
        destination = resolve_destination(restore_folder, original)
        shutil.move(str(moved_path), str(destination))
        undone_count += 1
    return undone_count, missing_count


def undo_last_run(target_path: str) -> dict:
    """
    Reverse the most recent organize run in a directory.

    Prefers the newest run manifest, which records exact source
    and destination paths. Falls back to the newest run log for
    directories organized before manifests existed. A dry run
    manifest records planned moves only, so undoing it correctly
    undoes nothing.

    Returns:
        A summary dict with undone count, missing count, and the
        name of the manifest or log file used.

    Raises:
        NotADirectoryError: If target_path doesn't point to a real directory.
        FileNotFoundError: If no manifest or organizer log exists.
    """
    target_root = Path(target_path).expanduser().resolve()

    if not target_root.is_dir():
        raise NotADirectoryError(f"{target_root} is not a valid directory.")

    manifests = list_manifests(target_root)
    if manifests:
        for manifest_path in reversed(manifests):
            manifest = read_manifest(manifest_path)
            if manifest.get("dry_run") or manifest.get("status") == "undone":
                continue
            moves = [
                (move["source"], move["destination"])
                for move in manifest["moves"]
                if move.get("action", "move") == "move"
            ]
            undone_count, missing_count = _restore_moves(target_root, moves)
            for move in manifest["moves"]:
                if move.get("action") != "copy":
                    continue
                copied = target_root / move["destination"]
                if copied.exists():
                    copied.unlink()
                    undone_count += 1
                else:
                    missing_count += 1
            manifest["status"] = "undone"
            manifest["undone_at"] = datetime.now().astimezone().isoformat()
            write_manifest(target_root, manifest)
            return {"undone": undone_count, "missing": missing_count,
                    "log": manifest_path.name, "manifest": manifest_path.name}
        newest = manifests[-1]
        return {"undone": 0, "missing": 0, "log": newest.name,
                "manifest": newest.name}

    logs = sorted(target_root.glob("organizer_*.log"))
    if not logs:
        raise FileNotFoundError(f"No organizer log found in {target_root}.")

    log_path = logs[-1]
    undone_count, missing_count = _restore_moves(
        target_root, parse_undo_moves(log_path))
    return {"undone": undone_count, "missing": missing_count,
            "log": log_path.name, "manifest": None}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Organize files in a directory into category subfolders."
    )
    parser.add_argument(
        "--path", required=True,
        help="Directory to organize, e.g. ~/Downloads"
    )
    parser.add_argument(
        "--version", action="version",
        version=f"%(prog)s {__version__}",
        help="Print the version and exit."
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Preview what would happen without moving any files."
    )
    parser.add_argument(
        "--recursive", action="store_true",
        help="Also organize files in subdirectories. Category folders "
        "and hidden folders are never descended into."
    )
    parser.add_argument(
        "--exclude", action="append", default=None, metavar="PATTERN",
        help="Leave files matching this glob pattern where they are, "
        "e.g. --exclude '*.tmp'. Repeatable."
    )
    parser.add_argument(
        "--max-depth", type=parse_max_depth, default=None, metavar="N",
        help="With --recursive, only descend N folder levels "
        "below the target. 0 means top level only."
    )
    parser.add_argument(
        "--include", action="append", default=None, metavar="PATTERN",
        help="Only organize files matching this glob pattern, "
        "e.g. --include '*.pdf'. Repeatable. Exclude patterns "
        "still win over include patterns."
    )
    parser.add_argument(
        "--config", default=None, metavar="FILE",
        help="JSON file mapping extensions to categories, e.g. "
        '\'{".nef": "Images"}\'. These rules win over the built-in map.'
    )
    parser.add_argument(
        "--older-than", type=parse_older_than, default=None, metavar="DAYS",
        help="Only organize files not modified in the last DAYS days, "
        "e.g. --older-than 30 or --older-than 30d. Recently modified "
        "files are left where they are."
    )
    parser.add_argument(
        "--quiet", action="store_true",
        help="Log to the run log file only, with no console output. "
        "Handy for scheduled runs."
    )
    parser.add_argument(
        "--follow-symlinks", action="store_true",
        help="Organize symlinked files too. By default symlinks "
        "are left where they are."
    )
    parser.add_argument(
        "--rollback-on-error", action="store_true",
        help="If any file fails to move, move everything from this "
        "run back to where it came from."
    )
    parser.add_argument(
        "--json", action="store_true",
        help="Print the run summary as JSON and nothing else, "
        "for scripts. Implies --quiet."
    )
    parser.add_argument(
        "--cleanup-empty", action="store_true",
        help="With --recursive, remove folders left empty after "
        "their files were organized. Never removes the target "
        "folder itself or hidden folders."
    )
    parser.add_argument(
        "--copy", action="store_true",
        help="Copy files into category folders instead of moving "
        "them. Undo removes the copies and leaves originals alone."
    )
    parser.add_argument(
        "--duplicates", choices=["report", "skip", "quarantine"],
        default="off", metavar="MODE",
        help="Handle files with identical content. report only lists "
        "them, skip leaves later copies in place, quarantine sorts "
        "later copies into a Duplicates folder."
    )
    parser.add_argument(
        "--by-date", action="store_true",
        help="Sort into year/month folders by modification time, "
        "for example 2026/12, instead of category folders."
    )
    parser.add_argument(
        "--undo", action="store_true",
        help="Reverse the most recent organize run in --path, using "
        "its log file. Moves files back to their original locations."
    )
    args = parser.parse_args()

    if args.undo:
        try:
            summary = undo_last_run(args.path)
        except (NotADirectoryError, FileNotFoundError) as e:
            print(f"Error: {e}")
            sys.exit(1)
        print(
            f"Undone. {summary['undone']} file(s) restored, "
            f"{summary['missing']} missing."
        )
        return

    overrides = None
    rules = None
    if args.config:
        try:
            rules = load_rules_config(Path(args.config))
            overrides = rules["extensions"] or None
        except (OSError, ValueError) as e:
            print(f"Error: {e}")
            sys.exit(1)

    try:
        summary = organize(args.path, dry_run=args.dry_run, recursive=args.recursive,
                 exclude=args.exclude, overrides=overrides,
                 older_than=args.older_than, quiet=args.quiet or args.json,
                 rollback_on_error=args.rollback_on_error,
                 follow_symlinks=args.follow_symlinks, include=args.include, max_depth=args.max_depth, rules=rules, by_date=args.by_date, duplicates=args.duplicates, copy=args.copy, cleanup_empty=args.cleanup_empty)
    except NotADirectoryError as e:
        print(f"Error: {e}")
        sys.exit(1)
    if args.json:
        print(json.dumps(summary, indent=2, sort_keys=True))
    if summary["partial"]:
        sys.exit(2)


if __name__ == "__main__":
    main()
