"""MCP server for mxlm — exposes the full knowledge wiki to any AI agent.

Claude Code, Cursor, Codex, or any MCP client can natively:
  - Query the wiki
  - Search entries and articles
  - Ingest new data
  - Read wiki articles
  - Check app status
  - View knowledge timeline
  - Run assumption challenges

Usage:
  claude mcp add mxlm -- python -m mxlm.mcp_server

  Or manually:
  python -m mxlm.mcp_server
"""

from pathlib import Path

from mcp.server.fastmcp import FastMCP

from .config import Config

mcp = FastMCP(
    "mxlm",
    instructions="My eXtension Language Model — private knowledge wiki, app factory, and personal AI. Query the wiki, search entries, ingest data, manage apps, track knowledge evolution.",
)

# Load config from cwd (or mxlm project root)
_config: Config | None = None


def _get_config() -> Config:
    global _config
    if _config is None:
        # Honor MXLM_ROOT if set, otherwise walk up from cwd looking for an
        # mxlm project marker, then fall back to cwd.
        import os
        env_root = os.environ.get("MXLM_ROOT")
        candidates = []
        if env_root:
            candidates.append(Path(env_root).expanduser())
        cwd = Path.cwd()
        candidates.extend([cwd, *cwd.parents])

        for candidate in candidates:
            if (candidate / ".mxlm").exists() or (candidate / "registry.yaml").exists():
                _config = Config.load(candidate)
                break
        if _config is None:
            _config = Config.load()
    return _config


# ═══════════════════════════════════════
# WIKI — Read and query the knowledge base
# ═══════════════════════════════════════


@mcp.tool()
def wiki_query(question: str) -> str:
    """Answer a question from the personal knowledge wiki. Uses QMD hybrid search
    (BM25 + vector + LLM reranking) to find relevant articles, then synthesizes
    an answer. Returns markdown with [[Wiki Links]] citations."""
    config = _get_config()
    from .search import qmd_available, search_all

    if qmd_available():
        results = search_all(question, limit=8)
        if results:
            articles = "\n\n---\n\n".join(
                f"## {r['path']}\n\n{r['content']}" for r in results if r["content"]
            )
            return f"Found {len(results)} relevant documents:\n\n{articles}"

    # Fallback: read wiki index
    from .wiki import Wiki
    wiki = Wiki(config.wiki_dir)
    return wiki.read_index()


@mcp.tool()
def wiki_search(query: str, collection: str = "all", limit: int = 5) -> str:
    """Search the knowledge base. Collection can be 'wiki', 'entries', or 'all'.
    Returns matching documents ranked by relevance."""
    from .search import search_wiki, search_entries, search_all

    if collection == "wiki":
        results = search_wiki(query, limit=limit)
    elif collection == "entries":
        results = search_entries(query, limit=limit)
    else:
        results = search_all(query, limit=limit)

    if not results:
        return f"No results for '{query}'"

    lines = [f"Found {len(results)} results:\n"]
    for r in results:
        score = f" ({r['score']:.0%})" if r.get("score") else ""
        lines.append(f"### {r['path']}{score}\n{r['content'][:500]}\n")
    return "\n".join(lines)


@mcp.tool()
def wiki_read(article_path: str) -> str:
    """Read a specific wiki article by path (e.g., 'people/alex-chen.md')."""
    config = _get_config()
    from .wiki import Wiki
    wiki = Wiki(config.wiki_dir)
    content = wiki.read_article(article_path)
    return content if content else f"Article not found: {article_path}"


@mcp.tool()
def wiki_list() -> str:
    """List all wiki articles with their titles."""
    config = _get_config()
    from .wiki import Wiki
    wiki = Wiki(config.wiki_dir)
    return wiki.read_index()


# ═══════════════════════════════════════
# INGEST — Add new data to the knowledge base
# ═══════════════════════════════════════


@mcp.tool()
def ingest_text(content: str, source_name: str = "mcp-input") -> str:
    """Ingest raw text into the knowledge base as a new entry.
    The content will be available for wiki absorption on the next absorb run."""
    config = _get_config()
    from datetime import datetime
    from .harvest.base import write_entry

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    entry_name = f"mcp-{source_name}-{timestamp}.md"
    frontmatter = {
        "source": "mcp",
        "ingested": datetime.now().isoformat(),
        "type": "mcp-input",
    }
    result = write_entry(config.entries_dir, entry_name, content, frontmatter)
    if result:
        return f"Ingested as {entry_name}. Run 'mxlm absorb' to synthesize into wiki."
    return "Entry already exists."


@mcp.tool()
def research(topic: str, timeframe: str = "m", results: int = 8) -> str:
    """Research a topic via web search (last 30 days by default).

    Searches DuckDuckGo for recent discussion, fetches top results, synthesizes
    a briefing using the local LLM, and ingests it as an entry. The briefing
    is then absorbed into the wiki on the next absorb run.

    timeframe: 'd'=day, 'w'=week, 'm'=month (default), 'y'=year
    """
    config = _get_config()
    from .research import research_topic

    entry = research_topic(
        topic, config,
        max_results=results,
        timelimit=timeframe,
        synthesize=True,
    )
    if entry:
        return f"Research saved as {entry.name}. Run absorb to integrate into wiki."
    return f"Research failed for '{topic}' (no results or search unavailable)."


