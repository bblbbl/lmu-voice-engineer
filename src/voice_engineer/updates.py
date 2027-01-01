"""Asks GitHub whether there is a newer version. Downloads nothing."""

import json
import re
import urllib.request

from .web import ssl_context

REPOSITORY = "bblbbl/lmu-voice-engineer"
TIMEOUT_SECONDS = 10.0
MAX_BYTES = 5_000_000
CHECK_SECONDS = 24 * 60 * 60

# Not "latest", which leaves out pre-releases.
_URL = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=20"
_VERSION = re.compile(r"(\d{1,6})\.(\d{1,6})\.(\d{1,6})", re.ASCII)


def newest_version() -> str | None:
    """The newest published version, such as "0.2.0". Blocks for seconds.

    Raises OSError, HTTPException or ValueError if GitHub cannot be asked or
    answers something unexpected.
    """
    # GitHub requires a name. It says nothing about the user.
    request = urllib.request.Request(_URL, headers={"User-Agent": "voice-engineer"})
    with urllib.request.urlopen(
        request, timeout=TIMEOUT_SECONDS, context=ssl_context()
    ) as response:
        releases = json.loads(response.read(MAX_BYTES))
    if not isinstance(releases, list):
        raise ValueError("Expected a list of releases")
    versions = [
        release["tag_name"].removeprefix("v")
        for release in releases
        if isinstance(release, dict)
        and isinstance(release.get("tag_name"), str)
        and not release.get("draft")
    ]
    return max(filter(_parse, versions), key=_parse, default=None)


def is_newer(version: str | None, current: str) -> bool:
    """False if either of them is not a version like 1.2.3."""
    new, old = _parse(version or ""), _parse(current)
    return new is not None and old is not None and new > old


def is_due(checked: int | None, now: float) -> bool:
    """Whether to ask again. A time in the future means that the clock was wrong."""
    return checked is None or not 0 <= now - checked < CHECK_SECONDS


def release_page(version: str) -> str:
    return f"https://github.com/{REPOSITORY}/releases/tag/v{version}"


def _parse(version: str) -> tuple[int, ...] | None:
    match = _VERSION.fullmatch(version)
    return tuple(map(int, match.groups())) if match else None
