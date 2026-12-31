"""
classifier.py

Decides which category a file belongs to, based on its extension.
No file-system operations happen here on purpose — this module only
answers questions, it never moves or touches files. Keeping "decide"
separate from "act" makes the code easier to test and easier to reason
about when something goes wrong.
"""

import json
import re
from pathlib import Path

# Extension -> category name.
# Add more mappings here as you need them; this dict is the single
# source of truth for classification rules.
CATEGORY_MAP: dict[str, str] = {
    # Images
    ".jpg": "Images", ".jpeg": "Images", ".png": "Images",
    ".gif": "Images", ".svg": "Images", ".webp": "Images",
    ".bmp": "Images", ".tiff": "Images", ".tif": "Images",
    ".ico": "Images", ".heic": "Images", ".raw": "Images",
    ".psd": "Images", ".avif": "Images", ".jfif": "Images",
    # Documents
    ".pdf": "Documents", ".doc": "Documents", ".docx": "Documents",
    ".txt": "Documents", ".md": "Documents", ".xlsx": "Documents",
    ".csv": "Documents", ".pptx": "Documents",
    ".xls": "Documents", ".ppt": "Documents", ".odt": "Documents",
    ".ods": "Documents", ".odp": "Documents", ".epub": "Documents",
    ".mobi": "Documents", ".rtf": "Documents", ".azw3": "Documents",
    ".tex": "Documents", ".pages": "Documents", ".numbers": "Documents",
    # Videos
    ".mp4": "Videos", ".mov": "Videos", ".avi": "Videos", ".mkv": "Videos",
    ".webm": "Videos", ".mpg": "Videos", ".mpeg": "Videos",
    ".wmv": "Videos", ".flv": "Videos", ".m4v": "Videos",
    ".3gp": "Videos", ".mts": "Videos", ".m2ts": "Videos",
    ".ogv": "Videos",
    # Audio
    ".mp3": "Audio", ".wav": "Audio", ".flac": "Audio",
    ".ogg": "Audio", ".opus": "Audio", ".m4a": "Audio", ".aac": "Audio",
    ".aiff": "Audio", ".m4b": "Audio", ".wma": "Audio",
    ".mid": "Audio", ".midi": "Audio", ".amr": "Audio",
    # Archives
    ".zip": "Archives", ".rar": "Archives", ".7z": "Archives", ".tar": "Archives",
    ".gz": "Archives", ".xz": "Archives", ".bz2": "Archives",
    ".dmg": "Archives", ".iso": "Archives", ".zst": "Archives",
    ".tgz": "Archives", ".cbz": "Archives", ".cbr": "Archives",
    ".deb": "Archives", ".rpm": "Archives", ".msi": "Archives",
    ".apk": "Archives", ".exe": "Archives", ".pkg": "Archives",
    # Code
    ".py": "Code", ".js": "Code", ".html": "Code", ".css": "Code",
    ".json": "Code", ".java": "Code", ".cpp": "Code",
    ".ts": "Code", ".tsx": "Code", ".jsx": "Code", ".c": "Code",
    ".h": "Code", ".hpp": "Code", ".go": "Code", ".rs": "Code",
    ".rb": "Code", ".php": "Code", ".sql": "Code", ".yaml": "Code",
    ".yml": "Code", ".toml": "Code", ".sh": "Code", ".xml": "Code",
    ".ipynb": "Code", ".swift": "Code", ".kt": "Code",
    ".kts": "Code", ".scala": "Code", ".lua": "Code", ".pl": "Code",
    ".ps1": "Code", ".bat": "Code",
}

# Compound extensions whose meaning is more than the final suffix.
# A plain ".gz" is already an archive, but a user override for
# ".tar.gz" should not also capture every other gzip file, so the
# longest matching suffix wins in classify().
COMPOUND_CATEGORY_MAP: dict[str, str] = {
    ".tar.gz": "Archives", ".tar.bz2": "Archives",
    ".tar.xz": "Archives", ".tar.zst": "Archives",
    ".tar.lz4": "Archives",
}

FALLBACK_CATEGORY = "Other"

# Every category folder the organizer can create. Used to keep the
# recursive walk out of folders from earlier runs.
CATEGORIES: list[str] = sorted(set(CATEGORY_MAP.values()) | {FALLBACK_CATEGORY})


