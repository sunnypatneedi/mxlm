"""Harvest Claude Code session logs from ~/.claude/projects/.

Each session is a .jsonl file where every line is a message (user, assistant, tool use).
This harvester reads them, normalizes them into readable conversation entries, and
saves one markdown entry per session — cross-linked to the project and git branch.

Privacy: All data stays local. ~/.claude/projects/ is your own machine. No upload.

Output: One entry per session per project, named:
  claude-session-<project>-<date>-<session-id>.md
"""

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

CLAUDE_PROJECTS = Path.home() / ".claude" / "projects"

DESCRIPTION = "Claude Code session logs (~/.claude/projects/)"


def source_exists() -> bool:
    return CLAUDE_PROJECTS.exists()


def harvest(
    entries_dir: Path,
    since: str | None = None,
    project_filter: str | None = None,
    verbose: bool = False,
    **kwargs,
) -> list[Path]:
    """Harvest all Claude Code sessions, optionally filtered by date or project."""
    if not CLAUDE_PROJECTS.exists():
        print(f"  No Claude Code sessions found at {CLAUDE_PROJECTS}")
        return []

    since_dt = None
    if since:
        try:
            since_dt = datetime.fromisoformat(since)
        except ValueError:
            print(f"  Invalid date: {since}")

    new_entries: list[Path] = []
    sessions_processed = 0

    # Each subdirectory is a project (e.g., -Users-alice-workspace-my-app)
    for project_dir in sorted(CLAUDE_PROJECTS.iterdir()):
        if not project_dir.is_dir():
            continue

        project_name = _decode_project_name(project_dir.name)

        # Skip worktree subdirectories — they get noisy
        if "--claude-worktrees-" in project_dir.name:
            continue

        if project_filter and project_filter not in project_name:
            continue

        # Each .jsonl file is a session
        for session_file in sorted(project_dir.glob("*.jsonl")):
            session_data = _parse_session(session_file)
            if not session_data or not session_data.get("messages"):
                continue

            start = session_data["start_time"]
            if since_dt and start and start < since_dt:
                continue

            entry_path = _write_session_entry(
                entries_dir, project_name, session_file.stem, session_data
            )
            if entry_path:
                new_entries.append(entry_path)
                sessions_processed += 1

                if verbose and sessions_processed % 10 == 0:
                    print(f"  Processed {sessions_processed} sessions...")

    if verbose:
        print(f"  Harvested {len(new_entries)} new sessions across "
              f"{len(set(e.name.split('-')[2] for e in new_entries if '-' in e.name))} projects")

    return new_entries


def _decode_project_name(encoded: str) -> str:
    """Decode Claude Code's directory-name encoding into a readable project name.

    Claude Code stores sessions under ~/.claude/projects/<encoded>/ where the
    encoded form is the project path with '/' replaced by '-'. For example,
    '/Users/alice/workspace/my-app' becomes '-Users-alice-workspace-my-app'.

    We strip the common '<home>-workspace-' prefix so the project shows up as
    just 'my-app' in the harvested entry. If the user's layout is different,
    we fall back to returning the tail of the encoded string.
    """
    import os

    home = Path.home()
    # Build the "encoded home" prefix the same way Claude Code does.
    home_encoded = "-" + str(home).replace(os.sep, "-").lstrip("-")
    workspace_encoded = home_encoded + "-workspace-"

    if encoded.startswith(workspace_encoded):
        return encoded[len(workspace_encoded):]
    if encoded.startswith(home_encoded + "-"):
        return encoded[len(home_encoded) + 1:]
    return encoded.lstrip("-").replace("-", "/")


