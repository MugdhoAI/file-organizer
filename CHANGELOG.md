# Changelog

## 2.1.0 - 2027-01-01

### Added

- Compound extension handling: `.tar.gz` and friends classify by
  longest suffix, and a config override for `.tar.gz` no longer
  captures plain `.gz` files.
- More recognized formats: `.azw3`, `.mts`, `.wma`, `.deb`,
  `.msi`, `.apk`, `.cbz`, `.lua`, `.kts`, and others.

### Fixed

- Negative `--older-than` and `--max-depth` values are rejected
  before anything moves.
- A file that vanishes mid-run is recorded as one skipped error
  instead of crashing the run, in every mode.
- Duplicate detection ignores empty files and unreadable files
  instead of reporting placeholders or crashing.
- Run manifests are written atomically, so a crash mid-write
  cannot leave a half-written manifest that undo cannot parse.
- A bare `.` extension in a config file is rejected.

## 2.0.0 - 2026-12-15

### Added

- Run manifests: every run writes a JSON manifest recording each
  move, each per-file error, and the summary.
- Multi level undo from manifests. Repeated `--undo` walks back
  through earlier runs, one run at a time. Directories organized
  before manifests existed still undo from the run log.
- Partial failure report and `--rollback-on-error`.
- Symlink policy: symlinks are skipped by default,
  `--follow-symlinks` organizes them.
- Rules engine: structured config with name rules (regex), size
  rules (ranges and human sizes), include patterns, and
  `--max-depth`. Precedence is name, then size, then extension.
- `--by-date` sorts into year/month folders by modification time.
- Duplicate detection by SHA-256 with `--duplicates report`,
  `skip`, or `quarantine`. Nothing is ever deleted.
- `--copy` copies instead of moving; undo removes the copies.
- `--cleanup-empty` removes folders emptied by a recursive run.
- Installable `file-organizer` command, `--json` summary output,
  and documented exit codes (0 done, 1 could not start,
  2 partial failure).

### Changed

- Undo reads the run manifest instead of parsing the human
  readable log. This is the breaking internal change behind the
  major version bump; old directories still undo from their log.
- Python 3.10 or higher is now required.

## 1.1.0 - 2026-12-10

### Added

- `--quiet` flag: log lines go to the run log file only, with no
  console output, for scheduled runs.
- `--version` flag: prints the version and exits.
- More extensions in the category map: `.avif` and `.jfif` (Images),
  `.m4v` and `.3gp` (Videos), `.aiff` and `.m4b` (Audio), `.zst` and
  `.tgz` (Archives), `.ipynb`, `.swift`, and `.kt` (Code).

### Fixed

- Config category names with path separators, such as
  `"../Escaped"`, are now rejected when the config file is loaded.
  Before, such a category could move files outside the target
  directory.
- Recursive runs now only collect regular files, matching
  non-recursive mode. A broken symlink in a subfolder is skipped
  instead of being moved.

### Tests

- Coverage for files skipped when a move is denied, config file
  error paths, and `--older-than` parsing variants.

## Before 1.1.0

Earlier work was unversioned. It included the core organizer with
dry run and collision handling, recursive mode, exclude patterns,
custom category rules from a JSON config, the `--older-than` flag,
and `--undo` from the run log.
