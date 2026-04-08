"""Harvest AI platform memories — what ChatGPT, Gemini, and others know about you.

Uses AppleScript to extract memories from your real Chrome browser.
Tracks changes over time so you can see what AIs are learning about you.

Supported:
  - ChatGPT Hummingbird (chatgpt.com/settings → Memory)
  - Gemini (future)
  - Grok (future)

Usage:
  mxlm harvest memories              Capture all AI memories
  mxlm harvest memories --diff       Show what changed since last capture
"""

import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

DESCRIPTION = "AI platform memories (ChatGPT Hummingbird, Gemini, Grok)"


def source_exists() -> bool:
    return True


def harvest(
    entries_dir: Path,
    diff: bool = False,
    verbose: bool = False,
    **kwargs,
) -> list[Path]:
    if not _chrome_running():
        print("  Chrome is not running. Open Chrome and log in to chatgpt.com first.")
        return []

    if not _test_applescript_js():
        print("  Enable: Chrome → View → Developer → Allow JavaScript from Apple Events")
        return []

    all_entries = []

    # ChatGPT memories
    print("  Capturing ChatGPT memories...")
    memories = _capture_chatgpt_memories(verbose)
    if memories:
        entries = _save_memories(memories, "chatgpt", entries_dir, verbose)
        all_entries.extend(entries)
        print(f"  {len(memories)} ChatGPT memories captured")

        # Track diffs
        _track_diff(memories, "chatgpt", entries_dir.parent / ".mxlm", verbose)
    else:
        print("  No ChatGPT memories found (make sure you're logged in)")

    return all_entries


def _capture_chatgpt_memories(verbose: bool) -> list[dict]:
    """Navigate to ChatGPT memory settings and extract all memories."""

    # Open memory settings page
    _applescript('''tell application "Google Chrome"
        activate
        tell front window
            make new tab with properties {URL:"https://chatgpt.com/settings/Hummingbird"}
        end tell
    end tell''')

    if verbose:
        print("    Opened ChatGPT memory settings")

    time.sleep(5)

    # Extract memories from the page DOM
    # ChatGPT renders memories as a list of items with text content
    extract_js = r"""
    (function() {
        var memories = [];
        // Try multiple selectors — ChatGPT's DOM changes frequently
        var items = document.querySelectorAll('[data-testid="memory-item"]');
        if (items.length === 0) {
            // Fallback: look for memory list items by structure
            items = document.querySelectorAll('[class*="memory"] [class*="item"]');
        }
        if (items.length === 0) {
            // Broader fallback: find all list items in the main content area
            var main = document.querySelector('main') || document.querySelector('[role="main"]') || document.body;
            items = main.querySelectorAll('li, [role="listitem"]');
        }
        if (items.length === 0) {
            // Last resort: grab all text blocks that look like memories
            var allDivs = document.querySelectorAll('div');
            for (var i = 0; i < allDivs.length; i++) {
                var d = allDivs[i];
                var text = d.innerText.trim();
                // Memories are typically 1-3 sentences, 20-300 chars
                if (text.length > 20 && text.length < 500 && d.children.length <= 2) {
                    var parent = d.parentElement;
                    if (parent && parent.children.length > 3) {
                        memories.push({text: text, index: memories.length});
                    }
                }
            }
            return JSON.stringify(memories.slice(0, 200));
        }
        items.forEach(function(item, i) {
            var text = item.innerText.trim();
            if (text && text.length > 5) {
                memories.push({text: text, index: i});
            }
        });
        return JSON.stringify(memories);
    })()
    """

    memories = []
    try:
        result = _chrome_js(extract_js, timeout=15)
        if result and result != "missing value":
            memories = json.loads(result)
    except (json.JSONDecodeError, RuntimeError) as e:
        if verbose:
            print(f"    Extraction error: {e}")

    # If structured extraction failed, try getting all visible text
    if not memories:
        if verbose:
            print("    Structured extraction failed, trying text scan...")
        memories = _extract_memories_by_text(verbose)

    # Close the tab
    _close_tab()
    return memories


def _extract_memories_by_text(verbose: bool) -> list[dict]:
    """Fallback: scan page text for memory-like content."""
    try:
        # Get the full page text and split into potential memory items
        page_text = _chrome_js(
            "document.querySelector('main')?.innerText || document.body.innerText"
        , timeout=10)

        if not page_text or page_text == "missing value":
            return []

        # Split by newlines and filter for memory-like lines
        memories = []
        for line in page_text.split("\n"):
            line = line.strip()
            # Memories are typically statements about the user, 20-300 chars
            if (len(line) > 20 and len(line) < 500
                and not line.startswith(("Settings", "General", "System", "Memory",
                                        "Manage", "Clear", "Delete", "http"))):
                memories.append({"text": line, "index": len(memories)})

        return memories[:200]

    except Exception as e:
        if verbose:
            print(f"    Text scan error: {e}")
        return []


def _save_memories(
    memories: list[dict], platform: str, entries_dir: Path, verbose: bool
) -> list[Path]:
    """Save captured memories as a single entry."""
    from .base import write_entry

    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    entry_name = f"ai-memories-{platform}-{date_str}.md"

    lines = [
        f"# {platform.title()} Memories About Me — {date_str}\n",
        f"Captured {len(memories)} memories from {platform.title()}'s Hummingbird.\n",
        "These are things the AI has learned and remembers about me:\n",
    ]

    for m in memories:
        text = m.get("text", "")
        lines.append(f"- {text}")

    lines.append("")

    frontmatter = {
        "source": f"ai-memories-{platform}",
        "ingested": now.isoformat(),
        "type": "ai-memories",
        "platform": platform,
        "date": date_str,
        "memory_count": len(memories),
    }

    result = write_entry(entries_dir, entry_name, "\n".join(lines), frontmatter)
    return [result] if result else []


def _track_diff(memories: list[dict], platform: str, state_dir: Path, verbose: bool):
    """Track what changed since last capture."""
    diff_file = state_dir / f"ai-memories-{platform}-last.json"
    state_dir.mkdir(parents=True, exist_ok=True)

    current_texts = {m["text"] for m in memories}

    if diff_file.exists():
        prev = json.loads(diff_file.read_text())
        prev_texts = set(prev.get("memories", []))

        added = current_texts - prev_texts
        removed = prev_texts - current_texts

        if added or removed:
            print(f"  Changes since last capture:")
            for t in added:
                print(f"    + {t[:80]}")
            for t in removed:
                print(f"    - {t[:80]}")
        elif verbose:
            print(f"  No changes since last capture")

    # Save current state
    diff_file.write_text(json.dumps({
        "memories": list(current_texts),
        "captured": datetime.now().isoformat(),
        "count": len(memories),
    }, indent=2))


# --- AppleScript helpers (shared pattern) ---


def _applescript(script: str) -> str:
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True, text=True, timeout=15,
    )
    return result.stdout.strip()


def _chrome_js(js: str, timeout: int = 15) -> str:
    escaped = js.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    script = f'tell application "Google Chrome" to execute front window\'s active tab javascript "{escaped}"'
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True, text=True, timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    return result.stdout.strip()


def _chrome_running() -> bool:
    result = subprocess.run(["pgrep", "-x", "Google Chrome"], capture_output=True)
    return result.returncode == 0


def _test_applescript_js() -> bool:
    try:
        return "mxlm_ok" in _chrome_js("'mxlm_ok'")
    except Exception:
        return False


def _close_tab():
    try:
        subprocess.run(["osascript", "-e",
            'tell application "Google Chrome" to tell front window to close active tab'],
            capture_output=True, timeout=5)
    except Exception:
        pass
