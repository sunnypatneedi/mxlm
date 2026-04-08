"""Harvest Facebook and Instagram data from Meta data download.

Export: Facebook → Settings → Your Information → Download Your Information → JSON
        Instagram → Settings → Your Activity → Download Your Information → JSON
Output: Posts, messages, comments as entries
"""

import json
from datetime import datetime
from pathlib import Path

from .base import write_entry, sanitize_filename

DESCRIPTION = "Facebook + Instagram via Meta data download (JSON)"


def source_exists() -> bool:
    return True


def harvest(entries_dir: Path, path: str | None = None, verbose: bool = False) -> list[Path]:
    if not path:
        print("  Provide the path to your Meta data download folder:")
        print("  mxlm harvest meta --path ~/Downloads/facebook-export/")
        print("")
        print("  How to export:")
        print("  Facebook:")
        print("    Settings → Accounts Center → Your Information → Download Your Information")
        print("    Select: Posts, Messages, Comments, Likes → Format: JSON")
        print("  Instagram:")
        print("    Settings → Your Activity → Download Your Information")
        print("    Format: JSON")
        return []

    export_dir = Path(path).expanduser()
    if not export_dir.exists():
        print(f"  Directory not found: {export_dir}")
        return []

    new_entries = []

    # Facebook posts
    for posts_file in export_dir.rglob("**/your_posts*.json"):
        new_entries.extend(_parse_fb_posts(posts_file, entries_dir, verbose))

    # Facebook messages
    for msg_file in export_dir.rglob("**/message_*.json"):
        new_entries.extend(_parse_fb_messages(msg_file, entries_dir, verbose))

    # Instagram posts
    for posts_file in export_dir.rglob("**/posts_*.json"):
        new_entries.extend(_parse_ig_posts(posts_file, entries_dir, verbose))

    # Instagram messages
    for msg_file in export_dir.rglob("**/inbox/**/message_*.json"):
        new_entries.extend(_parse_fb_messages(msg_file, entries_dir, verbose))

    # Likes / reactions
    for likes_file in export_dir.rglob("**/liked_posts*.json"):
        new_entries.extend(_parse_likes(likes_file, entries_dir, "facebook", verbose))

    for likes_file in export_dir.rglob("**/liked_media*.json"):
        new_entries.extend(_parse_likes(likes_file, entries_dir, "instagram", verbose))

    if verbose:
        print(f"  Harvested {len(new_entries)} Meta entries total")

    return new_entries


def _decode_meta_text(s: str | None) -> str:
    """Meta exports encode text as latin-1 escaped UTF-8."""
    if not s:
        return ""
    try:
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeDecodeError, UnicodeEncodeError):
        return s


def _parse_fb_posts(path: Path, entries_dir: Path, verbose: bool) -> list[Path]:
    data = json.loads(path.read_text(errors="replace"))
    entries = []

    items = data if isinstance(data, list) else data.get("posts", data.get("data", []))
    for post in items:
        ts = post.get("timestamp", 0)
        dt = datetime.fromtimestamp(ts) if ts else datetime.now()
        day = dt.strftime("%Y-%m-%d")

        # Extract text from data array
        text = ""
        for d in post.get("data", []):
            if "post" in d:
                text = _decode_meta_text(d["post"])
                break

        if not text:
            text = _decode_meta_text(post.get("text", post.get("content", "")))

        if not text or len(text) < 10:
            continue

        safe = sanitize_filename(text[:50])
        entry_name = f"fb-post-{day}-{safe}.md"

        lines = [f"# Facebook Post — {day}\n", text]
        fm = {
            "source": "facebook",
            "ingested": datetime.now().isoformat(),
            "type": "facebook-post",
            "date": day,
        }

        result = write_entry(entries_dir, entry_name, "\n".join(lines), fm)
        if result:
            entries.append(result)

    return entries


def _parse_fb_messages(path: Path, entries_dir: Path, verbose: bool) -> list[Path]:
    data = json.loads(path.read_text(errors="replace"))
    participants = [_decode_meta_text(p.get("name", "?")) for p in data.get("participants", [])]
    chat_name = ", ".join(participants[:3])
    messages = data.get("messages", [])

    if not messages:
        return []

    # Group by day
    from collections import defaultdict
    by_day: dict[str, list] = defaultdict(list)
    for msg in messages:
        ts = msg.get("timestamp_ms", 0) / 1000
        dt = datetime.fromtimestamp(ts) if ts else datetime.now()
        day = dt.strftime("%Y-%m-%d")
        content = _decode_meta_text(msg.get("content", ""))
        sender = _decode_meta_text(msg.get("sender_name", "?"))
        if content:
            by_day[day].append({"sender": sender, "text": content, "time": dt.strftime("%H:%M")})

    entries = []
    safe_chat = sanitize_filename(chat_name)[:40]
    platform = "instagram" if "inbox" in str(path) else "facebook"

    for day, msgs in sorted(by_day.items()):
        entry_name = f"{platform}-msg-{safe_chat}-{day}.md"
        lines = [f"# {platform.title()} Chat with {chat_name} — {day}\n"]
        for m in reversed(msgs):  # Meta exports are reverse chronological
            lines.append(f"**{m['time']} {m['sender']}**: {m['text']}")
        lines.append("")

        fm = {
            "source": platform,
            "ingested": datetime.now().isoformat(),
            "type": f"{platform}-message",
            "chat": chat_name,
            "date": day,
            "message_count": len(msgs),
        }

        result = write_entry(entries_dir, entry_name, "\n".join(lines), fm)
        if result:
            entries.append(result)

    return entries


def _parse_ig_posts(path: Path, entries_dir: Path, verbose: bool) -> list[Path]:
    data = json.loads(path.read_text(errors="replace"))
    entries = []

    items = data if isinstance(data, list) else data.get("posts", [])
    for post in items:
        ts = post.get("creation_timestamp", post.get("timestamp", 0))
        dt = datetime.fromtimestamp(ts) if ts else datetime.now()
        day = dt.strftime("%Y-%m-%d")

        caption = ""
        for media in post.get("media", []):
            caption = _decode_meta_text(media.get("title", ""))
            if caption:
                break

        if not caption:
            continue

        safe = sanitize_filename(caption[:50])
        entry_name = f"ig-post-{day}-{safe}.md"

        lines = [f"# Instagram Post — {day}\n", caption]
        fm = {
            "source": "instagram",
            "ingested": datetime.now().isoformat(),
            "type": "instagram-post",
            "date": day,
        }

        result = write_entry(entries_dir, entry_name, "\n".join(lines), fm)
        if result:
            entries.append(result)

    return entries


def _parse_likes(path: Path, entries_dir: Path, platform: str, verbose: bool) -> list[Path]:
    data = json.loads(path.read_text(errors="replace"))
    items = data if isinstance(data, list) else data.get("likes", data.get("data", []))

    if not items:
        return []

    lines = [f"# {platform.title()} Likes ({len(items)} total)\n"]
    for item in items[:500]:  # Cap at 500
        title = _decode_meta_text(item.get("title", ""))
        ts = item.get("timestamp", 0)
        dt = datetime.fromtimestamp(ts) if ts else None
        date = dt.strftime("%Y-%m-%d") if dt else ""
        if title:
            lines.append(f"- {title}" + (f" ({date})" if date else ""))

    lines.append("")

    fm = {
        "source": platform,
        "ingested": datetime.now().isoformat(),
        "type": f"{platform}-likes",
        "count": len(items),
    }

    result = write_entry(entries_dir, f"{platform}-likes.md", "\n".join(lines), fm)
    return [result] if result else []
