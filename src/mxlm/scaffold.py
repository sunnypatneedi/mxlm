"""Scaffold the 4N1D roadmap framework into any project.

Creates docs/roadmap/ with NOW.md, NEXT.md, NOT-YET.md, NEVER.md, DONE.md, README.md.
Pre-populates based on git activity and project metadata.
"""

import subprocess
from datetime import datetime
from pathlib import Path

TODAY = datetime.now().strftime("%Y-%m-%d")
WEEK = datetime.now().strftime("%Y-W%V")

README_TEMPLATE = """# The 4N1D Roadmap Framework

Five markdown files govern all prioritization:

| File | Purpose | Max items | Review cadence |
|------|---------|-----------|----------------|
| `NOW.md` | Shipping this week. Max 3-4 items. | 3-4 | Every session |
| `NEXT.md` | Within 30 days. Every item has a typed trigger. | 5-8 | Weekly |
| `NOT-YET.md` | Validated ideas, no trigger yet. Has kill conditions. | Unlimited | Monthly |
| `NEVER.md` | Structurally killed (legal/philosophical/architectural). | <10 | Quarterly |
| `DONE.md` | Shipped archive. One-line entries with dates. | Append-only | — |

Work-type tags: `[build]`, `[learn]`, `[maintain]`, `[decide]`, `[hotfix]`

Promotion: NOT-YET → NEXT (when trigger can be written) → NOW (when trigger fires) → DONE (when shipped)
"""


def scaffold_4n1d(project_path: Path, description: str = "", verbose: bool = False) -> bool:
    """Create docs/roadmap/ with all 4N1D files if they don't exist."""
    roadmap_dir = project_path / "docs" / "roadmap"
    roadmap_dir.mkdir(parents=True, exist_ok=True)

    name = project_path.name
    recent = _get_recent_activity(project_path)

    created = []

    # README
    if not (roadmap_dir / "README.md").exists():
        (roadmap_dir / "README.md").write_text(README_TEMPLATE)
        created.append("README.md")

    # NOW.md
    if not (roadmap_dir / "NOW.md").exists():
        now_items = _generate_now_items(recent, description)
        (roadmap_dir / "NOW.md").write_text(
            f"# NOW — Shipping This Week\n\n"
            f"<!-- reviewed: {TODAY} -->\n\n"
            f"Project: {description or name}\n\n"
            f"---\n\n"
            f"{now_items}"
        )
        created.append("NOW.md")

    # NEXT.md
    if not (roadmap_dir / "NEXT.md").exists():
        (roadmap_dir / "NEXT.md").write_text(
            f"# NEXT — Within 30 Days, Has a Typed Trigger\n\n"
            f"<!-- reviewed: {TODAY} -->\n\n"
            f"---\n\n"
            f"(No items yet — promote from NOT-YET when a trigger can be written)\n"
        )
        created.append("NEXT.md")

    # NOT-YET.md
    if not (roadmap_dir / "NOT-YET.md").exists():
        (roadmap_dir / "NOT-YET.md").write_text(
            f"# NOT YET — Validated Ideas, No Trigger Yet\n\n"
            f"<!-- reviewed: {TODAY} -->\n\n"
            f"---\n\n"
            f"(No items yet — add ideas with thesis + kill condition)\n"
        )
        created.append("NOT-YET.md")

    # NEVER.md
    if not (roadmap_dir / "NEVER.md").exists():
        (roadmap_dir / "NEVER.md").write_text(
            f"# NEVER — Structurally Killed\n\n"
            f"<!-- reviewed: {TODAY} -->\n\n"
            f"---\n\n"
            f"(No structural kills yet — add legal, philosophical, "
            f"or architectural constraints)\n"
        )
        created.append("NEVER.md")

    # DONE.md
    if not (roadmap_dir / "DONE.md").exists():
        done_items = _generate_done_items(recent)
        (roadmap_dir / "DONE.md").write_text(
            f"# DONE — Shipped Archive\n\n"
            f"---\n\n"
            f"## {WEEK}\n\n"
            f"{done_items}"
        )
        created.append("DONE.md")

    if verbose and created:
        print(f"  Created: {', '.join(created)}")

    return len(created) > 0