def load_category_overrides(config_path: Path) -> dict[str, str]:
    """
    Read user-defined category rules from a JSON file.

    The file maps extensions to category names, for example:
        {".nef": "Images", ".blend": "Code"}
    Keys must start with a dot and values must be non-empty strings.
    Extensions are lowercased on load, so ".NEF" and ".nef" mean the
    same thing. Category names must be plain folder names: a value
    with a path separator, such as "../Escaped", is rejected,
    because the category is joined onto the target directory and
    anything else could move files outside it.

    Raises:
        ValueError: If the file is not a JSON object, or a rule is
            malformed.
        OSError: If the file cannot be read.
    """
    with open(config_path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(
            f"{config_path} must contain a JSON object mapping "
            "extensions to categories."
        )
    overrides: dict[str, str] = {}
    for extension, category in data.items():
        if (not isinstance(extension, str) or len(extension) < 2
                or not extension.startswith(".")
                or "/" in extension or "\\" in extension
                or any(char.isspace() for char in extension)):
            raise ValueError(
                f"Bad extension in {config_path}: {extension!r} "
                "(extensions must start with a dot)."
            )
        if not isinstance(category, str) or not category.strip():
            raise ValueError(
                f"Bad category in {config_path} for {extension!r}: "
                "categories must be non-empty strings."
            )
        name = category.strip()
        if "/" in name or "\\" in name or name in (".", ".."):
            raise ValueError(
                f"Bad category in {config_path} for {extension!r}: "
                f"{name!r} is not a plain folder name. Categories "
                "must not contain path separators."
            )
        overrides[extension.lower()] = name
    return overrides


def classify(file_path: Path, overrides: dict[str, str] | None = None) -> str:
    """
    Determine the category folder a file should be sorted into.

    Args:
        file_path: Path to the file being classified.
        overrides: Optional user-defined rules, as returned by
            load_category_overrides. They win over the built-in map,
            so a user can reassign an extension or add a new one.

    Returns:
        The category name (e.g. "Images", "Documents"). Files whose
        extension isn't in CATEGORY_MAP fall back to "Other" rather
        than being skipped, so nothing is ever left unaccounted for.
    """
    suffixes = [suffix.lower() for suffix in file_path.suffixes]
    candidates = [
        "".join(suffixes[index:]) for index in range(len(suffixes))
    ]
    if overrides:
        for candidate in candidates:
            category = overrides.get(candidate)
            if category is not None:
                return category
    for candidate in candidates:
        category = COMPOUND_CATEGORY_MAP.get(candidate)
        if category is not None:
            return category
    extension = suffixes[-1] if suffixes else ""
    return CATEGORY_MAP.get(extension, FALLBACK_CATEGORY)


SIZE_UNITS = {
    "b": 1, "kb": 1024, "mb": 1024 ** 2,
    "gb": 1024 ** 3, "tb": 1024 ** 4,
}


def parse_size(value) -> int:
    """
    Parse a byte count given as a number or a human string such
    as "512KB", "100 MB", or "2GB". Units are binary, so 1KB is
    1024 bytes, matching how file sizes are usually reported.
    """
    if isinstance(value, int) and not isinstance(value, bool):
        if value < 0:
            raise ValueError("size must not be negative")
        return value
    if isinstance(value, str):
        match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]{1,2})?\s*", value)
        if match:
            number = float(match.group(1))
            unit = (match.group(2) or "b").lower()
            if unit in SIZE_UNITS:
                return int(number * SIZE_UNITS[unit])
    raise ValueError(
        f"invalid size {value!r} (expected bytes or a value "
        'like "512KB" or "100MB")')


def _validate_category(config_path: Path, where: str, category) -> str:
    if not isinstance(category, str) or not category.strip():
        raise ValueError(
            f"Bad category in {config_path} for {where}: "
            "categories must be non-empty strings."
        )
    name = category.strip()
    if "/" in name or "\\" in name or name in (".", ".."):
        raise ValueError(
            f"Bad category in {config_path} for {where}: "
            f"{name!r} is not a plain folder name. Categories "
            "must not contain path separators."
        )
    return name


