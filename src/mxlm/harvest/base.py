"""Shared utilities for harvesters."""

from datetime import datetime, timedelta
from pathlib import Path

# Core Data epoch (2001-01-01) used by Apple's SQLite databases
CORE_DATA_EPOCH = datetime(2001, 1, 1)

# Chrome epoch (1601-01-01) — microseconds since Windows FILETIME epoch
CHROME_EPOCH = datetime(1601, 1, 1)


def apple_timestamp(ts: int | float) -> datetime:
    """Convert Apple Core Data timestamp to datetime.

    Apple uses seconds (or nanoseconds) since 2001-01-01.
    """
    if ts is None or ts == 0:
        return datetime(2000, 1, 1)
    # Nanoseconds if > 1e15, seconds otherwise
    if abs(ts) > 1e15:
        ts = ts / 1e9
    return CORE_DATA_EPOCH + timedelta(seconds=ts)


def chrome_timestamp(ts: int | float) -> datetime:
    """Convert Chrome/Chromium timestamp to datetime.

    Chrome uses microseconds since 1601-01-01.
    """
    if ts is None or ts == 0:
        return datetime(2000, 1, 1)
    return CHROME_EPOCH + timedelta(microseconds=ts)


def write_entry(
    entries_dir: Path,
    name: str,
    content: str,
    frontmatter: dict,
) -> Path | None:
    """Write a markdown entry. Returns path or None if exists."""
    entry_path = entries_dir / name
    if entry_path.exists():
        return None

    entries_dir.mkdir(parents=True, exist_ok=True)

    fm_lines = ["---"]
    for k, v in frontmatter.items():
        fm_lines.append(f"{k}: {v}")
    fm_lines.append("---")
    fm_lines.append("")

    entry_path.write_text("\n".join(fm_lines) + content + "\n")
    return entry_path


def sanitize_filename(s: str, max_len: int = 80) -> str:
    """Make a string safe for use as a filename."""
    s = s.replace("/", "-").replace("\\", "-").replace(":", "-")
    s = "".join(c for c in s if c.isalnum() or c in "-_. ")
    return s.strip()[:max_len].strip()
