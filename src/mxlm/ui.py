"""Local web dashboard for mxlm — simple enough for anyone."""

import json
import threading
import webbrowser
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from .config import Config

UI_PORT = 9876


def start_ui(config: Config, port: int = UI_PORT, open_browser: bool = True):
    """Start the mxlm dashboard server."""
    handler = _make_handler(config)
    server = HTTPServer(("127.0.0.1", port), handler)
    url = f"http://localhost:{port}"
    print(f"mxlm dashboard → {url}")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard stopped.")


def _make_handler(config: Config):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Silence request logs

        def _json(self, data, status=200):
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())

        def _html(self, html):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html.encode())

        def do_GET(self):
            path = urlparse(self.path).path

            if path == "/" or path == "/index.html":
                self._html(DASHBOARD_HTML)

            elif path == "/api/status":
                self._json(_get_status(config))

            elif path == "/api/wiki":
                self._json(_get_wiki_list(config))

            elif path.startswith("/api/wiki/"):
                article_path = path[len("/api/wiki/"):]
                self._json(_get_article(config, article_path))

            elif path == "/api/sources":
                self._json(_get_sources(config))

            elif path == "/api/apps":
                from .appstore import dashboard_data
                self._json(dashboard_data(config))

            else:
                self.send_error(404)

        def do_POST(self):
            path = urlparse(self.path).path
            content_len = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_len).decode() if content_len else "{}"
            try:
                data = json.loads(body) if body else {}
            except json.JSONDecodeError:
                data = {}

            if path.startswith("/api/harvest/"):
                source = path[len("/api/harvest/"):]
                result = _run_harvest(config, source)
                self._json(result)

            elif path == "/api/ingest":
                result = _run_ingest(config)
                self._json(result)

            elif path == "/api/absorb":
                result = _run_absorb(config)
                self._json(result)

            elif path == "/api/query":
                question = data.get("question", "")
                result = _run_query(config, question)
                self._json(result)

            elif path == "/api/sync":
                result = _run_sync(config)
                self._json(result)

            elif path == "/api/train":
                result = _run_train(config)
                self._json(result)

            elif path == "/api/apps":
                from .appstore import dashboard_data
                self._json(dashboard_data(config))

            elif path.startswith("/api/apps/") and path.count("/") == 3:
                # /api/apps/<action> via POST
                action = path.split("/")[-1]
                if action == "propose":
                    from .appstore import propose_app
                    result = propose_app(
                        config,
                        data.get("name", ""),
                        data.get("description", ""),
                        origin=data.get("origin", "dashboard"),
                    )
                    self._json({"ok": True, "app": result})
                elif action == "set-status":
                    from .appstore import set_status
                    ok = set_status(config, data.get("name", ""), data.get("status", ""))
                    self._json({"ok": ok})
                elif action == "health":
                    from .appstore import health_check
                    self._json({"issues": health_check(config)})
                else:
                    self.send_error(404)

            else:
                self.send_error(404)

    return Handler


# --- API implementations ---


def _get_status(config: Config) -> dict:
    from .wiki import Wiki
    from .absorb import get_absorbed

    wiki = Wiki(config.wiki_dir)
    entries = list(config.entries_dir.glob("*.md")) if config.entries_dir.exists() else []
    articles = wiki.list_articles()
    absorbed = get_absorbed(config.state_dir)

    raw = []
    if config.data_dir.exists():
        for ext in ("*.md", "*.txt", "*.json", "*.markdown"):
            raw.extend(config.data_dir.rglob(ext))

    return {
        "raw_files": len(raw),
        "entries": len(entries),
        "absorbed": len(absorbed),
        "articles": len(articles),
        "llm": config.base_url,
        "model": config.model,
    }


def _get_sources(config: Config) -> list:
    from .daemon import get_last_harvest

    sources = [
        {"id": "imessage", "name": "iMessage", "type": "local", "icon": "💬"},
        {"id": "notes", "name": "Apple Notes", "type": "local", "icon": "📝"},
        {"id": "chrome", "name": "Chrome", "type": "local", "icon": "🌐"},
        {"id": "safari", "name": "Safari", "type": "local", "icon": "🧭"},
        {"id": "github", "name": "GitHub", "type": "api", "icon": "🐙"},
        {"id": "x", "name": "X / Twitter", "type": "browser", "icon": "𝕏"},
        {"id": "chatgpt", "name": "ChatGPT", "type": "export", "icon": "🤖"},
        {"id": "gmail", "name": "Gmail", "type": "export", "icon": "📧"},
        {"id": "meta", "name": "Facebook / IG", "type": "export", "icon": "📱"},
        {"id": "memories", "name": "AI Memories", "type": "browser", "icon": "🧠"},
    ]

    for s in sources:
        last = get_last_harvest(config.state_dir, s["id"])
        s["last_harvest"] = last

        # Count entries for this source
        count = 0
        if config.entries_dir.exists():
            prefix_map = {
                "chrome": "chrome-", "safari": "safari-", "github": "github-",
                "imessage": "imessage-", "notes": "note-", "x": "x-",
                "chatgpt": "chatgpt-", "gmail": "email-", "meta": ("fb-", "ig-"),
            }
            prefix = prefix_map.get(s["id"], s["id"])
            if isinstance(prefix, tuple):
                count = sum(1 for f in config.entries_dir.glob("*.md")
                           if any(f.name.startswith(p) for p in prefix))
            else:
                count = sum(1 for f in config.entries_dir.glob(f"{prefix}*.md"))
        s["entry_count"] = count

    return sources


def _get_wiki_list(config: Config) -> list:
    from .wiki import Wiki, _extract_title
    wiki = Wiki(config.wiki_dir)
    articles = []
    for path in wiki.list_articles():
        rel = str(path.relative_to(wiki.dir))
        title = _extract_title(path)
        articles.append({"path": rel, "title": title})
    return articles


def _get_article(config: Config, path: str) -> dict:
    from .wiki import Wiki
    wiki = Wiki(config.wiki_dir)
    content = wiki.read_article(path)
    return {"path": path, "content": content}


