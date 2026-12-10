# Changelog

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
