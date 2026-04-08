"""Question Your Assumptions — daily/weekly adversarial review.

Scans recent entries and wiki changes, runs them against the full wiki,
and surfaces contradictions, outdated assumptions, and knowledge gaps.

Inspired by Allie K. Miller's Claudeopedia "question your assumptions" cron.

Usage:
  mxlm challenge              Run the review (uses LLM)
  mxlm challenge --days 7     Look at last 7 days of changes
  mxlm challenge --dry-run    Show what would be analyzed (no LLM)
"""

import json
from datetime import datetime, timedelta
from pathlib import Path

from .config import Config
from .llm import LLM
from .wiki import Wiki

SYSTEM_PROMPT = """You are a rigorous thinking partner reviewing a personal knowledge wiki.
Your job is to find contradictions, outdated assumptions, stale claims, and gaps.
Be direct. Be specific. Cite the exact wiki articles and entries where you see issues.
Do NOT agree with everything — push back where evidence is weak."""

CHALLENGE_PROMPT = """\
I'm reviewing my personal knowledge wiki for contradictions and outdated assumptions.

## Recent additions/changes (last {days} days)

{recent_content}

## Existing wiki articles

{wiki_content}

---

Analyze the recent additions against the existing wiki. Find:

1. **Contradictions** — Where does new information conflict with what the wiki already says?
2. **Outdated assumptions** — Which existing wiki claims are now stale given new data?
3. **Knowledge gaps** — What important topics are mentioned but have no wiki article?
4. **Evolving thinking** — Where has my perspective shifted? Is the shift conscious or accidental?
5. **Action items** — What specific wiki articles need updating?

For each finding, cite the specific articles and entries.
Be rigorous — don't flag trivial differences. Focus on load-bearing assumptions."""


def get_recent_entries(config: Config, days: int = 7) -> list[dict]:
    """Find entries created or modified in the last N days."""
    cutoff = datetime.now() - timedelta(days=days)
    recent = []

    if not config.entries_dir.exists():
        return recent

    for entry in config.entries_dir.glob("*.md"):
        # Check file modification time
        mtime = datetime.fromtimestamp(entry.stat().st_mtime)
        if mtime >= cutoff:
            content = entry.read_text()
            recent.append({
                "name": entry.name,
                "modified": mtime.isoformat(),
                "content": content[:2000],  # Truncate for context window
            })

    return sorted(recent, key=lambda x: x["modified"], reverse=True)


def get_recent_wiki_changes(config: Config, days: int = 7) -> list[dict]:
    """Find wiki articles modified in the last N days."""
    cutoff = datetime.now() - timedelta(days=days)
    wiki = Wiki(config.wiki_dir)
    recent = []

    for article in wiki.list_articles():
        mtime = datetime.fromtimestamp(article.stat().st_mtime)
        if mtime >= cutoff:
            content = article.read_text()
            rel = str(article.relative_to(wiki.dir))
            recent.append({
                "path": rel,
                "modified": mtime.isoformat(),
                "content": content,
            })

    return recent


def run_challenge(config: Config, days: int = 7, dry_run: bool = False, verbose: bool = False) -> str:
    """Run the "question your assumptions" review."""

    recent_entries = get_recent_entries(config, days)
    recent_wiki = get_recent_wiki_changes(config, days)
    wiki = Wiki(config.wiki_dir)
    all_articles = wiki.read_all_articles()

    if verbose:
        print(f"  Recent entries (last {days} days): {len(recent_entries)}")
        print(f"  Recent wiki changes: {len(recent_wiki)}")
        print(f"  Total wiki articles: {len(all_articles)}")

    if not recent_entries and not recent_wiki:
        return f"No changes in the last {days} days. Nothing to challenge."

    # Build recent content summary
    recent_lines = []
    for e in recent_entries[:20]:
        recent_lines.append(f"### Entry: {e['name']} (modified: {e['modified'][:10]})")
        recent_lines.append(e["content"][:1000])
        recent_lines.append("")
    for w in recent_wiki:
        recent_lines.append(f"### Wiki: {w['path']} (modified: {w['modified'][:10]})")
        recent_lines.append(w["content"][:1000])
        recent_lines.append("")

    recent_content = "\n".join(recent_lines)

    # Build wiki content (use QMD if available, else read all)
    wiki_lines = []
    for path, content in list(all_articles.items())[:20]:
        wiki_lines.append(f"### {path}")
        wiki_lines.append(content[:1500])
        wiki_lines.append("")
    wiki_content = "\n".join(wiki_lines)

    if dry_run:
        return (
            f"Would analyze:\n"
            f"  {len(recent_entries)} recent entries\n"
            f"  {len(recent_wiki)} recent wiki changes\n"
            f"  Against {len(all_articles)} wiki articles\n\n"
            f"Recent entries:\n"
            + "\n".join(f"  - {e['name']}" for e in recent_entries[:10])
        )

    # Call LLM
    llm = LLM(config.base_url, config.model, config.api_key)

    prompt = CHALLENGE_PROMPT.format(
        days=days,
        recent_content=recent_content,
        wiki_content=wiki_content,
    )

    if verbose:
        print("  Analyzing with LLM...")

    report = llm.generate(prompt, system=SYSTEM_PROMPT, max_tokens=4096)

    # Save report
    reports_dir = config.state_dir / "challenge-reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / f"challenge-{datetime.now().strftime('%Y-%m-%d')}.md"
    report_path.write_text(
        f"# Challenge Report — {datetime.now().strftime('%Y-%m-%d')}\n\n"
        f"Period: last {days} days\n"
        f"Entries analyzed: {len(recent_entries)}\n"
        f"Wiki changes: {len(recent_wiki)}\n\n"
        f"---\n\n"
        f"{report}\n"
    )

    if verbose:
        print(f"  Report saved: {report_path}")

    return report
