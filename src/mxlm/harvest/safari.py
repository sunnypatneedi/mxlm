"""Harvest Safari browsing history.

Source: ~/Library/Safari/History.db
Requires: Full Disk Access for Terminal
Output: One entry per day
"""

import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .base import apple_timestamp, write_entry

DB_PATH = Path.home() / "Library" / "Safari" / "History.db"

DESCRIPTION = "Safari browsing history"

QUERY = """\
SELECT
    hi.url,
    hv.title,
    hv.visit_time
FROM history_visits hv
JOIN history_items hi ON hv.history_item = hi.id
ORDER BY hv.visit_time ASC
"""


def source_exists() -> bool:
    return DB_PATH.exists()


def harvest(entries_dir: Path, since: str | None = None, verbose: bool = False) -> list[Path]:
    if not DB_PATH.exists():
        print(f"  Safari history not found at {DB_PATH}")
        print(f"  Grant Full Disk Access to Terminal in System Preferences → Privacy & Security")
        return []

    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
    except sqlite3.OperationalError as e:
        print(f"  Cannot open Safari history: {e}")
        return []

    since_dt = datetime.fromisoformat(since) if since else None
    by_day: dict[str, list] = defaultdict(list)

    try:
        for row in conn.execute(QUERY):
            dt = apple_timestamp(row["visit_time"])
            if since_dt and dt < since_dt:
                continue
            day = dt.strftime("%Y-%m-%d")
            by_day[day].append({
                "url": row["url"],
                "title": row["title"] or row["url"],
                "time": dt.strftime("%H:%M"),
            })
    finally:
        conn.close()

    new_entries = []
    for day, visits in sorted(by_day.items()):
        entry_name = f"safari-history-{day}.md"

        url_counts: dict[str, dict] = {}
        for v in visits:
            url = v["url"]
            if url not in url_counts:
                url_counts[url] = {"title": v["title"], "count": 0}
            url_counts[url]["count"] += 1

        top = sorted(url_counts.items(), key=lambda x: x[1]["count"], reverse=True)[:30]

        lines = [f"# Safari Browsing — {day}\n"]
        for url, info in top:
            count = f" ({info['count']}x)" if info["count"] > 1 else ""
            lines.append(f"- [{info['title'][:80]}]({url}){count}")
        lines.append("")

        frontmatter = {
            "source": "safari-history",
            "ingested": datetime.now().isoformat(),
            "type": "safari-history",
            "date": day,
            "unique_urls": len(url_counts),
        }

        result = write_entry(entries_dir, entry_name, "\n".join(lines), frontmatter)
        if result:
            new_entries.append(result)

    if verbose:
        print(f"  Harvested {len(new_entries)} days of Safari history")

    return new_entries