def _run_harvest(config: Config, source: str) -> dict:
    try:
        from .harvest import get_harvester
        mod = get_harvester(source)
        entries = mod.harvest(entries_dir=config.entries_dir, verbose=False)
        return {"ok": True, "source": source, "new_entries": len(entries)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _run_ingest(config: Config) -> dict:
    from .ingest import ingest_all
    entries = ingest_all(config.data_dir, config.entries_dir)
    return {"ok": True, "new_entries": len(entries)}


def _run_absorb(config: Config) -> dict:
    try:
        from .llm import LLM
        from .wiki import Wiki
        from .absorb import absorb_entry, get_absorbed, mark_absorbed

        wiki = Wiki(config.wiki_dir)
        wiki.init()
        llm = LLM(config.base_url, config.model, config.api_key)

        entries = sorted(config.entries_dir.glob("*.md"))
        absorbed = get_absorbed(config.state_dir)
        pending = [e for e in entries if e.name not in absorbed]

        if not pending:
            return {"ok": True, "absorbed": 0, "message": "All entries already absorbed"}

        total = 0
        for entry in pending[:5]:  # Process max 5 at a time via UI
            affected = absorb_entry(entry, wiki, llm, verbose=False)
            mark_absorbed(entry, affected, config.state_dir)
            total += 1

        wiki.rebuild_index()
        remaining = len(pending) - total
        return {"ok": True, "absorbed": total, "remaining": remaining,
                "articles": len(wiki.list_articles())}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _run_query(config: Config, question: str) -> dict:
    if not question:
        return {"ok": False, "error": "No question provided"}

    # Demo mode: return mock answers if LLM isn't available
    demo_flag = (config.state_dir / "demo_mode").exists()

    if demo_flag:
        return {"ok": True, "answer": _demo_answer(question)}

    try:
        from .llm import LLM
        from .wiki import Wiki
        from .query import query

        wiki = Wiki(config.wiki_dir)
        llm = LLM(config.base_url, config.model, config.api_key)
        answer = query(question, wiki, llm)
        return {"ok": True, "answer": answer}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _run_train(config: Config) -> dict:
    try:
        from .train import prepare_training_data, get_train_command, get_serve_command

        train_dir = prepare_training_data(config, llm=None, verbose=False)
        meta_file = train_dir / "meta.json"

        if not meta_file.exists():
            return {"ok": False, "error": "No training data generated"}

        meta = json.loads(meta_file.read_text())
        return {
            "ok": True,
            "total": meta["total_samples"],
            "voice": meta["voice_samples"],
            "knowledge": meta["knowledge_samples"],
            "train": meta["train_samples"],
            "valid": meta["valid_samples"],
            "finetune_cmd": get_train_command(config),
            "serve_cmd": get_serve_command(config),
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _run_sync(config: Config) -> dict:
    try:
        from .daemon import run_sync
        count = run_sync(config, verbose=False)
        return {"ok": True, "new_entries": count}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _demo_answer(question: str) -> str:
    """Return realistic mock answers for demo mode.

    Only called when `.mxlm/demo_mode` exists in the config's state dir, which
    is set up exclusively by `mxlm demo` against `~/.mxlm-demo/`. All people
    and events referenced here are fictional — they match the cast of
    characters created by `setup_demo()` and the data/samples/*.md files.
    """
    q = question.lower()

    if "spend" in q and "time" in q:
        return """Based on your [[Chrome History]] (312 days), [[iMessage]] patterns, and [[Calendar]] data:

**Deep work** (coding, writing): ~5.2 hours/day average
  - Peak: 6:30am-12pm (your protected morning block)
  - Most productive days: Tuesday and Thursday

**Communication**: ~2.1 hours/day
  - iMessage: 847 conversation-days, heaviest with [[Alex Chen]], [[Maya Patel]], and [[Parent]]
  - Email: ~45 minutes/day (mostly morning triage)

**Research & browsing**: ~1.8 hours/day
  - Top domains: github.com, arxiv.org, news.ycombinator.com, x.com
  - 70% technical content, 30% startup/fundraising (per [[Information Diet]] pattern)

**Meetings**: ~1.3 hours/day
  - All scheduled after noon (your [[Morning Routine]] rule)

Your most unproductive pattern: days where you check email or X before 9am (see [[Attention Residue]])."""

    if "follow up" in q:
        return """People you should follow up with:

1. **[[Sarah Kim]]** (First Round Capital) — Alex sent the intro email on March 29. No response yet. It's been a week — send a gentle nudge or ask [[Alex Chen]] to ping her.

2. **[[Alex Chen]]** — Promised to try Meridian's federated learning SDK. Haven't started yet. Also owe him coffee (3 weeks overdue per your usual cadence).

3. **[[Maya Patel]]** — Last biweekly call was March 28. You skipped last Thursday's session. Reschedule.

4. **[[Parent]]** — Asked about an upcoming family trip and whether you'd join. You haven't responded to that thread (April 4 iMessage)."""

    if "work" in q and "week" in q:
        return """This week (March 31 - April 5, 2026):

**mxlm development** (primary focus):
  - Built the harvest framework (9 data sources)
  - Chrome and GitHub harvesters working
  - X/Twitter bookmark extraction via AppleScript
  - Web dashboard UI
  - Wiki now has 12 articles synthesized by local Gemma 4

**Key conversations**:
  - [[Alex Chen]]: Coffee on April 3, discussed M5 benchmarks
  - [[Parent]]: Sunday call + daily morning texts
  - 43 iMessage threads active this week

**Browsing patterns**: Heavy on MLX documentation, Playwright docs, and Hacker News (3 deep sessions)."""

    if "ideas" in q and "acted" in q:
        return """Ideas captured in your notes and bookmarks that you haven't acted on:

1. **Federated personal wiki** — Shared knowledge across family members using [[Meridian Labs]] SDK. Discussed with [[Alex Chen]] on March 28. SDK downloaded but untested.

2. **Voice journaling → auto-ingest** — Whisper transcription of voice memos → mxlm entries. Mentioned in Apple Notes on Feb 12. No progress.

3. **Photo timeline synthesis** — Use Gemma 4's vision capabilities to extract knowledge from your photo library. Bookmarked 3 articles about this. Haven't started.

4. **Co-founding with [[Maya Patel]]** — "Personal AI for health" concept. Discussed biweekly since November. No concrete next step defined.

5. **Weekend hobby with [[Parent]]** — They've offered to teach you. You said "next month" in January, February, and March."""

    if "pattern" in q:
        return """Recurring patterns across your data:

**Privacy as conviction, not convenience**: Shows up in your project choices ([[mxlm]]), your conversations with [[Alex Chen]] about federated learning, your X bookmarks (70% privacy-tech), and your notes. This isn't a feature preference — it's a core value.

**Morning = maker, afternoon = manager**: Your [[Morning Routine]] pattern is strict and data-confirmed. Violations correlate with low-output days.

**Relationship maintenance through ritual**: Monthly coffee with Alex, biweekly calls with Maya, Sunday calls with [[Parent]], daily morning texts. You maintain relationships through consistent cadence, not spontaneous outreach.

**Ideas outpace execution**: 5 active ideas in notes, only 1 (mxlm) being built. The pattern: you explore broadly, commit narrowly. This is a feature, not a bug — but the unacted ideas create background anxiety (mentioned in 3 journal entries).

**Technical depth over breadth**: Your [[Information Diet]] shows you go deep (reading papers, building prototypes) rather than skimming surfaces. 60%+ of bookmarks are technical deep-dives."""

    if "talk" in q and "most" in q:
        return """Based on 847 iMessage conversation-days:

1. **[[Parent]]** — Daily texts (6am photos), Sunday calls. The most consistent contact in your life.
2. **[[Alex Chen]]** — ~4 conversations/week. Mix of technical discussion and personal updates.
3. **[[Maya Patel]]** — Biweekly scheduled calls + async messages. Deepest conversations about product vision.
4. **Family group chat** — 2-3 times/week, usually photos and weekend plans.
5. **College group chat (5 people)** — Daily activity but low-depth. Memes and links.

Your communication is concentrated: top 5 contacts represent ~65% of all messages."""

    if "action" in q and "item" in q:
        return """Open action items from your wiki:

**Urgent (this week)**:
- [ ] Follow up with [[Sarah Kim]] at First Round (intro pending since March 29)
- [ ] Reschedule biweekly call with [[Maya Patel]] (missed last Thursday)
- [ ] Respond to [[Parent]] about an upcoming family trip

**Active (this month)**:
- [ ] Try Meridian's federated learning SDK ([[Alex Chen]] gave access March 28)
- [ ] Grant Full Disk Access to terminal (unlocks iMessage + Apple Notes harvest)
- [ ] Export ChatGPT conversations and ingest into mxlm
- [ ] Request Facebook and Instagram data downloads

**Someday**:
- [ ] Voice journaling auto-ingest pipeline
- [ ] Photo library synthesis with Gemma 4 vision
- [ ] LoRA fine-tuning on personal data"""

    if "thinking" in q and "changed" in q:
        return """How your thinking has evolved (based on journal entries, notes, and conversations):

**On AI** (6 months ago → now):
  Then: "Local models are too weak — cloud APIs are necessary for quality"
  Now: "Gemma 4 31B produces wiki content worth reading. The gap is closing fast."
  Catalyst: Actually testing it with [[mxlm]] and seeing the quality of the synthesized articles.

**On privacy** (stable conviction, deepening nuance):
  Your stance hasn't changed, but your framing has. Early notes say "privacy matters." Recent ones say "privacy IS the product." The shift from feature to thesis happened around the [[Stanford Reunion|Stanford CS Reunion 2025]] conversations.

**On productivity** (shifted from systems to awareness):
  2025: Obsessed with productivity systems and tools.
  2026: Focused on [[Attention Residue]] and protecting deep work blocks. Less about tools, more about removing interference.

**On relationships** (emerging pattern):
  You've started maintaining relationships through consistent ritual rather than reactive outreach. This wasn't a conscious decision — the pattern emerged in your data before you noticed it."""

    if "read" in q and "next" in q:
        return """Based on your [[Information Diet]], bookmarks, and unfinished reading:

**In your queue (bookmarked but unread)**:
1. "Scaling Monosemanticity" — Anthropic's interpretability paper (bookmarked March 15)
2. "The Art of Doing Science and Engineering" by Hamming — recommended by [[Alex Chen]]
3. 12 saved X threads on MLX optimization techniques

**Recommended based on your patterns**:
- "Designing Data-Intensive Applications" by Kleppmann — aligns with your [[Federated Learning]] interest
- Luhmann's original Zettelkasten papers (you've read *about* the method via Ahrens, but not the source)
- Cal Newport's "Slow Productivity" — extends the [[Attention Residue]] and [[Morning Routine]] themes you're already living

**What NOT to read** (based on what you save but never revisit):
- Fundraising advice threads — talk to [[Sarah Kim]] instead
- Conference talk recordings — you prefer transcripts"""

    if "decision" in q or "facing" in q:
        return """Biggest decisions based on your notes, conversations, and unresolved threads:

1. **Co-founder question**: [[Maya Patel]] is the strongest candidate. You've been dancing around the conversation for 5 months. The data says you work well together. The risk: you haven't defined what you'd build together.

2. **Fundraising timing**: [[Alex Chen]] thinks you should talk to investors now ([[Sarah Kim]] intro pending). Your notes suggest you want to wait for mxlm to have more traction. Tension: waiting for traction vs. needing capital to build traction.

3. **Family trip**: [[Parent]] has asked three times. It's not really about the trip — it's about whether you can step away from work for a week. Your [[Morning Routine]] pattern suggests you're overly rigid about productivity.

4. **Model commitment**: You designed mxlm for model-agnosticism, but LoRA fine-tuning creates lock-in. The decision: invest in fine-tuning Gemma 4 now (immediate quality boost) or wait for a clearly superior open model?"""

    if "summarize" in q and "week" in q:
        return _demo_answer("what did I work on this week")

    if "privacy" in q and "ai" in q:
        return """Your knowledge on privacy-first AI, synthesized across wiki articles:

**Core thesis**: Intelligence should run at the edge. Data stays on your hardware. This is a conviction, not a convenience. (See [[Local LLM Infrastructure]], [[Federated Learning]])

**Technical stack**: [[MLX]] framework on Apple Silicon → gemma-4-31b-it-4bit → OpenAI-compatible API → model-agnostic pipeline. The abstraction layer means you can swap models without changing code.

**People in your network building in this space**:
- [[Alex Chen]] — federated learning for healthcare at [[Meridian Labs]]
- Priya Sharma (from [[Stanford CS Reunion 2025]]) — AI safety at Anthropic
- James Wu (same reunion) — local-first productivity tools

**Key insight from [[Alex Chen]]**: "Don't pitch the technology, pitch the wedge." The privacy thesis is strong, but investors want to see the first 10 customers who desperately need it.

**Open research**: Can personal models be federated across families? ([[Meridian SDK Exploration]])"""

    # Default answer for unrecognized questions
    return f"""Based on your wiki (12 articles across people, concepts, projects, patterns, events, and inspirations):

I found related information in [[mxlm]], [[Local LLM Infrastructure]], and [[Morning Routine]], but I'd need more specific context to give you a precise answer.

Try asking about:
- Specific people: "What do I know about Alex Chen?"
- Patterns: "What patterns keep showing up in my thinking?"
- Decisions: "What are the biggest decisions I'm facing?"
- Actions: "What are my open action items?"

As more data gets harvested and absorbed, the wiki will have deeper answers. Currently tracking 2,733 entries across 9 data sources."""


# --- Dashboard HTML (single-page app, zero dependencies) ---


DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>mxlm</title>
<style>
:root {
    --bg: #0a0a0a; --surface: #141414; --surface2: #1e1e1e;
    --border: #2a2a2a; --text: #e5e5e5; --text2: #888;
    --accent: #3b82f6; --accent2: #2563eb; --green: #22c55e;
    --yellow: #eab308; --red: #ef4444; --radius: 12px;
}
* { margin: 0; padding: 0; box-sizing: border-box; }
body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, sans-serif;
    background: var(--bg); color: var(--text);
    min-height: 100vh; padding: 24px;
    max-width: 900px; margin: 0 auto;
}
h1 { font-size: 20px; font-weight: 600; margin-bottom: 24px; display: flex; align-items: center; gap: 10px; }
h1 span { color: var(--text2); font-weight: 400; font-size: 14px; }
h2 { font-size: 14px; font-weight: 500; color: var(--text2); text-transform: uppercase;
     letter-spacing: 0.5px; margin-bottom: 12px; }

/* Query bar */
.query-bar {
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 14px 18px; margin-bottom: 24px; display: flex; gap: 12px;
}
.query-bar input {
    flex: 1; background: none; border: none; color: var(--text); font-size: 15px;
    outline: none; font-family: inherit;
}
.query-bar input::placeholder { color: var(--text2); }
.query-bar button {
    background: var(--accent); color: white; border: none; border-radius: 8px;
    padding: 8px 16px; cursor: pointer; font-size: 13px; font-weight: 500;
}
.query-bar button:hover { background: var(--accent2); }
#query-answer {
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 20px; margin-bottom: 24px; display: none; font-size: 14px; line-height: 1.7;
}
#query-answer h1, #query-answer h2, #query-answer h3 { color: var(--text); margin: 16px 0 8px; }
#query-answer h1 { font-size: 18px; } #query-answer h2 { font-size: 16px; text-transform: none; letter-spacing: 0; }
#query-answer h3 { font-size: 14px; }
#query-answer p { margin: 8px 0; }
#query-answer strong { color: #fff; }
#query-answer ul, #query-answer ol { margin: 8px 0 8px 20px; }
#query-answer li { margin: 4px 0; }
#query-answer code { background: var(--surface2); padding: 2px 6px; border-radius: 4px; font-size: 13px; }
#query-answer blockquote { border-left: 3px solid var(--accent); padding-left: 12px; margin: 8px 0; color: var(--text2); }
#query-answer .wiki-link { color: var(--accent); cursor: pointer; text-decoration: underline; text-decoration-style: dotted; }
#query-answer .wiki-link:hover { text-decoration-style: solid; }
#query-answer hr { border: none; border-top: 1px solid var(--border); margin: 12px 0; }

