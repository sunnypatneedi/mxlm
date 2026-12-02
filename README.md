# mxlm — My eXtension Language Model

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**A private knowledge wiki and personal app factory that runs entirely on your machine.**

mxlm harvests your personal data — messages, emails, bookmarks, browsing history, AI conversations, code — synthesizes it into a living Wikipedia about your life using a local LLM, and (optionally) fine-tunes a LoRA adapter so the model weights start to reflect your voice and reasoning.

Nothing ever leaves your machine. No cloud APIs. No data sharing. Just your Mac, an open-source model, and everything you've ever thought.

---

## Quick start

```bash
# 1. Install
pip install -e .

# 2. Start a local OpenAI-compatible server (pick one)
python -m mlx_vlm.server --model mlx-community/gemma-4-31b-it-4bit --port 8080
# or: vllm-mlx serve mlx-community/gemma-4-31b-it-4bit --port 8080
# or: ollama serve  (then pass --endpoint http://localhost:11434/v1)

# 3. Initialize mxlm in a directory you own
mkdir -p ~/my-wiki && cd ~/my-wiki
mxlm init

# 4. Try it with the demo dataset first
mxlm demo

# 5. Or bring your own data
cp -r /path/to/your/notes ./data/
mxlm ingest
mxlm absorb
mxlm query "what have I been thinking about this month?"
```

See the [ONE-PAGER](ONE-PAGER.md) for a denser architectural overview.

---

## Architecture

```
DATA SOURCES (10)          LOCAL LLM                     OUTPUT
iMessage, Gmail,           Any OpenAI-compatible         Wiki (markdown)
Chrome, Safari,            server — e.g. Gemma 4         LoRA adapter (your weights)
X bookmarks, Apple    →    via mlx_vlm on Apple     →    Dashboard (web UI)
Notes, GitHub,             Silicon, or Ollama,           MCP server (12 tools)
ChatGPT, Meta,             or vllm-mlx                   QMD search index
AI memories                                              4N1D project roadmaps
```

**Three processing layers:**

1. **Harvest** — Automated extraction from 10 data sources. Local SQLite readers for iMessage / Notes / Chrome / Safari. AppleScript browser automation for X.com and ChatGPT memory pages. Export parsers for Gmail / ChatGPT / Meta. API access for GitHub via `gh`.
2. **Synthesize** — The local LLM reads entries and generates cross-referenced wiki articles. QMD (BM25 + vector + LLM reranking) handles retrieval at scale. Incremental — only processes new data.
3. **Fine-tune** — Training data generated from your writing voice, knowledge Q&A pairs, and reasoning patterns. LoRA adapters are model-specific but the training data is portable. When a better model drops, re-run train → new adapter → same data.

---

## Key capabilities

| Capability | How |
|------------|-----|
| **16 CLI commands** | `harvest`, `ingest`, `absorb`, `query`, `train`, `sync`, `schedule`, `challenge`, `timeline`, `apps`, `graph`, `4n1d`, `ui`, `demo`, `status`, `init` |
| **10 data harvesters** | iMessage, Apple Notes, Chrome, Safari, Gmail, ChatGPT/Gemini/Grok, GitHub, X/Twitter, Facebook/Instagram, AI platform memories |
| **QMD hybrid search** | BM25 + vector embeddings + LLM reranking (optional, requires [qmd](https://github.com/tobi/qmd)). Scales to 10,000+ documents. |
| **App factory** | Track projects with lifecycle management (critical → maintained → active → dormant → frozen → proposed) |
| **4N1D roadmaps** | NOW/NEXT/NOT-YET/NEVER/DONE framework scaffolded across your projects |
| **Code knowledge graphs** | Optional [graphify](https://pypi.org/project/graphifyy/) integration — AST extraction, cross-project overlap detection |
| **Assumption challenger** | `mxlm challenge` runs recent entries against the wiki to surface contradictions and stale claims |
| **Knowledge timeline** | `mxlm timeline "<topic>"` — chronological tracking of how your thinking on a topic evolves |
| **MCP server** | 12 tools exposed via Model Context Protocol — any MCP client (Claude Code, Cursor, Codex) can natively query, ingest, and manage the wiki |
| **LoRA fine-tuning** | `mxlm train` prepares training data for [mlx_lm lora](https://github.com/ml-explore/mlx-examples). Adapter is disposable, training data is portable |
| **Web dashboard** | `mxlm ui` — one-click harvest, absorb, query. Quick-tap question pills. Train terminal. App factory view. |
| **Scheduled sync** | `mxlm schedule install` — launchd agent harvests all local sources hourly |

---

## Tech stack

- **Language**: Python 3.10+
- **LLM**: any model behind an OpenAI-compatible API (default: Gemma 4 31B via `mlx_vlm`)
- **Search**: optional — [QMD](https://github.com/tobi/qmd) for hybrid BM25 + vector + Leiden clustering
- **Code analysis**: optional — [graphify](https://pypi.org/project/graphifyy/) for tree-sitter AST extraction
- **Browser automation**: AppleScript (built in to macOS) and optionally Playwright
- **Fine-tuning**: optional — MLX LoRA via `mlx_lm`
- **Integration**: MCP (Model Context Protocol)

---

## Design principles

1. **Privacy is the architecture, not a feature.** Every component runs locally. The model comes to the data.
2. **Model-agnostic.** OpenAI-compatible API abstraction. Swap models without changing code. Training data is the durable asset, not the weights.
3. **Writer, not clerk.** The LLM synthesizes understanding — cross-references, patterns, connections — not just stores facts.
4. **Incremental by default.** Only process what's new. QMD indexes stay fresh. Delta harvesting on every sync.
5. **Your data, your code, your weights.** MIT licensed. No vendor lock-in.

---

## Privacy & data handling

mxlm is designed so that no personal data ever leaves your machine:

- **All harvesters are local.** iMessage/Notes/Chrome/Safari read directly from your Mac's SQLite databases. X/Twitter uses AppleScript injection into your existing Chrome session — no third-party API.
- **The LLM is local.** mxlm talks to `http://localhost:<port>/v1`. You pick the server and model.
- **State stays in `.mxlm/`.** Config, harvest metadata, training data, and any cached browser auth are all under a single directory that this repo's `.gitignore` excludes.
- **Wiki and entries are gitignored by default.** If you want to version-control your synthesized knowledge, create a separate private repo — don't commit it alongside the source.

**Before committing anything from your mxlm project to a public repository**, double-check:
- `.mxlm/`, `entries/`, `wiki/`, `data/` (minus the sample files), and `registry.yaml` are all excluded by the default `.gitignore`.
- `docs/graph/` and any `graphify-out/` directories are excluded (they contain absolute paths).
- Anything you manually added to the wiki doesn't contain data you don't want public.

---

## Contributing

Issues and PRs welcome. See the [docs/roadmap](docs/roadmap/) directory for the 4N1D framework mxlm uses on itself — new work should show up there first.

If you're adding a new harvester, follow the pattern in `src/mxlm/harvest/` (see `chrome.py` for a local-SQLite example or `x_twitter.py` for a browser-automation example).

---

## License

MIT — see [LICENSE](LICENSE).