def ensure_git(project_path: Path, verbose: bool = False) -> bool:
    """Ensure a project has git initialized."""
    if (project_path / ".git").exists():
        return True

    result = subprocess.run(
        ["git", "init"], cwd=project_path,
        capture_output=True, text=True,
    )
    if result.returncode == 0:
        if verbose:
            print(f"  Git initialized")
        return True
    return False


def _get_recent_activity(path: Path) -> list[dict]:
    """Get recent git commits for context."""
    try:
        result = subprocess.run(
            ["git", "log", "--oneline", "-10", "--format=%s"],
            cwd=path, capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0:
            return [{"msg": line.strip()} for line in result.stdout.strip().split("\n") if line.strip()]
    except (subprocess.TimeoutExpired, OSError):
        pass
    return []


def _generate_now_items(recent: list[dict], description: str) -> str:
    """Generate NOW.md items from recent activity."""
    if not recent:
        return (
            f"## [maintain] Initial 4N1D setup\n\n"
            f"**Added:** {TODAY}\n"
            f"**Metric:** Roadmap framework operational\n"
            f"**Problem:** No structured prioritization\n"
            f"**Solution:** 4N1D framework scaffolded, review and populate\n"
        )

    # Infer current work from recent commits
    latest = recent[0]["msg"]
    tag = "[build]"
    if any(w in latest.lower() for w in ("fix", "hotfix", "bug")):
        tag = "[maintain]"
    elif any(w in latest.lower() for w in ("feat", "add", "implement")):
        tag = "[build]"
    elif any(w in latest.lower() for w in ("doc", "readme", "research")):
        tag = "[learn]"

    return (
        f"## {tag} {latest[:60]}\n\n"
        f"**Added:** {TODAY}\n"
        f"**Metric:** (set the metric this moves)\n"
        f"**Problem:** (what's broken or missing)\n"
        f"**Solution:** (how you'll fix it)\n"
    )


def _generate_done_items(recent: list[dict]) -> str:
    """Generate DONE.md items from recent commits."""
    if not recent:
        return f"- [maintain] 4N1D framework initialized\n"

    lines = []
    for commit in recent[:5]:
        msg = commit["msg"]
        tag = "[build]"
        if any(w in msg.lower() for w in ("fix", "hotfix", "bug")):
            tag = "[hotfix]" if "hotfix" in msg.lower() else "[maintain]"
        elif any(w in msg.lower() for w in ("feat", "add", "implement")):
            tag = "[build]"
        elif any(w in msg.lower() for w in ("doc", "readme")):
            tag = "[learn]"
        lines.append(f"- {tag} {msg[:80]}")

    return "\n".join(lines) + "\n"


def scaffold_all(config, verbose: bool = False) -> dict:
    """Scaffold 4N1D into all maintained and active apps."""
    from .appstore import load_registry

    registry = load_registry(config)
    results = {"scaffolded": [], "skipped": [], "git_init": [], "errors": []}

    for name, data in registry.get("apps", {}).items():
        status = data.get("status", "")
        if status in ("frozen", "dormant", "proposed"):
            results["skipped"].append(name)
            continue

        path = Path(data.get("path", "")).expanduser()
        if not path.exists():
            results["errors"].append(f"{name}: path not found")
            continue

        desc = data.get("description", "")

        # Ensure git
        if not (path / ".git").exists():
            if ensure_git(path, verbose):
                results["git_init"].append(name)

        # Scaffold 4N1D
        if verbose:
            print(f"  {name}...")
        if scaffold_4n1d(path, description=desc, verbose=verbose):
            results["scaffolded"].append(name)
        else:
            if verbose:
                print(f"    Already has docs/roadmap/")

    return results
