"""Harvest Apple Notes from local SQLite database.

Source: ~/Library/Group Containers/group.com.apple.notes/NoteStore.sqlite
Requires: Full Disk Access for Terminal
Output: One entry per note
"""

import gzip
import re
import sqlite3
from datetime import datetime
from pathlib import Path

from .base import apple_timestamp, write_entry, sanitize_filename

DB_PATH = (
    Path.home()
    / "Library"
    / "Group Containers"
    / "group.com.apple.notes"
    / "NoteStore.sqlite"
)

DESCRIPTION = "Apple Notes from local database"

QUERY = """\
SELECT
    n.Z_PK,
    n.ZTITLE1 AS title,
    n.ZCREATIONDATE3 AS created,
    n.ZMODIFICATIONDATE1 AS modified,
    n.ZFOLDER AS folder_id,
    nd.ZDATA AS data,
    f.ZTITLE2 AS folder_name
FROM ZICCLOUDSYNCINGOBJECT n
LEFT JOIN ZICNOTEDATA nd ON nd.ZNOTE = n.Z_PK
LEFT JOIN ZICCLOUDSYNCINGOBJECT f ON n.ZFOLDER = f.Z_PK
WHERE n.ZTITLE1 IS NOT NULL
  AND n.ZMARKEDFORDELETION != 1
ORDER BY n.ZCREATIONDATE3 ASC
"""


def source_exists() -> bool:
    return DB_PATH.exists()


def _strip_html(html: str) -> str:
    """Convert Apple Notes HTML to plain text, preserving structure."""
    # Replace common block elements with newlines
    html = re.sub(r"<br\s*/?>", "\n", html, flags=re.IGNORECASE)
    html = re.sub(r"</(p|div|h[1-6]|li|tr)>", "\n", html, flags=re.IGNORECASE)
    html = re.sub(r"<(ul|ol)>", "\n", html, flags=re.IGNORECASE)
    # Checklist items
    html = re.sub(r'<tt data-field="yes">', "- [x] ", html)
    html = re.sub(r'<tt data-field="no">', "- [ ] ", html)
    # Strip remaining tags
    html = re.sub(r"<[^>]+>", "", html)
    # Decode entities
    html = html.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    html = html.replace("&nbsp;", " ").replace("&quot;", '"')
    # Clean up whitespace
    html = re.sub(r"\n{3,}", "\n\n", html)
    return html.strip()


def _decompress_note(data: bytes) -> str:
    """Decompress and decode Apple Notes content."""
    if data is None:
        return ""
    try:
        # Try gzip decompression first
        decompressed = gzip.decompress(data)
        # It's HTML — strip tags
        return _strip_html(decompressed.decode("utf-8", errors="replace"))
    except (gzip.BadGzipFile, OSError):
        # Maybe it's already plain text or a different format
        try:
            return data.decode("utf-8", errors="replace")
        except (AttributeError, UnicodeDecodeError):
            return str(data)


def harvest(entries_dir: Path, since: str | None = None, verbose: bool = False) -> list[Path]:
    """Harvest all Apple Notes."""
    if not DB_PATH.exists():
        print(f"  Apple Notes database not found at {DB_PATH}")
        print(f"  Grant Full Disk Access to Terminal in System Preferences → Privacy & Security")
        return []

    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
    except sqlite3.OperationalError as e:
        print(f"  Cannot open Apple Notes DB: {e}")
        print(f"  Grant Full Disk Access to Terminal in System Preferences → Privacy & Security")
        return []

    since_dt = datetime.fromisoformat(since) if since else None
    new_entries = []

    try:
        cursor = conn.execute(QUERY)
        for row in cursor:
            created = apple_timestamp(row["created"])
            modified = apple_timestamp(row["modified"])

            if since_dt and created < since_dt:
                continue

            title = row["title"] or "Untitled Note"
            folder = row["folder_name"] or "Notes"
            content = _decompress_note(row["data"])

            if not content or len(content) < 10:
                continue

            safe_title = sanitize_filename(title)
            date_str = created.strftime("%Y-%m-%d")
            entry_name = f"note-{date_str}-{safe_title}.md"

            body = f"# {title}\n\n{content}"

            frontmatter = {
                "source": "apple-notes",
                "ingested": datetime.now().isoformat(),
                "type": "apple-note",
                "title": title,
                "folder": folder,
                "created": date_str,
                "modified": modified.strftime("%Y-%m-%d"),
            }

            result = write_entry(entries_dir, entry_name, body, frontmatter)
            if result:
                new_entries.append(result)

    finally:
        conn.close()

    if verbose:
        print(f"  Harvested {len(new_entries)} notes")

    return new_entries
