"""CLI entry point for mxlm."""
import argparse
import sys
from pathlib import Path

from .config import Config
from .llm import LLM
from .wiki import Wiki
from .ingest import ingest_all
from .absorb import absorb_entry, get_absorbed, mark_absorbed
from .query import query
from .train import prepare_training_data, get_train_command, get_serve_command


def cmd_init(args, config: Config):
    for d in (config.data_dir, config.entries_dir, config.state_dir):
        d.mkdir(parents=True, exist_ok=True)
    Wiki(config.wiki_dir).init()

    if args.endpoint:
        config.base_url = args.endpoint
    if args.model:
        config.model = args.model
    config.save()

    print(f"Initialized mxlm in {config.root}")
    print(f"  data/     — put raw files here")
    print(f"  entries/  — parsed entries (auto-generated)")
    print(f"  wiki/     — your knowledge wiki (auto-generated)")
    print(f"  .mxlm/   — config and state")
    print(f"\nLLM endpoint: {config.base_url}")
    print(f"\nNext steps:")
    print(f"  1. Start your model server (see below)")
    print(f"  2. Drop files in data/")
    print(f"  3. mxlm ingest && mxlm absorb")
    print(f"\nServer options:")
    print(f"  mlx-vlm:   python -m mlx_vlm.server --model mlx-community/gemma-4-31b-it-4bit --port 8080")
    print(f"  vllm-mlx:  vllm-mlx serve mlx-community/gemma-4-31b-it-4bit --port 8080")
    print(f"  ollama:    ollama serve  (then: mxlm --endpoint http://localhost:11434/v1 absorb)")


def cmd_ingest(args, config: Config):
    new = ingest_all(config.data_dir, config.entries_dir)
    if new:
        print(f"Ingested {len(new)} new entries:")
        for e in new:
            print(f"  + {e.name}")
    else:
        print("No new files to ingest.")


def cmd_absorb(args, config: Config):
    wiki = Wiki(config.wiki_dir)
    wiki.init()
    llm = LLM(config.base_url, config.model, config.api_key)

    entries = sorted(config.entries_dir.glob("*.md"))
    if not entries:
        print("No entries found. Run `mxlm ingest` first.")
        return

    absorbed = get_absorbed(config.state_dir)
    if args.reabsorb:
        pending = entries
    else:
        pending = [e for e in entries if e.name not in absorbed]

    if not pending:
        print("All entries absorbed. Use --all to re-absorb.")
        return

    print(f"Absorbing {len(pending)} entries...\n")

    for i, entry in enumerate(pending, 1):
        print(f"[{i}/{len(pending)}] {entry.name}")
        try:
            affected = absorb_entry(entry, wiki, llm, verbose=args.verbose)
            mark_absorbed(entry, affected, config.state_dir)
            for path in affected:
                print(f"  -> {path}")
        except Exception as e:
            print(f"  Error: {e}")
            if args.verbose:
                import traceback
                traceback.print_exc()

    wiki.rebuild_index()

    # Update QMD index if available
    from .search import qmd_available, update_index
    if qmd_available():
        print("Updating search index...")
        update_index()

    print(f"\nDone. Wiki has {len(wiki.list_articles())} articles.")


def cmd_query(args, config: Config):
    wiki = Wiki(config.wiki_dir)
    llm = LLM(config.base_url, config.model, config.api_key)
    print(query(args.question, wiki, llm, verbose=args.verbose))