@mcp.tool()
def ingest_url(url: str) -> str:
    """Fetch a URL and ingest its content as a new entry."""
    config = _get_config()
    from datetime import datetime
    import urllib.request

    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            html = resp.read().decode("utf-8", errors="replace")
        # Strip HTML tags (basic)
        import re
        text = re.sub(r"<[^>]+>", "", html)
        text = re.sub(r"\s+", " ", text).strip()[:5000]

        from .harvest.base import write_entry
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        safe_url = re.sub(r"[^a-zA-Z0-9]", "-", url)[:60]
        entry_name = f"mcp-url-{timestamp}-{safe_url}.md"
        frontmatter = {
            "source": "mcp-url",
            "ingested": datetime.now().isoformat(),
            "type": "web-page",
            "url": url,
        }
        result = write_entry(config.entries_dir, entry_name, f"# {url}\n\n{text}", frontmatter)
        return f"Ingested {len(text)} chars from {url}" if result else "Already ingested."
    except Exception as e:
        return f"Failed to fetch {url}: {e}"


# ═══════════════════════════════════════
# APPS — Project management
# ═══════════════════════════════════════


@mcp.tool()
def apps_list() -> str:
    """List all apps in the personal app store with their status, description, and priority."""
    config = _get_config()
    from .appstore import list_apps, STATUS_ICONS

    apps = list_apps(config)
    lines = []
    current = None
    for app in apps:
        s = app.get("status", "?")
        if s != current:
            current = s
            lines.append(f"\n{STATUS_ICONS.get(s, '?')} {s.upper()}")
        alias = f" ({app['alias']})" if app.get("alias") else ""
        lines.append(f"  {app['name']}{alias} — {app.get('description', '')[:60]}")
    return "\n".join(lines)


@mcp.tool()
def apps_status(name: str) -> str:
    """Get detailed status of a specific app by name or alias."""
    config = _get_config()
    from .appstore import get_app

    app = get_app(config, name)
    if not app:
        return f"App not found: {name}"

    lines = [f"# {app['name']}"]
    for key in ["status", "description", "path", "stack", "repo", "commits", "priority"]:
        if app.get(key):
            lines.append(f"**{key}**: {app[key]}")
    if app.get("rules"):
        lines.append("**Rules:**")
        for r in app["rules"]:
            lines.append(f"  - {r}")
    return "\n".join(lines)


@mcp.tool()
def apps_health() -> str:
    """Run health checks across all maintained apps. Flags uncommitted changes and stale projects."""
    config = _get_config()
    from .appstore import health_check

    issues = health_check(config)
    if not issues:
        return "All apps healthy."
    return "\n".join(
        f"{'⚠️' if i['level'] == 'warn' else '❌'} {i['app']}: {i['msg']}"
        for i in issues
    )


# ═══════════════════════════════════════
# KNOWLEDGE — Timeline and challenge
# ═══════════════════════════════════════


@mcp.tool()
def knowledge_timeline(topic: str, from_date: str = "", to_date: str = "") -> str:
    """Track how knowledge about a topic evolved over time.
    Shows chronological events from entries and wiki articles."""
    config = _get_config()
    from .timeline import build_timeline, format_timeline

    events = build_timeline(
        config, topic,
        from_date=from_date or None,
        to_date=to_date or None,
    )
    return format_timeline(events, topic)


@mcp.tool()
def knowledge_challenge(days: int = 7) -> str:
    """Question your assumptions. Analyzes recent entries against the wiki
    to find contradictions, outdated assumptions, and knowledge gaps.
    Returns a structured report. Requires LLM server running."""
    config = _get_config()
    from .challenge import run_challenge

    try:
        return run_challenge(config, days=days)
    except Exception as e:
        return f"Challenge failed (is LLM server running?): {e}"


# ═══════════════════════════════════════
# STATUS — System overview
# ═══════════════════════════════════════


@mcp.tool()
def mxlm_status() -> str:
    """Get a full overview of the mxlm system: entries, articles, sources, apps."""
    config = _get_config()
    from .wiki import Wiki
    from .absorb import get_absorbed

    wiki = Wiki(config.wiki_dir)
    entries = list(config.entries_dir.glob("*.md")) if config.entries_dir.exists() else []
    articles = wiki.list_articles()
    absorbed = get_absorbed(config.state_dir)

    lines = [
        "# mxlm Status",
        f"Entries: {len(entries)}",
        f"Absorbed: {len(absorbed)} / {len(entries)}",
        f"Wiki articles: {len(articles)}",
        f"LLM: {config.base_url}",
        f"Model: {config.model}",
    ]

    if articles:
        lines.append("\nWiki categories:")
        by_dir: dict[str, int] = {}
        for p in articles:
            d = str(p.relative_to(wiki.dir).parent)
            d = d if d != "." else "general"
            by_dir[d] = by_dir.get(d, 0) + 1
        for d in sorted(by_dir):
            lines.append(f"  {d}: {by_dir[d]}")

    return "\n".join(lines)


# ═══════════════════════════════════════
# Entry point
# ═══════════════════════════════════════


def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