def _parse_session(session_file: Path) -> dict | None:
    """Parse a JSONL session file into normalized messages."""
    messages = []
    start_time = None
    end_time = None
    git_branch = None
    cwd = None
    tool_calls = 0
    user_messages = 0
    assistant_messages = 0

    try:
        with open(session_file, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue

                # Skip non-message types
                if obj.get("type") not in ("user", "assistant"):
                    continue
                if obj.get("isMeta"):
                    continue
                if obj.get("isSidechain"):
                    continue

                ts_str = obj.get("timestamp", "")
                try:
                    ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                except (ValueError, AttributeError):
                    ts = None

                if ts:
                    if not start_time or ts < start_time:
                        start_time = ts
                    if not end_time or ts > end_time:
                        end_time = ts

                git_branch = git_branch or obj.get("gitBranch")
                cwd = cwd or obj.get("cwd")

                msg = obj.get("message", {})
                role = msg.get("role", obj.get("type"))
                content = msg.get("content", "")

                # Normalize content (can be string or list of blocks)
                text_parts = []
                if isinstance(content, str):
                    text_parts.append(content)
                elif isinstance(content, list):
                    for block in content:
                        if isinstance(block, dict):
                            block_type = block.get("type", "")
                            if block_type == "text":
                                text_parts.append(block.get("text", ""))
                            elif block_type == "tool_use":
                                tool_calls += 1
                                tool_name = block.get("name", "tool")
                                text_parts.append(f"[tool: {tool_name}]")
                            elif block_type == "tool_result":
                                # Skip tool results in summary — too noisy
                                pass
                            elif block_type == "thinking":
                                # Skip extended thinking blocks — too long
                                pass

                text = "\n".join(text_parts).strip()
                if not text:
                    continue

                # Skip system reminders, command outputs, etc.
                if text.startswith("<system-reminder>") or text.startswith("<local-command"):
                    continue
                if text.startswith("<command-name>"):
                    continue

                if role == "user":
                    user_messages += 1
                else:
                    assistant_messages += 1

                messages.append({
                    "role": role,
                    "text": text,
                    "ts": ts.isoformat() if ts else "",
                })
    except (OSError, UnicodeDecodeError):
        return None

    if not messages:
        return None

    return {
        "messages": messages,
        "start_time": start_time,
        "end_time": end_time,
        "git_branch": git_branch,
        "cwd": cwd,
        "tool_calls": tool_calls,
        "user_messages": user_messages,
        "assistant_messages": assistant_messages,
        "duration_minutes": (
            int((end_time - start_time).total_seconds() / 60)
            if start_time and end_time else 0
        ),
    }


def _write_session_entry(
    entries_dir: Path, project: str, session_id: str, data: dict
) -> Path | None:
    """Write a parsed session as a markdown entry."""
    start = data["start_time"]
    if not start:
        return None

    date_str = start.strftime("%Y-%m-%d")
    time_str = start.strftime("%H:%M")
    short_id = session_id[:8]

    entry_name = f"claude-session-{project}-{date_str}-{short_id}.md"
    entry_path = entries_dir / entry_name

    if entry_path.exists():
        return None  # Already harvested

    # Build the entry content
    lines = [
        f"---",
        f"source: claude-sessions",
        f"type: claude-session",
        f"project: {project}",
        f"session_id: {session_id}",
        f"date: {date_str}",
        f"time: {time_str}",
        f"git_branch: {data.get('git_branch', '')}",
        f"duration_min: {data.get('duration_minutes', 0)}",
        f"messages: {len(data['messages'])}",
        f"tool_calls: {data.get('tool_calls', 0)}",
        f"---",
        f"",
        f"# Claude Code Session — {project} ({date_str} {time_str})",
        f"",
        f"**Branch**: `{data.get('git_branch', 'unknown')}`  ",
        f"**Duration**: {data.get('duration_minutes', 0)} minutes  ",
        f"**Messages**: {data.get('user_messages', 0)} user / {data.get('assistant_messages', 0)} assistant  ",
        f"**Tool calls**: {data.get('tool_calls', 0)}",
        f"",
        f"---",
        f"",
    ]

    # Include first user message (the prompt that started the session)
    first_user = next((m for m in data["messages"] if m["role"] == "user"), None)
    if first_user:
        first_text = first_user["text"][:1500]
        lines.append(f"## Initial Request\n")
        lines.append(f"> {first_text.replace(chr(10), chr(10) + '> ')}\n")
        lines.append("")

    # Include the conversation, truncated per message
    lines.append(f"## Conversation\n")
    for msg in data["messages"][:50]:  # Cap at 50 messages
        role_label = "**Me**" if msg["role"] == "user" else "**Claude**"
        text = msg["text"]
        if len(text) > 800:
            text = text[:800] + "\n\n*[... truncated]*"
        lines.append(f"{role_label}: {text}")
        lines.append("")

    if len(data["messages"]) > 50:
        lines.append(f"*[... and {len(data['messages']) - 50} more messages]*")

    entries_dir.mkdir(parents=True, exist_ok=True)
    entry_path.write_text("\n".join(lines))
    return entry_path