def cmd_status(args, config: Config):
    wiki = Wiki(config.wiki_dir)
    entries = list(config.entries_dir.glob("*.md")) if config.entries_dir.exists() else []
    articles = wiki.list_articles()
    absorbed = get_absorbed(config.state_dir)

    raw = []
    if config.data_dir.exists():
        for ext in ("*.md", "*.txt", "*.json", "*.markdown"):
            raw.extend(config.data_dir.rglob(ext))

    print("mxlm status")
    print(f"  Raw files:  {len(raw)} in data/")
    print(f"  Entries:    {len(entries)} in entries/")
    print(f"  Absorbed:   {len(absorbed)} / {len(entries)}")
    print(f"  Articles:   {len(articles)} in wiki/")
    print(f"  LLM:        {config.base_url}")

    if articles:
        by_dir: dict[str, int] = {}
        for p in articles:
            d = str(p.relative_to(wiki.dir).parent)
            d = d if d != "." else "general"
            by_dir[d] = by_dir.get(d, 0) + 1
        print("\n  Categories:")
        for d in sorted(by_dir):
            print(f"    {d}: {by_dir[d]}")


def cmd_harvest(args, config: Config):
    """Harvest data from a specific source."""
    from .harvest import get_harvester, HARVESTERS

    source = args.source

    if source == "list":
        print("Available sources:\n")
        print("  LOCAL (reads directly from your Mac — no export needed):")
        print("    imessage     iMessage conversations")
        print("    notes        Apple Notes")
        print("    chrome       Chrome history + bookmarks")
        print("    safari       Safari history")
        print("")
        print("  EXPORT (you provide the exported file):")
        print("    chatgpt      ChatGPT/Gemini/Grok conversations (JSON)")
        print("    gmail        Gmail via Google Takeout (MBOX)")
        print("    meta         Facebook + Instagram data download (JSON)")
        print("    x            X/Twitter bookmarks + likes (JSON/HAR)")
        print("")
        print("  BROWSER (Playwright — automated, no manual DevTools):")
        print("    x            X/Twitter bookmarks + likes (auto-scroll + capture)")
        print("                   First run:  mxlm harvest x --login")
        print("                   Then:       mxlm harvest x")
        print("                   With likes: mxlm harvest x --likes")
        print("")
        print("  API (uses authenticated CLI tools):")
        print("    github       GitHub stars + forks (via gh CLI)")
        print("    memories     What AI platforms know about you (ChatGPT Hummingbird, etc.)")
        print("    sessions     Claude Code session logs from ~/.claude/projects/")
        return

    try:
        mod = get_harvester(source)
    except ValueError as e:
        print(f"Error: {e}")
        print("Run 'mxlm harvest list' to see available sources.")
        return

    kwargs = {"entries_dir": config.entries_dir, "verbose": args.verbose}
    if hasattr(args, "path") and args.path:
        kwargs["path"] = args.path
    if hasattr(args, "since") and args.since:
        kwargs["since"] = args.since
    if hasattr(args, "setup") and args.setup:
        kwargs["setup"] = True
    if hasattr(args, "login") and args.login:
        kwargs["setup"] = True
    if hasattr(args, "likes") and args.likes:
        kwargs["likes"] = True

    print(f"Harvesting: {source}")
    new_entries = mod.harvest(**kwargs)

    if new_entries:
        print(f"\n  {len(new_entries)} new entries created")
        if args.verbose:
            for e in new_entries[:10]:
                print(f"    + {e.name}")
            if len(new_entries) > 10:
                print(f"    ... and {len(new_entries) - 10} more")
    else:
        print("  No new entries.")


def cmd_train(args, config: Config):
    """Prepare training data and show fine-tuning command."""
    llm = None
    if not args.voice_only:
        llm = LLM(config.base_url, config.model, config.api_key)

    train_dir = prepare_training_data(config, llm=llm, verbose=args.verbose)

    meta_file = train_dir / "meta.json"
    if not meta_file.exists():
        return

    import json
    with open(meta_file) as f:
        meta = json.load(f)

    print(f"\n{'='*60}")
    print(f"Training data ready: {meta['total_samples']} samples")
    print(f"  Voice:     {meta['voice_samples']}")
    print(f"  Knowledge: {meta['knowledge_samples']}")
    print(f"{'='*60}")

    print(f"\nStep 1 — Fine-tune (run this in your ~/.venv):\n")
    print(f"  {get_train_command(config)}")

    print(f"\nStep 2 — Serve with adapter:\n")
    print(f"  {get_serve_command(config)}")

    print(f"\nStep 3 — Use mxlm as normal (it talks to the same endpoint)")
    print(f"\nThe adapter is ~50-200MB and model-specific.")
    print(f"When you swap models, re-run: mxlm train && <step 1 command>")


