"""Knowledge Timeline — track how your thinking evolves over time.

Compare what you knew/thought about any topic across different time periods.
Uses entry timestamps and wiki article created/updated dates.

Usage:
  mxlm timeline "privacy-first AI"              Show evolution of this topic
  mxlm timeline "privacy-first AI" --from 2026-01 --to 2026-04
"""

from datetime import datetime
from pathlib import Path

from .config import Config
from .wiki import Wiki


def build_timeline(
    config: Config, topic: str,
    from_date: str | None = None, to_date: str | None = None,
    verbose: bool = False,
) -> list[dict]:
    """Build a chronological timeline of knowledge about a topic.

    Uses QMD search if available, falls back to grep.
    """
    from .search import qmd_available, search_all

    events: list[dict] = []

    # Search entries for topic mentions
    if qmd_available():
        results = search_all(topic, limit=20)
        for r in results:
            path = r["path"]
            content = r["content"]

            # Try to extract date from the path or content
            date = _extract_date(path, content)
            if date:
                events.append({
                    "date": date,
                    "source": path,
                    "snippet": _extract_snippet(content, topic),
                    "score": r.get("score", 0),
                })
    else:
        # Fallback: scan entries for keyword match
        if config.entries_dir.exists():
            for entry in sorted(config.entries_dir.glob("*.md")):
                content = entry.read_text()
                if topic.lower() in content.lower():
                    date = _extract_date(entry.name, content)
                    if date:
                        events.append({
                            "date": date,
                            "source": entry.name,
                            "snippet": _extract_snippet(content, topic),
                        })

    # Also scan wiki articles
    wiki = Wiki(config.wiki_dir)
    for path in wiki.list_articles():
        content = path.read_text()
        if topic.lower() in content.lower():
            # Get created/updated from frontmatter
            for line in content.split("\n"):
                if line.startswith("created:"):
                    date = line.split(":", 1)[1].strip()
                    events.append({
                        "date": date,
                        "source": f"wiki/{path.relative_to(wiki.dir)}",
                        "snippet": _extract_snippet(content, topic),
                        "type": "wiki_created",
                    })
                if line.startswith("updated:"):
                    date = line.split(":", 1)[1].strip()
                    events.append({
                        "date": date,
                        "source": f"wiki/{path.relative_to(wiki.dir)}",
                        "snippet": _extract_snippet(content, topic),
                        "type": "wiki_updated",
                    })

    # Filter by date range
    if from_date:
        events = [e for e in events if e["date"] >= from_date]
    if to_date:
        events = [e for e in events if e["date"] <= to_date]

    # Sort chronologically and deduplicate
    events.sort(key=lambda e: e["date"])
    seen = set()
    deduped = []
    for e in events:
        key = (e["date"], e["source"])
        if key not in seen:
            seen.add(key)
            deduped.append(e)

    return deduped


def format_timeline(events: list[dict], topic: str) -> str:
    """Format timeline as readable markdown."""
    if not events:
        return f"No timeline data found for '{topic}'."

    lines = [f"# Knowledge Timeline: {topic}\n"]

    current_month = ""
    for e in events:
        month = e["date"][:7]
        if month != current_month:
            current_month = month
            lines.append(f"\n## {month}\n")

        source = e["source"].split("/")[-1] if "/" in e["source"] else e["source"]
        type_icon = "📝" if e.get("type", "").startswith("wiki") else "📥"
        lines.append(f"**{e['date']}** {type_icon} `{source}`")
        if e.get("snippet"):
            lines.append(f"> {e['snippet']}")
        lines.append("")

    lines.append(f"\n---\n{len(events)} events found")
    return "\n".join(lines)


def _extract_date(path_or_name: str, content: str) -> str | None:
    """Try to extract a date from filename or frontmatter."""
    import re

    # From filename: chrome-history-2026-03-20.md, imessage-...-2026-04-03.md
    match = re.search(r"(\d{4}-\d{2}-\d{2})", path_or_name)
    if match:
        return match.group(1)

    # From frontmatter
    for line in content.split("\n")[:15]:
        if line.startswith("date:") or line.startswith("created:") or line.startswith("ingested:"):
            val = line.split(":", 1)[1].strip()
            match = re.search(r"(\d{4}-\d{2}-\d{2})", val)
            if match:
                return match.group(1)

    return None


def _extract_snippet(content: str, topic: str, max_len: int = 150) -> str:
    """Extract the most relevant sentence containing the topic."""
    topic_lower = topic.lower()
    for line in content.split("\n"):
        if topic_lower in line.lower() and len(line.strip()) > 20:
            line = line.strip().lstrip("#- >*")
            return line[:max_len] + ("..." if len(line) > max_len else "")
    return ""
