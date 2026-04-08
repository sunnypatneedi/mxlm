"""Harvest GitHub stars and forks via gh CLI.

Requires: gh CLI installed and authenticated
Output: One entry for stars, one for forks
"""

import json
import subprocess
from datetime import datetime
from pathlib import Path

from .base import write_entry

DESCRIPTION = "GitHub starred repos and forks via gh CLI"


def source_exists() -> bool:
    try:
        subprocess.run(["gh", "auth", "status"], capture_output=True, check=True)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False


def harvest(entries_dir: Path, since: str | None = None, verbose: bool = False) -> list[Path]:
    new_entries = []

    # Stars
    if verbose:
        print("  Fetching starred repos...")
    stars = _gh_paginate("gh api user/starred --paginate")
    if stars:
        new_entries.extend(_write_stars(stars, entries_dir, verbose))

    # Forks (repos you own that are forks)
    if verbose:
        print("  Fetching your forks...")
    repos = _gh_paginate("gh api user/repos --paginate -q '.[] | select(.fork)'")
    if repos:
        new_entries.extend(_write_forks(repos, entries_dir, verbose))

    return new_entries


def _gh_paginate(cmd: str) -> list[dict]:
    """Run a gh API command with pagination and return parsed JSON."""
    try:
        result = subprocess.run(
            cmd.split(), capture_output=True, text=True, timeout=120
        )
        if result.returncode != 0:
            return []
        # gh --paginate concatenates JSON arrays, so we may get multiple arrays
        text = result.stdout.strip()
        if not text:
            return []
        # Handle concatenated arrays: [...][\n][...]
        if text.startswith("["):
            items = []
            for chunk in text.split("\n"):
                chunk = chunk.strip()
                if chunk:
                    try:
                        parsed = json.loads(chunk)
                        if isinstance(parsed, list):
                            items.extend(parsed)
                        else:
                            items.append(parsed)
                    except json.JSONDecodeError:
                        continue
            return items
        return json.loads(text) if text else []
    except (subprocess.TimeoutExpired, FileNotFoundError, json.JSONDecodeError):
        return []


def _write_stars(stars: list[dict], entries_dir: Path, verbose: bool) -> list[Path]:
    """Write starred repos as entries."""
    if not stars:
        return []

    lines = [f"# GitHub Starred Repos ({len(stars)} total)\n"]
    for repo in stars:
        name = repo.get("full_name", repo.get("name", "?"))
        desc = repo.get("description") or "No description"
        lang = repo.get("language") or ""
        star_count = repo.get("stargazers_count", 0)
        url = repo.get("html_url", "")
        topics = repo.get("topics", [])

        lines.append(f"## [{name}]({url})")
        lines.append(f"{desc}")
        parts = []
        if lang:
            parts.append(lang)
        if star_count:
            parts.append(f"{star_count} stars")
        if topics:
            parts.append(", ".join(topics[:5]))
        if parts:
            lines.append(f"*{' | '.join(parts)}*")
        lines.append("")

    frontmatter = {
        "source": "github",
        "ingested": datetime.now().isoformat(),
        "type": "github-stars",
        "count": len(stars),
    }

    result = write_entry(entries_dir, "github-stars.md", "\n".join(lines), frontmatter)
    if verbose:
        print(f"  {len(stars)} starred repos")
    return [result] if result else []


def _write_forks(repos: list[dict], entries_dir: Path, verbose: bool) -> list[Path]:
    """Write forked repos as entries."""
    if not repos:
        return []

    lines = [f"# GitHub Forks ({len(repos)} total)\n"]
    for repo in repos:
        name = repo.get("full_name", repo.get("name", "?"))
        desc = repo.get("description") or "No description"
        url = repo.get("html_url", "")
        parent = repo.get("parent", {}).get("full_name", "")

        lines.append(f"## [{name}]({url})")
        if parent:
            lines.append(f"Fork of: {parent}")
        lines.append(f"{desc}")
        lines.append("")

    frontmatter = {
        "source": "github",
        "ingested": datetime.now().isoformat(),
        "type": "github-forks",
        "count": len(repos),
    }

    result = write_entry(entries_dir, "github-forks.md", "\n".join(lines), frontmatter)
    if verbose:
        print(f"  {len(repos)} forked repos")
    return [result] if result else []