def cmd_apps(args, config: Config):
    """Manage the personal app store."""
    from .appstore import (
        list_apps, get_app, set_status, propose_app,
        approve_app, health_check, STATUS_ICONS,
    )

    action = args.app_action

    if action == "list":
        apps = list_apps(config, status_filter=args.filter, verbose=args.verbose)
        if not apps:
            print("No apps in registry. Run `mxlm apps scan` to auto-detect.")
            return

        current_status = None
        for app in apps:
            status = app.get("status", "unknown")
            if status != current_status:
                current_status = status
                print(f"\n  {STATUS_ICONS.get(status, '❓')} {status.upper()}")

            alias = f" ({app['alias']})" if app.get("alias") else ""
            commits = f"  {app.get('commits', '')}c" if app.get("commits") else ""
            stack = f"  [{app.get('stack', '')}]" if app.get("stack") else ""
            desc = app.get("description", "")[:55]
            print(f"    {app['name']:<22s}{alias}{stack}{commits}  {desc}")

        print()

    elif action == "status":
        app_name = args.name
        app = get_app(config, app_name)
        if not app:
            print(f"App not found: {app_name}")
            return

        icon = STATUS_ICONS.get(app.get("status", ""), "❓")
        print(f"{icon} {app['name']}")
        print(f"  Status:      {app.get('status', 'unknown')}")
        print(f"  Description: {app.get('description', '')}")
        if app.get("path"):
            print(f"  Path:        {app['path']}")
        if app.get("stack"):
            print(f"  Stack:       {app['stack']}")
        if app.get("repo"):
            print(f"  Repo:        {app['repo']}")
        if app.get("commits"):
            print(f"  Commits:     {app['commits']}")
        if app.get("priority"):
            print(f"  Priority:    {app['priority']}")
        if app.get("rules"):
            print(f"  Rules:")
            for r in app["rules"]:
                print(f"    • {r}")

    elif action == "set":
        if not args.name or not args.new_status:
            print("Usage: mxlm apps set <name> <status>")
            return
        if set_status(config, args.name, args.new_status):
            print(f"  {args.name} → {args.new_status}")
        else:
            print(f"  App not found: {args.name}")

    elif action == "propose":
        if not args.name or not args.description:
            print("Usage: mxlm apps propose <name> --description 'what it does'")
            return
        app = propose_app(config, args.name, args.description,
                          origin=args.origin or "manual")
        print(f"  💡 Proposed: {args.name}")
        print(f"     {args.description}")

    elif action == "approve":
        if not args.name:
            print("Usage: mxlm apps approve <name>")
            return
        if approve_app(config, args.name, args.path):
            print(f"  ✅ Approved: {args.name}")
        else:
            print(f"  App not found: {args.name}")

    elif action == "health":
        issues = health_check(config)
        if not issues:
            print("  All apps healthy ✓")
        else:
            for issue in issues:
                icon = "⚠️" if issue["level"] == "warn" else "❌"
                print(f"  {icon} {issue['app']}: {issue['msg']}")

    else:
        print("Usage: mxlm apps <list|status|set|propose|approve|health>")


def cmd_research(args, config: Config):
    """Research a topic — like /last30days but native to mxlm."""
    from .research import research_topic

    topic = args.topic
    if not topic:
        print("Usage: mxlm research \"topic\"")
        return

    timelimit = args.timeframe or "m"
    no_synth = hasattr(args, "no_synthesis") and args.no_synthesis

    print(f"Researching: {topic}\n")
    entry = research_topic(
        topic,
        config,
        max_results=args.results or 8,
        timelimit=timelimit,
        synthesize=not no_synth,
        verbose=args.verbose,
    )
    if entry:
        print(f"\n  Saved: {entry.name}")
        print(f"  Run 'mxlm absorb' to integrate into the wiki.")