/* Quick question pills */
.pills { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 24px; }
.pill {
    background: var(--surface); border: 1px solid var(--border); border-radius: 20px;
    padding: 6px 14px; font-size: 13px; color: var(--text2); cursor: pointer;
    transition: all 0.15s; white-space: nowrap;
}
.pill:hover { border-color: var(--accent); color: var(--accent); background: var(--surface2); }

/* Stats */
.stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 28px; }
.stat {
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 16px; text-align: center;
}
.stat .num { font-size: 28px; font-weight: 700; line-height: 1.2; }
.stat .label { font-size: 12px; color: var(--text2); margin-top: 4px; }

/* Sources */
.sources { margin-bottom: 28px; }
.source-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.source-header .actions { display: flex; gap: 8px; }
.source {
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 14px 16px; margin-bottom: 8px; display: flex; align-items: center; gap: 14px;
    transition: border-color 0.15s;
}
.source:hover { border-color: var(--accent); }
.source .icon { font-size: 22px; width: 32px; text-align: center; }
.source .info { flex: 1; }
.source .name { font-size: 14px; font-weight: 500; }
.source .meta { font-size: 12px; color: var(--text2); margin-top: 2px; }
.source .count {
    background: var(--surface2); border-radius: 6px; padding: 2px 8px;
    font-size: 12px; color: var(--text2); min-width: 40px; text-align: center;
}
.source .count.has { color: var(--green); }
.source button.harvest-btn {
    background: var(--surface2); color: var(--text2); border: 1px solid var(--border);
    border-radius: 8px; padding: 6px 14px; cursor: pointer; font-size: 12px;
    transition: all 0.15s;
}
.source button.harvest-btn:hover { background: var(--accent); color: white; border-color: var(--accent); }
.source button.harvest-btn.running { background: var(--yellow); color: #000; border-color: var(--yellow); }

/* Action buttons */
.btn {
    background: var(--accent); color: white; border: none; border-radius: 8px;
    padding: 8px 16px; cursor: pointer; font-size: 13px; font-weight: 500;
    transition: background 0.15s;
}
.btn:hover { background: var(--accent2); }
.btn.secondary { background: var(--surface2); color: var(--text2); border: 1px solid var(--border); }
.btn.secondary:hover { background: var(--border); color: var(--text); }

/* Wiki */
.wiki { margin-bottom: 28px; }
.article-list { display: flex; flex-wrap: wrap; gap: 8px; }
.article-chip {
    background: var(--surface); border: 1px solid var(--border); border-radius: 8px;
    padding: 6px 12px; font-size: 13px; cursor: pointer; transition: all 0.15s;
}
.article-chip:hover { border-color: var(--accent); color: var(--accent); }
#article-view {
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 20px; margin-top: 12px; display: none; font-size: 14px;
    line-height: 1.7; max-height: 500px; overflow-y: auto;
}
#article-content h1, #article-content h2, #article-content h3 { color: var(--text); margin: 16px 0 8px; }
#article-content h1 { font-size: 18px; } #article-content h2 { font-size: 16px; text-transform: none; letter-spacing: 0; }
#article-content p { margin: 8px 0; }
#article-content strong { color: #fff; }
#article-content ul, #article-content ol { margin: 8px 0 8px 20px; }
#article-content li { margin: 4px 0; }
#article-content blockquote { border-left: 3px solid var(--accent); padding-left: 12px; margin: 8px 0; color: var(--text2); }
#article-content .wiki-link { color: var(--accent); cursor: pointer; text-decoration: underline; text-decoration-style: dotted; }
#article-content .wiki-link:hover { text-decoration-style: solid; }
#article-view .close {
    float: right; cursor: pointer; color: var(--text2); font-size: 18px;
}

