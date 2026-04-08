"""Last-30-days research — pure-Python version of /last30days skill.

Searches DuckDuckGo (no API key) for recent discussions on a topic, fetches
the top results, extracts content, and saves a synthesized briefing as an
mxlm entry. The briefing is then absorbed into the wiki on the next absorb run.

No external dependencies on Claude Code or any cloud LLM API.
The synthesis uses your local LLM via the standard mxlm config.
"""

import re
import urllib.request
from datetime import datetime
from pathlib import Path

from .config import Config


def search_recent(topic: str, max_results: int = 10, timelimit: str = "m") -> list[dict]:
    """Search DuckDuckGo for recent results on a topic.

    timelimit options: 'd' (day), 'w' (week), 'm' (month), 'y' (year)
    """
    try:
        from ddgs import DDGS
    except ImportError:
        return []

    try:
        results = list(DDGS().text(topic, max_results=max_results, timelimit=timelimit))
        return [
            {
                "title": r.get("title", "").strip(),
                "url": r.get("href", "").strip(),
                "snippet": r.get("body", "").strip(),
            }
            for r in results
            if r.get("href")
        ]
    except Exception as e:
        return [{"error": str(e)}]


def fetch_content(url: str, max_chars: int = 4000) -> str:
    """Fetch and clean a URL's text content. Defensive — strips HTML, caps size."""
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0 mxlm-research/1.0"}
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            content_type = resp.headers.get("Content-Type", "")
            if "html" not in content_type and "text" not in content_type:
                return ""
            raw = resp.read(1_048_576).decode("utf-8", errors="replace")  # Cap at 1MB

        # Strip HTML
        raw = re.sub(r"<script[^>]*>.*?</script>", "", raw, flags=re.DOTALL | re.IGNORECASE)
        raw = re.sub(r"<style[^>]*>.*?</style>", "", raw, flags=re.DOTALL | re.IGNORECASE)
        raw = re.sub(r"<[^>]+>", " ", raw)
        # Decode entities
        raw = raw.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
        raw = raw.replace("&nbsp;", " ").replace("&quot;", '"').replace("&#39;", "'")
        # Collapse whitespace
        raw = re.sub(r"\s+", " ", raw).strip()
        return raw[:max_chars]
    except Exception:
        return ""


def research_topic(
    topic: str,
    config: Config,
    max_results: int = 8,
    timelimit: str = "m",
    fetch_full: bool = True,
    synthesize: bool = True,
    verbose: bool = False,
) -> Path | None:
    """Research a topic and save the briefing as an mxlm entry."""
    if verbose:
        print(f"  Searching for '{topic}' (timelimit={timelimit})...")

    results = search_recent(topic, max_results=max_results, timelimit=timelimit)
    if not results or (results and "error" in results[0]):
        err = results[0].get("error", "no results") if results else "no results"
        print(f"  Search failed: {err}")
        return None

    if verbose:
        print(f"  Found {len(results)} results, fetching content...")

    # Fetch each result's content
    enriched = []
    for i, r in enumerate(results):
        if verbose:
            print(f"    [{i+1}/{len(results)}] {r['title'][:60]}")
        full = fetch_content(r["url"]) if fetch_full else ""
        enriched.append({**r, "content": full})

    # Build the raw briefing
    today = datetime.now().strftime("%Y-%m-%d")
    safe_topic = re.sub(r"[^a-zA-Z0-9\s-]", "", topic).replace(" ", "-")[:60].lower()

    raw_lines = [
        f"# Research: {topic}",
        f"",
        f"**Date**: {today}",
        f"**Timeframe**: last {timelimit}",
        f"**Results**: {len(enriched)}",
        f"",
        f"---",
        f"",
    ]
    for r in enriched:
        raw_lines.append(f"## [{r['title']}]({r['url']})")
        raw_lines.append("")
        if r.get("snippet"):
            raw_lines.append(f"> {r['snippet']}")
            raw_lines.append("")
        if r.get("content"):
            raw_lines.append(r["content"])
            raw_lines.append("")
        raw_lines.append("---")
        raw_lines.append("")

    raw_briefing = "\n".join(raw_lines)

    # Optionally synthesize via local LLM
    if synthesize:
        synthesized = _synthesize(raw_briefing, topic, config, verbose)
        if synthesized:
            raw_briefing = synthesized + "\n\n## Sources\n\n" + "\n".join(
                f"- [{r['title']}]({r['url']})" for r in enriched
            )

    # Write as entry
    config.entries_dir.mkdir(parents=True, exist_ok=True)
    entry_name = f"research-{today}-{safe_topic}.md"
    entry_path = config.entries_dir / entry_name

    frontmatter = (
        f"---\n"
        f"source: research\n"
        f"type: web-research\n"
        f"topic: {topic}\n"
        f"date: {today}\n"
        f"timeframe: {timelimit}\n"
        f"results: {len(enriched)}\n"
        f"---\n\n"
    )

    entry_path.write_text(frontmatter + raw_briefing)

    if verbose:
        print(f"  Saved: {entry_path}")

    return entry_path


def _synthesize(raw_briefing: str, topic: str, config: Config, verbose: bool) -> str | None:
    """Use local LLM to synthesize the raw search results into a briefing."""
    try:
        from .llm import LLM
        llm = LLM(config.base_url, config.model, config.api_key)
    except Exception:
        return None

    prompt = f"""You are summarizing recent web discussion on a specific topic.

Topic: {topic}

Below are search results from the last month with article excerpts. Synthesize them into a structured briefing.

Source material:
{raw_briefing[:8000]}

Write a briefing with:
1. **Key takeaways** — 3-5 bullet points of what's actually new or notable
2. **Trends** — what direction is the conversation moving?
3. **Disagreements** — where do sources contradict each other?
4. **Action items** — what should someone tracking this topic do next?

Be specific. Cite sources by title. Skip filler. No "in conclusion" or "it's worth noting" phrases."""

    try:
        if verbose:
            print("  Synthesizing with local LLM...")
        return llm.generate(prompt, max_tokens=2048)
    except Exception as e:
        if verbose:
            print(f"  Synthesis failed (LLM offline?): {e}")
        return None
