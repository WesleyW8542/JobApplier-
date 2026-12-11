"""Validation for knowledge file paths like ``projects/job-tracker.md``.

Paths are only database keys (never filesystem paths), but they're still strictly
validated so they display safely and import cleanly from Obsidian vaults.
"""

import re

MAX_PATH_LENGTH = 255
MAX_DEPTH = 5
_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.\-()&']{0,99}$")


class InvalidPathError(ValueError):
    """Message is safe to show to the user."""


def normalize_path(raw: str) -> str:
    path = raw.strip().replace("\\", "/").strip("/")
    path = re.sub(r"/{2,}", "/", path)
    if not path.lower().endswith(".md"):
        path += ".md"
    if len(path) > MAX_PATH_LENGTH:
        raise InvalidPathError("Path is too long.")
    segments = path.split("/")
    if len(segments) > MAX_DEPTH:
        raise InvalidPathError(f"Folders can be at most {MAX_DEPTH - 1} levels deep.")
    for seg in segments:
        if seg in (".", "..") or not _SEGMENT.match(seg) or seg.endswith((" ", ".")):
            raise InvalidPathError(
                "Use letters, numbers, spaces, dashes, underscores or dots in names, "
                "starting with a letter or number."
            )
    return path