def cmd_models(args, config: Config):
    """Browse MLX-community models on Hugging Face (HF as catalog, not runtime)."""
    from .models import browse_models, get_active_model_info, find_updates

    action = args.models_action

    if action == "browse":
        models = browse_models(
            search=args.search,
            capability=args.capability,
            limit=args.limit or 20,
        )
        if not models:
            print("  No models found (or HF API unavailable)")
            return
        _print_model_list(models, config)

    elif action == "search":
        if not args.search:
            print("Usage: mxlm models search <query>")
            return
        models = browse_models(search=args.search, limit=args.limit or 15)
        _print_model_list(models, config)

    elif action == "active":
        info = get_active_model_info(config)
        if not info:
            print(f"  Active model: {config.model}")
            print(f"  (could not fetch HF metadata)")
            return
        print(f"  🟢 Active: {info['id']}")
        print(f"     Downloads:    {info['downloads']:,}")
        print(f"     Likes:        {info['likes']}")
        print(f"     Last updated: {info['modified']}")
        print(f"     Size:         {info['size']}")
        print(f"     Quant:        {info['quant']}")
        print(f"     Capabilities: {', '.join(info['capabilities'])}")

    elif action == "updates":
        print(f"  Looking for updates to: {config.model}\n")
        updates = find_updates(config)
        if not updates:
            print("  No related models found in mlx-community")
            return
        active_id = config.model
        for m in updates:
            marker = "  ← active" if m["id"] == active_id else ""
            print(f"  {m['name']:55s} {m['size']:6s} {m['quant']:8s} ↓{m['downloads']:>10,}{marker}")

    else:
        print("Usage: mxlm models <browse|search|active|updates>")


def _print_model_list(models, config):
    active = config.model
    print(f"\n  {'Model':<55} {'Size':<7} {'Quant':<8} {'Downloads':>11}  Caps")
    print(f"  {'-'*55} {'-'*7} {'-'*8} {'-'*11}  {'-'*8}")
    for m in models:
        marker = " ★" if m["id"] == active else ""
        caps = ",".join(m["capabilities"])
        print(f"  {m['name'][:55]:<55} {m['size']:<7} {m['quant']:<8} {m['downloads']:>11,}  {caps}{marker}")
    print(f"\n  ★ = currently active model")


def cmd_challenge(args, config: Config):
    """Question your assumptions — adversarial wiki review."""
    from .challenge import run_challenge
    days = args.days if hasattr(args, "days") and args.days else 7
    dry_run = hasattr(args, "dry_run") and args.dry_run
    report = run_challenge(config, days=days, dry_run=dry_run, verbose=args.verbose)
    print(report)


def cmd_timeline(args, config: Config):
    """Track how your knowledge on a topic evolved over time."""
    from .timeline import build_timeline, format_timeline
    events = build_timeline(
        config, args.topic,
        from_date=args.start if hasattr(args, "start") else None,
        to_date=args.end if hasattr(args, "end") else None,
        verbose=args.verbose,
    )
    print(format_timeline(events, args.topic))


