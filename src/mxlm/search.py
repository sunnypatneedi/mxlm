"""QMD-powered search for mxlm. Replaces naive read-all-files approach.

Falls back to reading all files if QMD isn't set up.
"""

import json
import subprocess
from pathlib import Path


def qmd_available() -> bool:
    """Check if QMD is installed and has collections."""
    try:
        result = subprocess.run(
            ["qmd", "status"],
            capture_output=True, text=True, timeout=10,
        )
        return result.returncode == 0 and "indexed" in result.stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def search(query: str, collection: str | None = None, limit: int = 5) -> list[dict]:
    """Search using QMD hybrid search. Returns list of {path, content, score}."""
    cmd = ["qmd", "vsearch", query, "--json", "--limit", str(limit)]
    if collection:
        cmd.extend(["--collection", collection])

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if result.returncode != 0:
            return []

        data = json.loads(result.stdout)
        results = []
        for item in data.get("results", data) if isinstance(data, dict) else data:
            results.append({
                "path": item.get("file", item.get("path", "")),
                "content": item.get("text", item.get("content", "")),
                "score": item.get("score", 0),
            })
        return results

    except (FileNotFoundError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return []


def search_wiki(query: str, limit: int = 5) -> list[dict]:
    """Search wiki articles."""
    return search(query, collection="wiki", limit=limit)


def search_entries(query: str, limit: int = 5) -> list[dict]:
    """Search raw entries."""
    return search(query, collection="entries", limit=limit)


def search_all(query: str, limit: int = 8) -> list[dict]:
    """Search across wiki and entries."""
    return search(query, limit=limit)


def update_index():
    """Re-index collections and update embeddings."""
    try:
        subprocess.run(["qmd", "update"], capture_output=True, timeout=30)
        subprocess.run(["qmd", "embed"], capture_output=True, timeout=120)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
