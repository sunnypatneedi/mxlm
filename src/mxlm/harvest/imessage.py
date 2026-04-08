"""Harvest iMessage conversations from local SQLite database.

Source: ~/Library/Messages/chat.db
Requires: Full Disk Access for Terminal in System Preferences
Output: One entry per conversation per day
"""

import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .base import apple_timestamp, write_entry

DB_PATH = Path.home() / "Library" / "Messages" / "chat.db"

DESCRIPTION = "iMessage conversations from local database"

QUERY = """\
SELECT
    m.ROWID,
    m.text,
    m.date,
    m.is_from_me,
    m.cache_has_attachments,
    h.id AS contact_id,
    c.display_name AS chat_name,
    c.chat_identifier,
    c.style AS chat_style
FROM message m
LEFT JOIN handle h ON m.handle_id = h.ROWID
LEFT JOIN chat_message_join cmj ON m.ROWID = cmj.message_id
LEFT JOIN chat c ON cmj.chat_id = c.ROWID
WHERE m.text IS NOT NULL AND m.text != ''
ORDER BY m.date ASC
"""


def source_exists() -> bool:
    return DB_PATH.exists()


def harvest(entries_dir: Path, since: str | None = None, verbose: bool = False) -> list[Path]:
    """Harvest all iMessage conversations.

    Groups messages by conversation + day → one entry each.
    """
    if not DB_PATH.exists():
        print(f"  iMessage database not found at {DB_PATH}")
        print(f"  Grant Full Disk Access to Terminal in System Preferences → Privacy & Security")
        return []

    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
    except sqlite3.OperationalError as e:
        print(f"  Cannot open iMessage DB: {e}")
        print(f"  Grant Full Disk Access to Terminal in System Preferences → Privacy & Security")
        return []

    since_dt = datetime.fromisoformat(since) if since else None

    # Group messages by (chat_identifier, date_str)
    conversations: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    chat_meta: dict[str, dict] = {}

    try:
        cursor = conn.execute(QUERY)
        total = 0
        for row in cursor:
            dt = apple_timestamp(row["date"])

            if since_dt and dt < since_dt:
                continue

            chat_id = row["chat_identifier"] or row["contact_id"] or "unknown"
            day_str = dt.strftime("%Y-%m-%d")

            conversations[chat_id][day_str].append({
                "time": dt.strftime("%H:%M"),
                "text": row["text"],
                "is_from_me": bool(row["is_from_me"]),
                "has_attachment": bool(row["cache_has_attachments"]),
            })

            if chat_id not in chat_meta:
                chat_meta[chat_id] = {
                    "name": row["chat_name"] or row["contact_id"] or chat_id,
                    "is_group": row["chat_style"] == 43,  # 43 = group chat
                    "contact": row["contact_id"] or "",
                }

            total += 1

        if verbose:
            print(f"  Read {total} messages across {len(conversations)} conversations")

    finally:
        conn.close()

    # Write entries
    new_entries = []
    for chat_id, days in conversations.items():
        meta = chat_meta.get(chat_id, {})
        display_name = meta.get("name", chat_id)
        safe_name = display_name.replace("+", "").replace(" ", "-").replace("@", "_")
        # Keep only alnum, dash, underscore
        safe_name = "".join(c for c in safe_name if c.isalnum() or c in "-_")[:60]

        for day_str, messages in sorted(days.items()):
            entry_name = f"imessage-{safe_name}-{day_str}.md"

            lines = [
                f"# iMessage with {display_name} — {day_str}\n",
            ]

            for msg in messages:
                sender = "Me" if msg["is_from_me"] else display_name
                text = msg["text"].replace("\n", "\n> ")
                attachment = " [attachment]" if msg["has_attachment"] else ""
                lines.append(f"**{msg['time']} {sender}**: {text}{attachment}\n")

            frontmatter = {
                "source": "imessage",
                "ingested": datetime.now().isoformat(),
                "type": "imessage",
                "contact": meta.get("contact", ""),
                "chat_name": display_name,
                "date": day_str,
                "message_count": len(messages),
                "is_group": meta.get("is_group", False),
            }

            result = write_entry(entries_dir, entry_name, "\n".join(lines), frontmatter)
            if result:
                new_entries.append(result)

    return new_entries