def cmd_graph(args, config: Config):
    """Build and analyze code knowledge graphs."""
    from .graph import (
        build_graph, save_graph, load_graph, analyze_graph,
        graph_summary, find_overlaps, graphify_available,
    )
    from .appstore import get_app, load_registry

    if not graphify_available():
        print("graphify not installed. Run: pip install graphifyy")
        return

    action = args.graph_action

    if action == "build":
        if args.name:
            # Build graph for a single app
            app = get_app(config, args.name)
            if not app:
                print(f"App not found: {args.name}")
                return
            path = Path(app.get("path", "")).expanduser()
            print(f"Building graph for {args.name}...")
            extraction = build_graph(path, verbose=args.verbose)
            if extraction:
                graph_path = save_graph(path, extraction)
                analysis = analyze_graph(extraction)
                print(f"  {analysis['stats']['total_nodes']} nodes, {analysis['stats']['total_edges']} edges")
                if analysis["god_nodes"]:
                    print(f"  God nodes:")
                    for n in analysis["god_nodes"][:5]:
                        print(f"    {n['label']} ({n['type']}, degree {n['degree']})")
                print(f"  Saved: {graph_path}")
            else:
                print("  No source files found")
        else:
            # Build graphs for all maintained + active apps
            print("Building graphs for all maintained/active apps...\n")
            registry = load_registry(config)
            built = 0
            for name, data in registry.get("apps", {}).items():
                if data.get("status") in ("frozen", "dormant", "proposed"):
                    continue
                path = Path(data.get("path", "")).expanduser()
                if not path.exists():
                    continue
                print(f"  {name}...")
                extraction = build_graph(path, verbose=False)
                if extraction and extraction.get("nodes"):
                    save_graph(path, extraction)
                    stats = analyze_graph(extraction)["stats"]
                    print(f"    {stats['total_nodes']} nodes, {stats['total_edges']} edges")
                    built += 1
                else:
                    print(f"    (no source files)")
            print(f"\n  {built} graphs built")

    elif action == "show":
        if not args.name:
            print("Usage: mxlm graph show <app-name>")
            return
        app = get_app(config, args.name)
        if not app:
            print(f"App not found: {args.name}")
            return
        path = Path(app.get("path", "")).expanduser()
        graph = load_graph(path)
        if not graph:
            print(f"No graph for {args.name}. Run: mxlm graph build {args.name}")
            return
        print(f"Graph: {args.name}\n")
        print(graph_summary(graph))

    elif action == "overlap":
        print("Scanning for cross-project code duplication...\n")
        overlaps = find_overlaps(config, verbose=args.verbose)
        if not overlaps:
            print("  No significant overlaps found (need 3+ shared function/class names)")
        else:
            for o in overlaps[:10]:
                pct = f"{o['similarity']:.0%}"
                print(f"  {o['app_a']} ↔ {o['app_b']}: {o['shared_count']} shared ({pct})")
                for name in o["shared_names"][:5]:
                    print(f"    · {name}")
                print()

    else:
        print("Usage: mxlm graph <build|show|overlap> [app-name]")


def cmd_4n1d(args, config: Config):
    """Scaffold or run 4N1D roadmap triage."""
    if args.action == "scaffold":
        from .scaffold import scaffold_all, scaffold_4n1d, ensure_git
        if args.name:
            # Scaffold a single app
            from .appstore import get_app
            app = get_app(config, args.name)
            if not app:
                print(f"App not found: {args.name}")
                return
            path = Path(app.get("path", "")).expanduser()
            ensure_git(path, verbose=args.verbose)
            scaffold_4n1d(path, description=app.get("description", ""), verbose=True)
            print(f"  4N1D scaffolded for {args.name}")
        else:
            # Scaffold all maintained + active
            print("Scaffolding 4N1D across all maintained and active apps...\n")
            results = scaffold_all(config, verbose=args.verbose)
            if results["git_init"]:
                print(f"\n  Git initialized: {', '.join(results['git_init'])}")
            if results["scaffolded"]:
                print(f"  Scaffolded: {', '.join(results['scaffolded'])}")
            if results["errors"]:
                for e in results["errors"]:
                    print(f"  Error: {e}")
            print(f"\n  Total: {len(results['scaffolded'])} scaffolded, "
                  f"{len(results['skipped'])} skipped (frozen/dormant)")

    elif args.action == "check":
        # Check anti-patterns across all apps
        from .appstore import load_registry
        registry = load_registry(config)
        print("4N1D anti-pattern check:\n")
        for name, data in registry.get("apps", {}).items():
            status = data.get("status", "")
            if status in ("frozen", "dormant", "proposed"):
                continue
            path = Path(data.get("path", "")).expanduser()
            roadmap = path / "docs" / "roadmap"
            if not roadmap.exists():
                print(f"  ❌ {name}: no docs/roadmap/")
                continue
            _check_4n1d(name, roadmap)
    else:
        print("Usage: mxlm 4n1d <scaffold|check> [app-name]")