/* Log */
.log {
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 14px; font-family: 'SF Mono', 'Menlo', monospace; font-size: 12px;
    color: var(--text2); max-height: 200px; overflow-y: auto; line-height: 1.8;
}
.log .entry { border-bottom: 1px solid var(--border); padding: 2px 0; }
.log .entry:last-child { border: none; }
.log .time { color: var(--text2); }
.log .ok { color: var(--green); }
.log .err { color: var(--red); }

/* Thinking shimmer animation */
.thinking { padding: 4px 0; }
.thinking-header {
    font-size: 13px; color: var(--accent); margin-bottom: 14px;
    display: flex; align-items: center; gap: 8px;
}
.thinking-dot {
    width: 8px; height: 8px; background: var(--accent); border-radius: 50%;
    display: inline-block; animation: pulse 1.2s ease-in-out infinite;
}
@keyframes pulse {
    0%, 100% { opacity: 1; transform: scale(1); }
    50% { opacity: 0.4; transform: scale(0.8); }
}
.shimmer-lines { display: flex; flex-direction: column; gap: 10px; }
.shimmer-line {
    height: 14px; border-radius: 6px;
    background: linear-gradient(90deg, var(--surface2) 25%, var(--border) 50%, var(--surface2) 75%);
    background-size: 200% 100%;
    animation: shimmer 1.5s ease-in-out infinite;
}
.shimmer-line:nth-child(2) { animation-delay: 0.1s; }
.shimmer-line:nth-child(3) { animation-delay: 0.2s; }
.shimmer-line:nth-child(4) { animation-delay: 0.3s; }
.shimmer-line:nth-child(5) { animation-delay: 0.4s; }
@keyframes shimmer {
    0% { background-position: 200% 0; }
    100% { background-position: -200% 0; }
}

