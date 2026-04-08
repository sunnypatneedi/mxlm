"""Harvest Chrome history and bookmarks.

Source: ~/Library/Application Support/Google/Chrome/Default/
  - History (SQLite) → browsing history
  - Bookmarks (JSON) → saved bookmarks
Output: One entry per day (history), one entry per bookmark folder
"""

import json
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .base import chrome_timestamp, write_entry

CHROME_DIR = Path.home() / "Library" / "Application Support" / "Google" / "Chrome" / "Default"
HISTORY_DB = CHROME_DIR / "History"
BOOKMARKS_FILE = CHROME_DIR / "Bookmarks"

DESCRIPTION = "Chrome browsing history and bookmarks"

HISTORY_QUERY = """\
SELECT u.url, u.title, u.visit_count, v.visit_time
FROM visits v
JOIN urls u ON v.url = u.id
WHERE u.url NOT LIKE 'chrome://%'
  AND u.url NOT LIKE 'chrome-extension://%'
ORDER BY v.visit_time ASC
"""


def source_exists() -> bool:
    return HISTORY_DB.exists() or BOOKMARKS_FILE.exists()


def harvest(entries_dir: Path, since: str | None = None, verbose: bool = False) -> list[Path]:
    """Harvest Chrome history and bookmarks."""
    new_entries = []
    new_entries.extend(_harvest_bookmarks(entries_dir, verbose))
    new_entries.extend(_harvest_history(entries_dir, since, verbose))
    return new_entries


def _harvest_bookmarks(entries_dir: Path, verbose: bool) -> list[Path]:
    if not BOOKMARKS_FILE.exists():
        if verbose:
            print("  Chrome bookmarks file not found")
        return []

    data = json.loads(BOOKMARKS_FILE.read_text())
    new_entries = []

    for root_name, root_node in data.get("roots", {}).items():
        if not isinstance(root_node, dict):
            continue
        bookmarks = _walk_bookmark_tree(root_node, [])
        if not bookmarks:
            continue

        # Group by folder path
        by_folder: dict[str, list] = defaultdict(list)
        for bm in bookmarks:
            folder = " / ".join(bm["path"]) if bm["path"] else root_name
            by_folder[folder].append(bm)

        for folder, bms in by_folder.items():
            safe_folder = folder.replace("/", "-").replace(" ", "").strip("-")[:60]
            entry_name = f"chrome-bookmarks-{safe_folder}.md"

            lines = [f"# Chrome Bookmarks — {folder}\n"]
            for bm in sorted(bms, key=lambda b: b.get("date_added", 0), reverse=True):
                date = ""
                if bm.get("date_added"):
                    date = f" — {chrome_timestamp(bm['date_added']).strftime('%Y-%m-%d')}"
                lines.append(f"- [{bm['name']}]({bm['url']}){date}")

            lines.append("")

            frontmatter = {
                "source": "chrome-bookmarks",
                "ingested": datetime.now().isoformat(),
                "type": "chrome-bookmark",
                "folder": folder,
                "count": len(bms),
            }

            result = write_entry(entries_dir, entry_name, "\n".join(lines), frontmatter)
            if result:
                new_entries.append(result)

    if verbose:
        print(f"  Harvested {len(new_entries)} bookmark folders")

    return new_entries


def _walk_bookmark_tree(node: dict, path: list[str]) -> list[dict]:
    """Recursively extract bookmarks from Chrome's bookmark tree."""
    results = []
    if node.get("type") == "url":
        results.append({
            "name": node.get("name", ""),
            "url": node.get("url", ""),
            "date_added": int(node.get("date_added", 0)),
            "path": path,
        })
    for child in node.get("children", []):
        child_path = path + [node["name"]] if node.get("name") else path
        results.extend(_walk_bookmark_tree(child, child_path))
    return results


def _harvest_history(entries_dir: Path, since: str | None, verbose: bool) -> list[Path]:
    if not HISTORY_DB.exists():
        if verbose:
            print("  Chrome history database not found")
        return []

    # Chrome locks the DB while running — copy it first
    import shutil
    import tempfile

    tmp = Path(tempfile.mktemp(suffix=".db"))
    try:
        shutil.copy2(HISTORY_DB, tmp)
        conn = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
    except (sqlite3.OperationalError, OSError) as e:
        if verbose:
            print(f"  Cannot read Chrome history: {e}")
            print(f"  Try closing Chrome first")
        return []

    since_dt = datetime.fromisoformat(since) if since else None

    # Group by day
    by_day: dict[str, list] = defaultdict(list)
    try:
        for row in conn.execute(HISTORY_QUERY):
            dt = chrome_timestamp(row["visit_time"])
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
        tmp.unlink(missing_ok=True)

    new_entries = []
    for day, visits in sorted(by_day.items()):
        entry_name = f"chrome-history-{day}.md"

        # Deduplicate and count
        url_counts: dict[str, dict] = {}
        for v in visits:
            url = v["url"]
            if url not in url_counts:
                url_counts[url] = {"title": v["title"], "count": 0, "first": v["time"]}
            url_counts[url]["count"] += 1

        # Top 30 by visit count
        top = sorted(url_counts.items(), key=lambda x: x[1]["count"], reverse=True)[:30]

        lines = [f"# Browsing — {day}\n"]
        for url, info in top:
            count = f" ({info['count']}x)" if info["count"] > 1 else ""
            lines.append(f"- [{info['title'][:80]}]({url}){count}")
        lines.append("")

        frontmatter = {
            "source": "chrome-history",
            "ingested": datetime.now().isoformat(),
            "type": "chrome-history",
            "date": day,
            "unique_urls": len(url_counts),
            "total_visits": len(visits),
        }

        result = write_entry(entries_dir, entry_name, "\n".join(lines), frontmatter)
        if result:
            new_entries.append(result)

    if verbose:
        print(f"  Harvested {len(new_entries)} days of browsing history")

    return new_entries