def _check_4n1d(name: str, roadmap: Path):
    """Check 4N1D anti-patterns for a single project."""
    issues = []

    now = roadmap / "NOW.md"
    if now.exists():
        content = now.read_text()
        # Count items (## headers that aren't the title)
        items = [l for l in content.split("\n") if l.startswith("## [")]
        if len(items) > 4:
            issues.append(f"NOW has {len(items)} items (max 4)")
        if items and not any("[learn]" in i for i in items):
            issues.append("NOW has no [learn] items")
    else:
        issues.append("Missing NOW.md")

    for f in ["NEXT.md", "NOT-YET.md", "NEVER.md", "DONE.md"]:
        if not (roadmap / f).exists():
            issues.append(f"Missing {f}")

    if issues:
        for i in issues:
            print(f"  ⚠️  {name}: {i}")
    else:
        print(f"  ✓  {name}")


def cmd_sync(args, config: Config):
    """Incremental harvest of all local sources (called by scheduler or manually)."""
    from .daemon import run_sync, process_staged
    process_staged(config, verbose=args.verbose)
    run_sync(config, verbose=args.verbose)


def cmd_schedule(args, config: Config):
    """Install or manage the background harvest scheduler."""
    from .daemon import install_schedule, uninstall_schedule

    if args.action == "install":
        install_schedule(config, interval_minutes=args.interval)
    elif args.action == "uninstall":
        uninstall_schedule()
    elif args.action == "status":
        from .daemon import get_last_harvest, DELTA_SOURCES, API_SOURCES
        plist = Path.home() / "Library" / "LaunchAgents" / "com.mxlm.harvest.plist"
        if plist.exists():
            print(f"Schedule: installed ({plist})")
        else:
            print("Schedule: not installed")
        print(f"\nLast harvest times:")
        for source in DELTA_SOURCES + API_SOURCES:
            last = get_last_harvest(config.state_dir, source)
            print(f"  {source:12s} {last or 'never'}")


