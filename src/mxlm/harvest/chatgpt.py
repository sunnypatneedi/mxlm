"""Harvest ChatGPT, Gemini, and Grok conversation exports.

ChatGPT: Settings → Data Controls → Export → JSON
Gemini:  Google Takeout → Gemini Apps → JSON
Grok:    X Settings → Download data → conversations

Output: One entry per conversation
"""

import json
from datetime import datetime
from pathlib import Path

from .base import write_entry, sanitize_filename

DESCRIPTION = "AI conversation exports (ChatGPT, Gemini, Grok)"


def source_exists() -> bool:
    return True  # Needs user to provide export file


def harvest(entries_dir: Path, path: str | None = None, verbose: bool = False) -> list[Path]:
    if not path:
        print("  Provide the path to your export file:")
        print("  ChatGPT:  mxlm harvest chatgpt --path conversations.json")
        print("            (Settings → Data Controls → Export Data)")
        print("  Gemini:   mxlm harvest chatgpt --path Takeout/Gemini/conversations.json")
        print("            (Google Takeout → Gemini Apps)")
        print("  Grok:     mxlm harvest chatgpt --path grok-conversations.json")
        return []

    export_path = Path(path)
    if not export_path.exists():
        print(f"  File not found: {export_path}")
        return []

    data = json.loads(export_path.read_text(errors="replace"))

    # Detect format
    if isinstance(data, list) and data and "mapping" in data[0]:
        return _parse_chatgpt(data, entries_dir, verbose)
    elif isinstance(data, list) and data and "messages" in data[0]:
        return _parse_generic_conversations(data, entries_dir, "chatgpt", verbose)
    elif isinstance(data, dict) and "conversations" in data:
        return _parse_generic_conversations(data["conversations"], entries_dir, "gemini", verbose)
    else:
        # Try as array of conversations with messages
        if isinstance(data, list):
            return _parse_generic_conversations(data, entries_dir, "ai-chat", verbose)
        print(f"  Unrecognized export format. Supported: ChatGPT, Gemini, Grok")
        return []


def _parse_chatgpt(conversations: list[dict], entries_dir: Path, verbose: bool) -> list[Path]:
    """Parse ChatGPT's conversations.json format."""
    new_entries = []

    for conv in conversations:
        title = conv.get("title", "Untitled")
        created = conv.get("create_time", 0)
        mapping = conv.get("mapping", {})

        if not mapping:
            continue

        dt = datetime.fromtimestamp(created) if created else datetime(2024, 1, 1)
        date_str = dt.strftime("%Y-%m-%d")

        # Extract messages in order
        messages = []
        for node in mapping.values():
            msg = node.get("message")
            if not msg or not msg.get("content"):
                continue
            role = msg.get("author", {}).get("role", "unknown")
            parts = msg["content"].get("parts", [])
            text = ""
            for part in parts:
                if isinstance(part, str):
                    text += part
                elif isinstance(part, dict) and "text" in part:
                    text += part["text"]
            if text.strip():
                messages.append({"role": role, "text": text.strip()})

        if not messages:
            continue

        # Build entry
        lines = [f"# ChatGPT: {title}\n"]
        for msg in messages:
            role_label = "**Me**" if msg["role"] == "user" else "**ChatGPT**"
            # Truncate very long responses for entry (wiki absorb will synthesize)
            text = msg["text"]
            if len(text) > 2000:
                text = text[:2000] + "\n\n[... truncated ...]"
            lines.append(f"{role_label}: {text}\n")

        safe_title = sanitize_filename(title)
        entry_name = f"chatgpt-{date_str}-{safe_title}.md"

        frontmatter = {
            "source": "chatgpt-export",
            "ingested": datetime.now().isoformat(),
            "type": "ai-conversation",
            "platform": "chatgpt",
            "title": title,
            "date": date_str,
            "message_count": len(messages),
        }

        result = write_entry(entries_dir, entry_name, "\n".join(lines), frontmatter)
        if result:
            new_entries.append(result)

    if verbose:
        print(f"  Harvested {len(new_entries)} ChatGPT conversations")

    return new_entries


def _parse_generic_conversations(
    conversations: list[dict], entries_dir: Path, platform: str, verbose: bool
) -> list[Path]:
    """Parse generic conversation format (Gemini, Grok, etc.)."""
    new_entries = []

    for conv in conversations:
        title = conv.get("title", conv.get("name", "Untitled"))
        messages = conv.get("messages", conv.get("turns", []))
        created = conv.get("create_time", conv.get("created_at", ""))

        if not messages:
            continue

        if isinstance(created, (int, float)):
            dt = datetime.fromtimestamp(created)
        elif isinstance(created, str) and created:
            try:
                dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
            except ValueError:
                dt = datetime.now()
        else:
            dt = datetime.now()

        date_str = dt.strftime("%Y-%m-%d")

        lines = [f"# {platform.title()}: {title}\n"]
        for msg in messages:
            role = msg.get("role", msg.get("author", "unknown"))
            content = msg.get("content", msg.get("text", ""))
            if isinstance(content, list):
                content = " ".join(str(c) for c in content)
            if not content:
                continue
            label = "**Me**" if role in ("user", "human") else f"**{platform.title()}**"
            if len(content) > 2000:
                content = content[:2000] + "\n\n[... truncated ...]"
            lines.append(f"{label}: {content}\n")

        safe_title = sanitize_filename(title)
        entry_name = f"{platform}-{date_str}-{safe_title}.md"

        frontmatter = {
            "source": f"{platform}-export",
            "ingested": datetime.now().isoformat(),
            "type": "ai-conversation",
            "platform": platform,
            "title": title,
            "date": date_str,
        }

        result = write_entry(entries_dir, entry_name, "\n".join(lines), frontmatter)
        if result:
            new_entries.append(result)

    if verbose:
        print(f"  Harvested {len(new_entries)} {platform} conversations")

    return new_entries
