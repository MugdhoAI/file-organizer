# Contributing

Thanks for looking at file-organizer. Small, focused pull requests
are welcome.

## Setup

```bash
git clone https://github.com/MugdhoAI/file-organizer
cd file-organizer
pip install .
file-organizer --path ~/Downloads --dry-run
```

Python 3.10 or higher. The tool uses only the standard library at
runtime, so there is nothing else to install.

## Tests

```bash
python -m unittest discover -s tests
```

Every change should keep the full suite green, and new behavior
needs a test that fails without it.

## Pull requests

- One change per pull request, with a clear title
- Explain what changed and why, and name the tests you ran
- Safety rules are not negotiable: nothing is deleted, dry-run
  stays exact, and every run stays undoable from its manifest
- No new runtime dependencies without discussion first