def main():
    parser = argparse.ArgumentParser(
        prog="mxlm",
        description="Private knowledge wiki powered by local LLM",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("--endpoint", help="LLM server URL (e.g. http://localhost:8080/v1)")
    parser.add_argument("--model", help="Model name to pass to server")

    sub = parser.add_subparsers(dest="command")
    sub.add_parser("init", help="Initialize project")
    sub.add_parser("ingest", help="Ingest raw data into entries")

    absorb_p = sub.add_parser("absorb", help="Absorb entries into wiki")
    absorb_p.add_argument("--all", dest="reabsorb", action="store_true")

    query_p = sub.add_parser("query", help="Query the wiki")
    query_p.add_argument("question")

    harvest_p = sub.add_parser("harvest", help="Harvest data from a source")
    harvest_p.add_argument("source", help="Source name (or 'list' to show all)")
    harvest_p.add_argument("--path", help="Path to export file/directory")
    harvest_p.add_argument("--since", help="Only harvest after this date (YYYY-MM-DD)")
    harvest_p.add_argument("--setup", action="store_true",
                           help="Relaunch Chrome with debugging (X/Twitter)")
    harvest_p.add_argument("--login", action="store_true",
                           help="Alias for --setup")
    harvest_p.add_argument("--likes", action="store_true",
                           help="Also capture likes (X/Twitter)")

    sub.add_parser("sync", help="Incremental harvest of all local sources")

    apps_p = sub.add_parser("apps", help="Personal app store")
    apps_p.add_argument("app_action", choices=["list", "status", "set", "propose", "approve", "health"],
                        help="Action to perform")
    apps_p.add_argument("name", nargs="?", help="App name")
    apps_p.add_argument("new_status", nargs="?",
                        help="New status (for 'set' action)")
    apps_p.add_argument("--filter", help="Filter by status")
    apps_p.add_argument("--description", help="App description (for 'propose')")
    apps_p.add_argument("--origin", help="Where the idea came from")
    apps_p.add_argument("--path", help="App path (for 'approve')")

    research_p = sub.add_parser("research", help="Research a topic via web (last 30 days)")
    research_p.add_argument("topic", help="What to research")
    research_p.add_argument("--timeframe", choices=["d", "w", "m", "y"], default="m",
                            help="Time window: d=day, w=week, m=month, y=year")
    research_p.add_argument("--results", type=int, default=8, help="Number of search results")
    research_p.add_argument("--no-synthesis", action="store_true",
                            help="Skip LLM synthesis (raw results only)")

    models_p = sub.add_parser("models", help="Browse MLX models on Hugging Face")
    models_p.add_argument("models_action", choices=["browse", "search", "active", "updates"])
    models_p.add_argument("search", nargs="?", help="Search query")
    models_p.add_argument("--capability", choices=["text", "vision", "audio", "embedding", "code"])
    models_p.add_argument("--limit", type=int, default=20)

    chal_p = sub.add_parser("challenge", help="Question your assumptions (adversarial review)")
    chal_p.add_argument("--days", type=int, default=7, help="Look back N days (default: 7)")
    chal_p.add_argument("--dry-run", action="store_true", help="Show what would be analyzed")

    tl_p = sub.add_parser("timeline", help="Track knowledge evolution over time")
    tl_p.add_argument("topic", help="Topic to trace")
    tl_p.add_argument("--from", dest="start", help="Start date (YYYY-MM-DD)")
    tl_p.add_argument("--to", dest="end", help="End date (YYYY-MM-DD)")

    graph_p = sub.add_parser("graph", help="Code knowledge graphs (build/show/overlap)")
    graph_p.add_argument("graph_action", choices=["build", "show", "overlap"])
    graph_p.add_argument("name", nargs="?", help="App name (builds all if omitted)")

    n1d_p = sub.add_parser("4n1d", help="4N1D roadmap framework (scaffold/check)")
    n1d_p.add_argument("action", choices=["scaffold", "check"])
    n1d_p.add_argument("name", nargs="?", help="App name (optional, scaffolds all if omitted)")

    sched_p = sub.add_parser("schedule", help="Manage background harvest scheduler")
    sched_p.add_argument("action", choices=["install", "uninstall", "status"])
    sched_p.add_argument("--interval", type=int, default=60,
                         help="Harvest interval in minutes (default: 60)")

    train_p = sub.add_parser("train", help="Prepare training data + fine-tune")
    train_p.add_argument("--voice-only", action="store_true",
                         help="Only generate voice data (no LLM needed)")

    sub.add_parser("status", help="Show stats")
    sub.add_parser("ui", help="Open the dashboard (web UI)")
    sub.add_parser("demo", help="Launch demo with mock data")
    sub.add_parser("menubar", help="Launch menu bar app")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)

    config = Config.load()
    if args.endpoint:
        config.base_url = args.endpoint
    if args.model:
        config.model = args.model

    if args.command == "ui":
        from .ui import start_ui
        start_ui(config)
        return

    if args.command == "menubar":
        from .menubar import main as menubar_main
        menubar_main()
        return

    if args.command == "demo":
        from .demo import setup_demo
        from .ui import start_ui
        demo_config = setup_demo()
        # Flag demo mode for mock query answers
        (demo_config.state_dir / "demo_mode").write_text("1")
        start_ui(demo_config)
        return

    {"init": cmd_init, "ingest": cmd_ingest, "absorb": cmd_absorb,
     "query": cmd_query, "harvest": cmd_harvest, "apps": cmd_apps,
     "research": cmd_research, "models": cmd_models,
     "challenge": cmd_challenge, "timeline": cmd_timeline,
     "graph": cmd_graph, "4n1d": cmd_4n1d,
     "sync": cmd_sync, "schedule": cmd_schedule, "train": cmd_train,
     "status": cmd_status}[args.command](args, config)
