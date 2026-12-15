![File Organizer: chaos in, order out](docs/assets/file-organizer-hero.svg?v=1)

[![tests](https://github.com/MugdhoAI/file-organizer/actions/workflows/tests.yml/badge.svg)](https://github.com/MugdhoAI/file-organizer/actions/workflows/tests.yml)
[![Python 3.10 to 3.13](https://img.shields.io/badge/python-3.10%20to%203.13-blue)](https://github.com/MugdhoAI/file-organizer/actions/workflows/tests.yml)
[![Release v2.0.0](https://img.shields.io/badge/release-v2.0.0-gold)](https://github.com/MugdhoAI/file-organizer/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

# File Organizer

A command line tool that automatically sorts files in a directory into category subfolders such as Images, Documents, Videos, Audio, Archives, and Code based on file extension. It is designed for cleaning up folders such as Downloads without manual sorting.

## Demo

```
$ python main.py --path ~/Downloads --dry-run
08:19:04 | Starting organizer on /home/user/Downloads [DRY RUN]
08:19:04 | Would move: report.pdf -> Documents/report.pdf
08:19:04 | Would move: photo1.jpg -> Images/photo1.jpg
08:19:04 | Would move: song.mp3 -> Audio/song.mp3
08:19:04 | Done. 3 files organized, 0 skipped.
08:19:04 | By category: Audio 1, Documents 1, Images 1.
```

## Features

- **Automatic classification** sorts files into Images, Documents, Videos, Audio, Archives, Code, and Other based on extension
- **Dry run mode** previews exactly what will move before anything actually happens, using `--dry-run`
- **Recursive mode** also organizes files in subdirectories with `--recursive`, while never descending into category folders or hidden folders
- **Hidden files are left alone** dotfiles such as `.env` are never moved, so config files stay where they are
- **Collision handling** renames a file if the destination filename already exists, such as `photo_1.jpg` or `photo_2.jpg`, instead of overwriting existing data
- **Exclude patterns** leave files matching a glob, such as `*.tmp`, exactly where they are with `--exclude`
- **Custom category rules** define your own rules in a JSON file with `--config`. The original flat shape maps extensions to categories, for example `{".nef": "Images"}`. The structured shape adds name rules (regex on the file name) and size rules (byte ranges, human sizes like `"100MB"` work too). See [examples/rules.json](examples/rules.json)
- **Rule precedence** name rules win first, then size rules, then extension overrides, then the built-in map. Within one kind, earlier rules win
- **Include patterns** only organize files matching a glob with `--include`; exclude patterns still win over include patterns
- **Max depth** limit how deep a recursive run descends with `--max-depth`
- **Older-than filter** only organizes files not modified recently with `--older-than 30` (or `--older-than 30d`), so files still being worked on stay where they are
- **Quiet mode** logs to the run log file only, with no console output, using `--quiet`; handy for scheduled runs
- **Undo** reverses runs from their JSON manifest with `--undo`, moving files back to their original locations under their original names, including files collected from subfolders by a recursive run. Repeated `--undo` walks back through earlier runs, one run at a time. Directories organized before manifests existed still undo from the run log
- **Run manifest** every run writes an `organizer_<timestamp>_manifest.json` file recording each move, each per-file error, and the summary, so undo never has to parse the human readable log
- **Partial failure report** if a file cannot be moved, the summary and manifest name it and the reason, and the run is marked partial instead of pretending everything worked
- **Rollback on error** with `--rollback-on-error`, a partial run moves everything it already sorted back to where it came from
- **Organize by date** sort into year/month folders by modification time with `--by-date`, for example `2026/12`. Recursive runs never descend into year folders
- **Duplicate detection** files with identical content are found by SHA-256 hash. `--duplicates report` only lists the groups, `skip` leaves later copies in place, and `quarantine` sorts later copies into a `Duplicates` folder. Nothing is ever deleted
- **Copy mode** copy files into category folders instead of moving them with `--copy`. Undo removes the copies and leaves the originals alone
- **Empty folder cleanup** with `--recursive --cleanup-empty`, folders left empty after their files were organized are removed. The target folder and hidden folders are never removed
- **Symlink policy** symlinked files are left alone by default; pass `--follow-symlinks` to organize them too
- **Logging** writes a timestamped `.log` file into the target directory so every move can be reviewed later
- **Run summary** `organize()` returns a dict with moved count, skipped count, dry run flag, and per-category counts under `by_category`, so scripts can check the result
- **Deterministic order** files are processed in sorted order, so the log and the summary come out the same way every time for the same directory
- **No external dependencies** uses only the Python standard library: `pathlib`, `shutil`, `argparse`, `hashlib`, and `logging`
- **Installable command** `pip install .` provides the `file-organizer` command; `--json` output and documented exit codes make it script friendly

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
python main.py --path ~/Downloads --dry-run

# Actually organize the directory
python main.py --path ~/Downloads

# Also organize files in subdirectories
python main.py --path ~/Downloads --recursive

# Leave temp files and drafts where they are
python main.py --path ~/Downloads --exclude "*.tmp" --exclude "draft*"

# Use your own category rules from a JSON file
python main.py --path ~/Downloads --config rules.json

# Only organize files not modified in the last 30 days
python main.py --path ~/Downloads --older-than 30

# Run silently: log to file only, nothing on the console
python main.py --path ~/Downloads --quiet

# Reverse the most recent run, using its manifest
python main.py --path ~/Downloads --undo

# Undo again to reverse the run before that
python main.py --path ~/Downloads --undo

# Roll everything back if any single file fails to move
python main.py --path ~/Downloads --rollback-on-error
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
├── main.py              # CLI entry point, argument parsing, logging setup
├── src/
│   ├── classifier.py    # Decides which category a file belongs to
│   └── mover.py         # Handles file moves and collision handling
├── tests/
│   └── test_main.py     # Unit tests for classification and collision logic
└── .gitignore
```

## Running Tests

```bash
python -m unittest discover tests
```

The suite covers classification (including new extensions and case
insensitivity), collision numbering, live and dry run moves, hidden
file skipping, recursive mode, repeated runs in one process, sorted
run order, exclude patterns, custom category rules from a JSON config,
undo from the run log, and per-category summary counts.

## What I Learned

Separating "decide what should happen" in `classifier.py` from "actually do it" in `mover.py` made the dry run feature straightforward to implement. The same code path calculates the plan whether or not it executes it. I also learned the difference between catching a specific exception such as `PermissionError` and using a bare `except:`. The specific version lets me handle expected failures, such as a locked file, while allowing unexpected bugs to surface instead of hiding them.

## Future Improvements

- [x] User defined category rules via a JSON config file instead of hardcoded extensions
- [x] `--undo` flag that reverses the last run using the log file
- [x] Optional recursive mode for subdirectories
- [x] `--older-than` flag that only organizes files not modified recently

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for what changed in each version.

## Author

**Mugdho (All Asmaul Husnain)**

[GitHub](https://github.com/MugdhoAI) | [LinkedIn](https://linkedin.com/in/mugdhoai)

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
