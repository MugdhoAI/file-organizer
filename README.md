![File Organizer: chaos in, order out](docs/assets/file-organizer-hero.svg?v=1)

[![tests](https://github.com/MugdhoAI/file-organizer/actions/workflows/tests.yml/badge.svg)](https://github.com/MugdhoAI/file-organizer/actions/workflows/tests.yml)
[![Python 3.10 to 3.13](https://img.shields.io/badge/python-3.10%20to%203.13-blue)](https://github.com/MugdhoAI/file-organizer/actions/workflows/tests.yml)
[![Release v2.0.0](https://img.shields.io/badge/release-v2.0.0-gold)](https://github.com/MugdhoAI/file-organizer/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

# File Organizer

A command line tool that sorts a messy folder, such as Downloads, into category subfolders. Version 2.0.0 rebuilt the safety core: every run writes a JSON manifest, undo walks back through run history instead of parsing a human readable log, partial failures are reported by name, and nothing is ever deleted.

## Demo

```
$ file-organizer --path ~/Downloads --dry-run
08:19:04 | Starting organizer on /home/user/Downloads [DRY RUN]
08:19:04 | Would move: report.pdf -> Documents/report.pdf
08:19:04 | Would move: photo1.jpg -> Images/photo1.jpg
08:19:04 | Would move: song.mp3 -> Audio/song.mp3
08:19:04 | Done. 3 files organized, 0 skipped.
08:19:04 | By category: Audio 1, Documents 1, Images 1.
```

## Features

### Sorting

- **Automatic classification** into Images, Documents, Videos, Audio, Archives, Code, and Other, based on extension
- **Organize by date** with `--by-date`, into year/month folders by modification time, for example `2026/12`
- **Recursive mode** with `--recursive`, never descending into category, year, or hidden folders; `--max-depth` limits how deep it goes
- **Copy mode** with `--copy` copies instead of moving; undo removes the copies and leaves originals alone
- **Empty folder cleanup** with `--recursive --cleanup-empty`; the target and hidden folders are never removed
- **Duplicate detection** by SHA-256 hash: `--duplicates report` lists groups, `skip` leaves later copies in place, `quarantine` sorts them into a `Duplicates` folder. Nothing is ever deleted

### Safety and undo

- **Dry run** with `--dry-run` previews exactly what will move before anything happens
- **Run manifest**: every run writes `organizer_<timestamp>_manifest.json` recording each move, each per-file error, and the summary
- **Multi level undo** with `--undo` reverses the most recent run from its manifest; run it again to reverse the run before that. Folders organized before manifests existed still undo from the run log
- **Partial failure report**: a file that cannot be moved is named, with the reason, in the summary and manifest
- **Rollback on error** with `--rollback-on-error` moves everything already sorted back if any file fails
- **Collision handling** renames instead of overwriting, for example `photo_1.jpg`
- **Hidden files and symlinks are left alone** by default; `--follow-symlinks` organizes symlinks too

### Rules

- **Custom category rules** from a JSON file with `--config`: extension mapping, name rules (regex), and size rules (human sizes like `"100MB"` work). See [examples/rules.json](examples/rules.json)
- **Rule precedence**: name rules first, then size rules, then extension overrides, then the built-in map. Earlier rules win within one kind
- **Include and exclude patterns** with `--include` and `--exclude` globs; exclude wins over include
- **Older-than filter** with `--older-than 30` (or `30d`) leaves recently modified files where they are

### Scripting

- **Installable command**: `pip install .` provides `file-organizer`
- **JSON output** with `--json`, plus documented exit codes, for scripts and scheduled jobs
- **Quiet mode** with `--quiet` logs to the run log file only
- **Deterministic order**: files are processed in sorted order, so logs and summaries are reproducible
- **No external dependencies**: Python standard library only

## Safety and undo

Three promises hold on every run:

1. **Nothing is deleted.** Duplicates are reported, skipped, or quarantined, never removed. Cleanup only removes folders left empty, never the target or hidden folders.
2. **Dry-run first.** `--dry-run` shows the exact plan before a single file moves.
3. **Every run can be reversed.** The JSON manifest is the source of truth for undo, run by run, including files collected from subfolders and copies made in copy mode.

## Tech Stack

- Python 3.10+
- `pathlib` for modern object oriented path handling
- `shutil` for file move operations
- `argparse` for CLI argument parsing
- `logging` for console and file audit logging

## Getting Started

### Prerequisites

- Python 3.10 or higher. The project uses only the standard library at runtime.

### Installation

```bash
git clone https://github.com/MugdhoAI/file-organizer
cd file-organizer
pip install .
file-organizer --path ~/Downloads --dry-run
```

Running from the clone without installing also works: replace
`file-organizer` with `python main.py` in every example.

### Usage

```bash
# Preview what would happen (recommended first run)
file-organizer --path ~/Downloads --dry-run

# Actually organize the directory
file-organizer --path ~/Downloads

# Also organize files in subdirectories
file-organizer --path ~/Downloads --recursive

# Leave temp files and drafts where they are
file-organizer --path ~/Downloads --exclude "*.tmp" --exclude "draft*"

# Use your own category rules from a JSON file
file-organizer --path ~/Downloads --config rules.json

# Only organize files not modified in the last 30 days
file-organizer --path ~/Downloads --older-than 30

# Run silently: log to file only, nothing on the console
file-organizer --path ~/Downloads --quiet

# Reverse the most recent run, using its manifest
file-organizer --path ~/Downloads --undo

# Undo again to reverse the run before that
file-organizer --path ~/Downloads --undo

# Roll everything back if any single file fails to move
file-organizer --path ~/Downloads --rollback-on-error

# Sort into year/month folders instead of categories
file-organizer --path ~/Downloads --by-date

# Report duplicate files by content hash, delete nothing
file-organizer --path ~/Downloads --duplicates report

# Copy into category folders instead of moving
file-organizer --path ~/Downloads --copy

# Only PDFs, at most two folder levels deep
file-organizer --path ~/Downloads --recursive --max-depth 2 --include "*.pdf"

# Machine readable summary for scripts
file-organizer --path ~/Downloads --json
```

A config file maps extensions to category names, for example:

```json
{".nef": "Images", ".blend": "Code"}
```

Or use the structured shape for name and size rules:

```json
{
  "extensions": {".nef": "Images"},
  "name_rules": [{"pattern": "^invoice", "category": "Invoices"}],
  "size_rules": [{"min_size": "100MB", "category": "Large Files"}]
}
```

Precedence is name rules first, then size rules, then extension
overrides, then the built-in map. A typo in a rule key or a bad
regex is rejected with a clear error instead of silently doing
nothing.

## Project Structure

```
file-organizer/
├── main.py                  # CLI entry point, argument parsing, logging setup
├── pyproject.toml           # Packaging, console script, version
├── src/
│   ├── classifier.py        # Decides which category a file belongs to
│   ├── mover.py             # File moves and collision handling
│   ├── manifest.py          # Run manifests and multi level undo
│   └── duplicates.py        # SHA-256 duplicate detection
├── tests/
│   ├── test_main.py         # Classification, moves, recursive, undo
│   ├── test_manifest.py     # Manifest writing and undo history
│   ├── test_rules.py        # Name, size, and extension rules
│   ├── test_new_modes.py    # By-date, duplicates, copy mode
│   ├── test_packaging.py    # Version and console script
│   └── test_hardening.py    # Collisions, manifest round trip, rollback
├── examples/rules.json      # Example structured rules file
├── docs/                    # Hero asset and release notes
└── .github/workflows/       # CI on Python 3.10 to 3.13
```

## Running Tests

```bash
python -m unittest discover -s tests
```

151 tests cover classification, collision numbering, dry and live
runs, hidden file and symlink policy, recursive mode and max depth,
include and exclude patterns, custom rules and precedence, manifest
writing and multi level undo, partial failure and rollback, by-date
sorting, duplicate detection, copy mode, empty folder cleanup, JSON
output, exit codes, and packaging.

## What I Learned

Separating "decide what should happen" in `classifier.py` from "actually do it" in `mover.py` made the dry run feature straightforward to implement. The same code path calculates the plan whether or not it executes it. I also learned the difference between catching a specific exception such as `PermissionError` and using a bare `except:`. The specific version lets me handle expected failures, such as a locked file, while allowing unexpected bugs to surface instead of hiding them.

## Future Improvements

- [x] User defined category rules via a JSON config file instead of hardcoded extensions
- [x] `--undo` flag that reverses the last run using the log file
- [x] Optional recursive mode for subdirectories
- [x] `--older-than` flag that only organizes files not modified recently

## Scripting

`--json` prints only the run summary as JSON, which makes the tool
easy to drive from scripts and scheduled jobs:

```bash
file-organizer --path ~/Downloads --json
```

Exit codes:

- `0`: the run completed, or there was nothing to do
- `1`: the run could not start, for example a bad path or config
- `2`: the run finished but some files could not be moved. The
  summary and the run manifest name each failure and its reason

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for what changed in each version.

## Author

**Mugdho (All Asmaul Husnain)**

[GitHub](https://github.com/MugdhoAI) | [LinkedIn](https://linkedin.com/in/mugdhoai)