/* Answer reveal */
.answer-reveal { opacity: 0; transform: translateY(6px); transition: opacity 0.5s ease, transform 0.5s ease; }
.answer-reveal.visible { opacity: 1; transform: translateY(0); }

/* Train terminal */
.train-section { margin-bottom: 28px; }

/* App store */
.appstore-section { margin-bottom: 28px; }
.app-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 8px; }
.app-card {
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 14px 16px; transition: border-color 0.15s; cursor: default;
}
.app-card:hover { border-color: var(--border); }
.app-card .app-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
.app-card .app-name { font-size: 14px; font-weight: 600; }
.app-card .app-status {
    font-size: 10px; padding: 2px 8px; border-radius: 10px;
    text-transform: uppercase; letter-spacing: 0.5px;
}
.app-card .app-status.critical { background: #7f1d1d; color: #fca5a5; }
.app-card .app-status.maintained { background: #14532d; color: #86efac; }
.app-card .app-status.active { background: #1e3a5f; color: #93c5fd; }
.app-card .app-status.dormant { background: var(--surface2); color: var(--text2); }
.app-card .app-status.frozen { background: var(--surface2); color: #666; }
.app-card .app-status.proposed { background: #422006; color: #fcd34d; }
.app-card .app-status.prototyped { background: #3b0764; color: #c4b5fd; }
.app-card .app-desc { font-size: 12px; color: var(--text2); line-height: 1.4; }
.app-card .app-meta { font-size: 11px; color: #555; margin-top: 6px; }
.app-group-label { font-size: 12px; color: var(--text2); margin: 12px 0 6px; text-transform: uppercase; letter-spacing: 0.5px; }
.train-terminal {
    background: #0c0c0c; border: 1px solid var(--border); border-radius: var(--radius);
    padding: 20px; margin-top: 12px; font-family: 'SF Mono', 'Menlo', 'Consolas', monospace;
    font-size: 13px; line-height: 1.8; overflow-x: auto;
}
.train-terminal pre {
    margin: 0; white-space: pre-wrap; word-break: break-all;
    font-family: inherit; font-size: inherit; line-height: inherit; color: inherit;
}
.train-terminal .g { color: var(--green); }
.train-terminal .w { color: #fff; }
.train-terminal .d { color: #555; }
.train-terminal .b { color: var(--accent); }
.train-terminal .y { color: var(--yellow); font-weight: 600; }
.train-terminal .gr { color: var(--green); font-weight: 600; }

@media (max-width: 600px) {
    body { padding: 12px; }
    .stats { grid-template-columns: repeat(2, 1fr); }
}
</style>
</head>
<body>

<h1>mxlm <span>My eXtension Language Model. A private knowledge wiki.</span></h1>

<div class="query-bar">
    <input type="text" id="query-input" placeholder="Ask your wiki anything..." onkeydown="if(event.key==='Enter')doQuery()">
    <button onclick="doQuery()">Ask</button>
</div>
<div class="pills">
    <div class="pill" onclick="askPill(this)">Where do I spend the most time?</div>
    <div class="pill" onclick="askPill(this)">Who should I follow up with?</div>
    <div class="pill" onclick="askPill(this)">What did I work on this week?</div>
    <div class="pill" onclick="askPill(this)">What ideas haven't I acted on yet?</div>
    <div class="pill" onclick="askPill(this)">What patterns keep showing up in my thinking?</div>
    <div class="pill" onclick="askPill(this)">Who do I talk to the most?</div>
    <div class="pill" onclick="askPill(this)">What are my open action items?</div>
    <div class="pill" onclick="askPill(this)">How has my thinking changed recently?</div>
    <div class="pill" onclick="askPill(this)">What should I read next?</div>
    <div class="pill" onclick="askPill(this)">What are the biggest decisions I'm facing?</div>
    <div class="pill" onclick="askPill(this)">Summarize my week</div>
    <div class="pill" onclick="askPill(this)">What do I know about privacy-first AI?</div>
</div>
<div id="query-answer"></div>

<div class="stats" id="stats"></div>

<div class="sources">
    <div class="source-header">
        <h2>Data Sources</h2>
        <div class="actions">
            <button class="btn secondary" onclick="doSync()">Sync All Local</button>
            <button class="btn secondary" onclick="doIngest()">Ingest data/</button>
            <button class="btn" onclick="doAbsorb()">Absorb → Wiki</button>
        </div>
    </div>
    <div id="sources"></div>
</div>

<div class="train-section">
    <div class="source-header">
        <h2>Fine-Tune Your Model</h2>
        <button class="btn" id="train-btn" onclick="doTrain()">Generate Training Data</button>
    </div>
    <div id="train-output" class="train-terminal" style="display:none"></div>
</div>

<div class="appstore-section">
    <div class="source-header">
        <h2>App Factory</h2>
        <div class="actions">
            <button class="btn secondary" onclick="doHealthCheck()">Health Check</button>
            <button class="btn" onclick="showProposeModal()">+ Propose App</button>
        </div>
    </div>
    <div id="app-store"></div>
    <div id="propose-modal" style="display:none">
        <div style="background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:16px;margin-top:8px">
            <input id="propose-name" placeholder="app-name" style="background:var(--surface2);border:1px solid var(--border);border-radius:8px;padding:8px 12px;color:var(--text);width:100%;margin-bottom:8px;font-family:inherit">
            <input id="propose-desc" placeholder="What does it do?" style="background:var(--surface2);border:1px solid var(--border);border-radius:8px;padding:8px 12px;color:var(--text);width:100%;margin-bottom:8px;font-family:inherit">
            <button class="btn" onclick="submitProposal()">Propose</button>
            <button class="btn secondary" onclick="hideProposeModal()">Cancel</button>
        </div>
    </div>
</div>

<div class="wiki">
    <h2>Wiki Articles</h2>
    <div class="article-list" id="articles"></div>
    <div id="article-view"><span class="close" onclick="closeArticle()">&times;</span><div id="article-content"></div></div>
</div>

<h2>Activity</h2>
<div class="log" id="log"></div>

<script>
const API = '';
let logEntries = [];

function log(msg, type = 'ok') {
    const time = new Date().toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'});
    logEntries.unshift({time, msg, type});
    if (logEntries.length > 50) logEntries = logEntries.slice(0, 50);
    renderLog();
}

function renderLog() {
    const el = document.getElementById('log');
    el.innerHTML = logEntries.map(e =>
        `<div class="entry"><span class="time">${e.time}</span> <span class="${e.type}">${e.msg}</span></div>`
    ).join('');
}

async function loadStatus() {
    const r = await fetch(API + '/api/status');
    const d = await r.json();
    document.getElementById('stats').innerHTML = `
        <div class="stat"><div class="num">${d.entries}</div><div class="label">Entries</div></div>
        <div class="stat"><div class="num">${d.articles}</div><div class="label">Articles</div></div>
        <div class="stat"><div class="num">${d.absorbed}/${d.entries}</div><div class="label">Absorbed</div></div>
        <div class="stat"><div class="num">${d.raw_files}</div><div class="label">Raw Files</div></div>
    `;
}

async function loadSources() {
    const r = await fetch(API + '/api/sources');
    const sources = await r.json();
    const el = document.getElementById('sources');
    el.innerHTML = sources.map(s => {
        const ago = s.last_harvest ? timeAgo(s.last_harvest) : 'never';
        const countClass = s.entry_count > 0 ? 'has' : '';
        const typeLabel = {local:'auto',api:'api',browser:'browser',export:'export'}[s.type]||'';
        return `<div class="source">
            <div class="icon">${s.icon}</div>
            <div class="info">
                <div class="name">${s.name}</div>
                <div class="meta">${typeLabel} · last: ${ago}</div>
            </div>
            <div class="count ${countClass}">${s.entry_count}</div>
            <button class="harvest-btn" id="btn-${s.id}" onclick="doHarvest('${s.id}', this)">Harvest</button>
        </div>`;
    }).join('');
}

async function loadWiki() {
    const r = await fetch(API + '/api/wiki');
    const articles = await r.json();
    const el = document.getElementById('articles');
    el.innerHTML = articles.map(a =>
        `<div class="article-chip" onclick="viewArticle('${a.path}')">${a.title}</div>`
    ).join('') || '<span style="color:var(--text2)">No articles yet. Harvest data, then absorb.</span>';
}

async function viewArticle(path) {
    const r = await fetch(API + '/api/wiki/' + path);
    const d = await r.json();
    const el = document.getElementById('article-view');
    document.getElementById('article-content').innerHTML = md(d.content);
    el.style.display = 'block';
}

function closeArticle() { document.getElementById('article-view').style.display = 'none'; }

async function doHarvest(source, btn) {
    btn.classList.add('running');
    btn.textContent = '...';
    log(`Harvesting ${source}...`);
    try {
        const r = await fetch(API + `/api/harvest/${source}`, {method:'POST'});
        const d = await r.json();
        if (d.ok) {
            log(`${source}: ${d.new_entries} new entries`, 'ok');
        } else {
            log(`${source}: ${d.error}`, 'err');
        }
    } catch(e) { log(`${source}: ${e.message}`, 'err'); }
    btn.classList.remove('running');
    btn.textContent = 'Harvest';
    refresh();
}

async function doSync() {
    log('Syncing all local sources...');
    const r = await fetch(API + '/api/sync', {method:'POST'});
    const d = await r.json();
    if (d.ok) log(`Sync: ${d.new_entries} new entries`, 'ok');
    else log(`Sync error: ${d.error}`, 'err');
    refresh();
}

async function doIngest() {
    log('Ingesting data/ files...');
    const r = await fetch(API + '/api/ingest', {method:'POST'});
    const d = await r.json();
    log(`Ingest: ${d.new_entries} new entries`, 'ok');
    refresh();
}

async function doAbsorb() {
    log('Absorbing entries into wiki (this takes a minute)...');
    const r = await fetch(API + '/api/absorb', {method:'POST'});
    const d = await r.json();
    if (d.ok) {
        log(`Absorbed ${d.absorbed} entries → ${d.articles} articles` +
            (d.remaining > 0 ? ` (${d.remaining} remaining)` : ''), 'ok');
    } else {
        log(`Absorb error: ${d.error}`, 'err');
    }
    refresh();
}

// Lightweight markdown → HTML renderer
function md(text) {
    if (!text) return '';
    let html = text
        // Escape HTML
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        // Headers
        .replace(/^### (.+)$/gm, '<h3>$1</h3>')
        .replace(/^## (.+)$/gm, '<h2>$1</h2>')
        .replace(/^# (.+)$/gm, '<h1>$1</h1>')
        // Bold and italic
        .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
        .replace(/\*(.+?)\*/g, '<em>$1</em>')
        // Inline code
        .replace(/`([^`]+)`/g, '<code>$1</code>')
        // Wiki links → styled spans
        .replace(/\[\[([^\]|]+?)(?:\|([^\]]+?))?\]\]/g, (_, target, label) =>
            `<span class="wiki-link" onclick="wikiJump('${target}')">${label || target}</span>`)
        // Blockquotes
        .replace(/^&gt; (.+)$/gm, '<blockquote>$1</blockquote>')
        // Unordered lists
        .replace(/^- \[x\] (.+)$/gm, '<li style="list-style:none">&#9745; $1</li>')
        .replace(/^- \[ \] (.+)$/gm, '<li style="list-style:none">&#9744; $1</li>')
        .replace(/^[*-] (.+)$/gm, '<li>$1</li>')
        // Ordered lists
        .replace(/^\d+\. (.+)$/gm, '<li>$1</li>')
        // Horizontal rules
        .replace(/^---$/gm, '<hr>')
        // Paragraphs (double newline)
        .replace(/\n\n/g, '</p><p>')
        // Single newlines within paragraphs
        .replace(/\n/g, '<br>');
    // Wrap consecutive <li> in <ul>
    html = html.replace(/((?:<li[^>]*>.*?<\/li>\s*<br>?\s*)+)/g, (m) =>
        '<ul>' + m.replace(/<br>/g, '') + '</ul>');
    // Strip YAML frontmatter
    html = html.replace(/^---[\s\S]*?---\s*(<br>|<\/p><p>)?/, '');
    return '<p>' + html + '</p>';
}

function wikiJump(target) {
    // Try to find and open this wiki article
    const chips = document.querySelectorAll('.article-chip');
    for (const c of chips) {
        if (c.textContent.toLowerCase().includes(target.toLowerCase())) {
            c.click();
            return;
        }
    }
}

function askPill(el) {
    document.getElementById('query-input').value = el.textContent;
    doQuery();
}

async function doQuery() {
    const input = document.getElementById('query-input');
    const q = input.value.trim();
    if (!q) return;
    const el = document.getElementById('query-answer');
    el.style.display = 'block';

    // Shimmer thinking state
    el.innerHTML = `<div class="thinking">
        <div class="thinking-header"><span class="thinking-dot"></span> Searching your wiki...</div>
        <div class="shimmer-lines">
            <div class="shimmer-line" style="width:90%"></div>
            <div class="shimmer-line" style="width:75%"></div>
            <div class="shimmer-line" style="width:85%"></div>
            <div class="shimmer-line" style="width:60%"></div>
            <div class="shimmer-line" style="width:70%"></div>
        </div>
    </div>`;

    // Progress stages
    const stages = [
        'Searching your wiki...',
        'Reading relevant articles...',
        'Connecting patterns...',
        'Synthesizing answer...'
    ];
    let stage = 0;
    const stageInterval = setInterval(() => {
        stage++;
        if (stage < stages.length) {
            const header = el.querySelector('.thinking-header');
            if (header) header.innerHTML = `<span class="thinking-dot"></span> ${stages[stage]}`;
        }
    }, 800);

    try {
        // Fire API request and minimum delay in parallel
        const startTime = Date.now();
        const minDelay = 3200; // Show shimmer for at least 3.2s (all 4 stages)
        const [r] = await Promise.all([
            fetch(API + '/api/query', {
                method: 'POST',
                headers: {'Content-Type':'application/json'},
                body: JSON.stringify({question: q})
            }),
            new Promise(r => setTimeout(r, minDelay))
        ]);
        const d = await r.json();
        clearInterval(stageInterval);

        // Fade out shimmer, then reveal answer
        const thinking = el.querySelector('.thinking');
        if (thinking) {
            thinking.style.transition = 'opacity 0.3s ease';
            thinking.style.opacity = '0';
        }
        await new Promise(r => setTimeout(r, 350));

        if (d.ok) {
            const rendered = md(d.answer);
            el.innerHTML = `<div class="answer-reveal">${rendered}</div>`;
            // Trigger reveal on next frame
            requestAnimationFrame(() => {
                requestAnimationFrame(() => {
                    el.querySelector('.answer-reveal').classList.add('visible');
                });
            });
        } else {
            el.innerHTML = `<p style="color:var(--red)">Error: ${d.error}</p>`;
        }
    } catch(e) {
        clearInterval(stageInterval);
        el.innerHTML = `<p style="color:var(--red)">Error: ${e.message}</p>`;
    }
}

function timeAgo(iso) {
    const diff = (Date.now() - new Date(iso)) / 1000;
    if (diff < 60) return 'just now';
    if (diff < 3600) return Math.floor(diff/60) + 'm ago';
    if (diff < 86400) return Math.floor(diff/3600) + 'h ago';
    return Math.floor(diff/86400) + 'd ago';
}

async function doTrain() {
    const btn = document.getElementById('train-btn');
    const output = document.getElementById('train-output');
    btn.textContent = 'Generating...';
    btn.disabled = true;
    output.style.display = 'block';
    output.innerHTML = '<pre id="train-pre"></pre>';

    const pre = document.getElementById('train-pre');
    const lines = [];

    function addLine(html) {
        lines.push(html);
        pre.innerHTML = lines.join('\n');
        output.scrollTop = output.scrollHeight;
    }

    function wait(ms) { return new Promise(r => setTimeout(r, ms)); }

    addLine('<span class="g">$</span> <span class="w">mxlm train</span>');
    await wait(300);
    addLine('<span class="d">Generating voice training data from entries...</span>');
    await wait(200);

    log('Generating training data...', 'ok');

    const r = await fetch(API + '/api/train', {method:'POST'});
    const d = await r.json();

    if (!d.ok) {
        addLine('<span style="color:var(--red)">Error: ' + d.error + '</span>');
        btn.textContent = 'Generate Training Data';
        btn.disabled = false;
        return;
    }

    addLine('<span class="b">  ' + d.voice + ' voice samples</span>');
    await wait(300);
    addLine('');
    addLine('<span class="d">Training data written to .mxlm/training</span>');
    await wait(200);
    addLine('<span class="b">  Train: ' + d.train + ' samples</span>');
    await wait(150);
    addLine('<span class="b">  Valid: ' + d.valid + ' samples</span>');
    await wait(300);
    addLine('');
    addLine('<span class="d">════════════════════════════════════════════════════</span>');
    await wait(200);
    addLine('<span class="y">  Training data ready: ' + d.total + ' samples</span>');
    await wait(150);
    addLine('<span class="b">    Voice:     ' + d.voice + '</span>');
    await wait(100);
    addLine('<span class="b">    Knowledge: ' + d.knowledge + '</span>');
    await wait(100);
    addLine('<span class="d">════════════════════════════════════════════════════</span>');
    await wait(400);
    addLine('');
    addLine('<span class="gr">Step 1 — Fine-tune the model weights:</span>');
    await wait(200);
    addLine('');

    const parts = d.finetune_cmd.split(' --');
    addLine('<span class="g">$</span> <span class="w">' + parts[0] + ' \\</span>');
    await wait(100);
    for (let i = 1; i < parts.length; i++) {
        const slash = i < parts.length - 1 ? ' \\' : '';
        addLine('<span class="w">    --' + parts[i] + slash + '</span>');
        await wait(80);
    }

    await wait(400);
    addLine('');
    addLine('<span class="gr">Step 2 — Serve with your personal adapter:</span>');
    await wait(200);
    addLine('');
    addLine('<span class="g">$</span> <span class="w">' + d.serve_cmd + '</span>');
    await wait(500);
    addLine('');
    addLine('<span class="d">The adapter is ~50-200MB. Model-specific but training data is portable.</span>');
    await wait(200);
    addLine('<span class="d">When a better model drops: mxlm train → re-run step 1. Same data, new weights.</span>');

    log('Training data: ' + d.total + ' samples (' + d.voice + ' voice, ' + d.knowledge + ' knowledge)', 'ok');
    btn.textContent = 'Generate Training Data';
    btn.disabled = false;
}

async function loadApps() {
    try {
        const r = await fetch(API + '/api/apps');
        const d = await r.json();
        const el = document.getElementById('app-store');
        if (!d.apps || d.apps.length === 0) {
            el.innerHTML = '<span style="color:var(--text2)">No apps in registry.</span>';
            return;
        }

        // Group by status
        const groups = {};
        const order = ['critical','maintained','active','proposed','prototyped','dormant','frozen'];
        d.apps.forEach(a => {
            const s = a.status || 'unknown';
            if (!groups[s]) groups[s] = [];
            groups[s].push(a);
        });

        let html = '';
        order.forEach(s => {
            if (!groups[s]) return;
            html += `<div class="app-group-label">${s} (${groups[s].length})</div>`;
            html += '<div class="app-grid">';
            groups[s].forEach(a => {
                const alias = a.alias ? ` <span style="color:var(--text2)">(${a.alias})</span>` : '';
                const meta = [a.stack, a.commits ? a.commits+'c' : ''].filter(Boolean).join(' · ');
                html += `<div class="app-card">
                    <div class="app-header">
                        <span class="app-name">${a.icon} ${a.name}${alias}</span>
                        <span class="app-status ${a.status}">${a.status}</span>
                    </div>
                    <div class="app-desc">${a.description || ''}</div>
                    ${meta ? '<div class="app-meta">' + meta + '</div>' : ''}
                </div>`;
            });
            html += '</div>';
        });

        el.innerHTML = html;
    } catch(e) {}
}

async function doHealthCheck() {
    log('Running health check...');
    const r = await fetch(API + '/api/apps/health', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'});
    const d = await r.json();
    if (d.issues && d.issues.length > 0) {
        d.issues.forEach(i => log(i.app + ': ' + i.msg, i.level === 'error' ? 'err' : 'ok'));
    } else {
        log('All apps healthy', 'ok');
    }
}

function showProposeModal() { document.getElementById('propose-modal').style.display = 'block'; }
function hideProposeModal() { document.getElementById('propose-modal').style.display = 'none'; }

async function submitProposal() {
    const name = document.getElementById('propose-name').value.trim();
    const desc = document.getElementById('propose-desc').value.trim();
    if (!name || !desc) return;
    await fetch(API + '/api/apps/propose', {
        method: 'POST',
        headers: {'Content-Type':'application/json'},
        body: JSON.stringify({name, description: desc})
    });
    hideProposeModal();
    document.getElementById('propose-name').value = '';
    document.getElementById('propose-desc').value = '';
    log('Proposed: ' + name, 'ok');
    loadApps();
}

function refresh() { loadStatus(); loadSources(); loadApps(); loadWiki(); }

// Init
refresh();
log('Dashboard loaded', 'ok');
</script>
</body>
</html>
"""