def load_rules_config(config_path: Path) -> dict:
    """
    Read the full rules config from a JSON file.

    Two shapes are accepted. The original flat shape maps
    extensions to categories: {".nef": "Images"}. The structured
    shape groups rules by kind:

        {
          "extensions": {".nef": "Images"},
          "name_rules": [
            {"pattern": "^invoice", "category": "Invoices"}
          ],
          "size_rules": [
            {"min_bytes": 104857600, "category": "Large Files"}
          ]
        }

    Unknown top level keys in the structured shape are rejected
    so a typo like "extenions" fails loudly instead of silently
    doing nothing.

    Returns:
        A dict with "extensions", "name_rules", and "size_rules".
    """
    with open(config_path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(
            f"{config_path} must contain a JSON object of rules."
        )
    structured_keys = {"extensions", "name_rules", "size_rules"}
    if not structured_keys & set(data):
        return {
            "extensions": load_category_overrides(config_path),
            "name_rules": [],
            "size_rules": [],
        }
    unknown = set(data) - structured_keys
    if unknown:
        raise ValueError(
            f"Unknown rule keys in {config_path}: "
            f"{', '.join(sorted(unknown))}. Expected only "
            "extensions, name_rules, and size_rules."
        )
    extensions_data = data.get("extensions", {})
    if not isinstance(extensions_data, dict):
        raise ValueError(
            f'"extensions" in {config_path} must be an object '
            "mapping extensions to categories."
        )
    extensions: dict[str, str] = {}
    for extension, category in extensions_data.items():
        if (len(extension) < 2 or not extension.startswith(".")
                    or "/" in extension or "\\" in extension
                    or any(char.isspace() for char in extension)):
            raise ValueError(
                f"Bad extension in {config_path}: {extension!r} "
                "(extensions must start with a dot)."
            )
        extensions[extension.lower()] = _validate_category(
            config_path, repr(extension), category)
    name_rules = data.get("name_rules", [])
    size_rules = data.get("size_rules", [])
    if not isinstance(name_rules, list):
        raise ValueError(f'"name_rules" in {config_path} must be a list.')
    if not isinstance(size_rules, list):
        raise ValueError(f'"size_rules" in {config_path} must be a list.')
    checked_name_rules = []
    for index, rule in enumerate(name_rules):
        where = f"name_rules[{index}]"
        if not isinstance(rule, dict):
            raise ValueError(f"{where} in {config_path} must be an object.")
        pattern = rule.get("pattern")
        if not isinstance(pattern, str) or not pattern:
            raise ValueError(
                f"{where} in {config_path} needs a non-empty "
                '"pattern" regex string.')
        try:
            re.compile(pattern)
        except re.error as error:
            raise ValueError(
                f"Bad regex in {config_path} for {where}: "
                f"{pattern!r} ({error}).")
        checked_name_rules.append({
            "pattern": pattern,
            "category": _validate_category(
                config_path, where, rule.get("category")),
        })
    checked_size_rules = []
    for index, rule in enumerate(size_rules):
        where = f"size_rules[{index}]"
        if not isinstance(rule, dict):
            raise ValueError(f"{where} in {config_path} must be an object.")
        checked = {"category": _validate_category(
            config_path, where, rule.get("category"))}
        for key, alias in (("min_bytes", "min_size"),
                           ("max_bytes", "max_size")):
            value = rule.get(key, rule.get(alias))
            if value is None:
                continue
            try:
                checked[key] = parse_size(value)
            except ValueError as error:
                raise ValueError(
                    f"{where} in {config_path}: {error}.")
        if "min_bytes" not in checked and "max_bytes" not in checked:
            raise ValueError(
                f"{where} in {config_path} needs min_bytes, "
                "max_bytes, or both.")
        if ("min_bytes" in checked and "max_bytes" in checked
                and checked["min_bytes"] > checked["max_bytes"]):
            raise ValueError(
                f"{where} in {config_path}: min_bytes is larger "
                "than max_bytes, so the rule can never match.")
        checked_size_rules.append(checked)
    return {
        "extensions": extensions,
        "name_rules": checked_name_rules,
        "size_rules": checked_size_rules,
    }


def match_name_rules(file_path: Path, name_rules: list[dict]) -> str | None:
    """
    Return the category of the first name rule whose regex
    matches the file name, or None. Rules are checked in config
    order, so earlier rules win over later ones.
    """
    for rule in name_rules:
        if re.search(rule["pattern"], file_path.name, re.IGNORECASE):
            return rule["category"]
    return None


def match_size_rules(size_bytes: int, size_rules: list[dict]) -> str | None:
    """
    Return the category of the first size rule whose byte range
    contains size_bytes, or None. Bounds are inclusive.
    """
    for rule in size_rules:
        if "min_bytes" in rule and size_bytes < rule["min_bytes"]:
            continue
        if "max_bytes" in rule and size_bytes > rule["max_bytes"]:
            continue
        return rule["category"]
    return None


def classify_with_rules(file_path: Path, rules: dict | None = None,
                        size_bytes: int | None = None) -> str:
    """
    Decide a category using the full rule set.

    Precedence, highest first:
    1. Name rules, in config order. A name is the most specific
       signal a user can give, for example invoices.
    2. Size rules, in config order, when the size is known.
    3. Extension overrides from the config.
    4. The built-in extension map, then Other.
    """
    if rules:
        category = match_name_rules(file_path, rules.get("name_rules", []))
        if category is not None:
            return category
        if size_bytes is not None:
            category = match_size_rules(
                size_bytes, rules.get("size_rules", []))
            if category is not None:
                return category
        return classify(file_path, rules.get("extensions") or None)
    return classify(file_path)
