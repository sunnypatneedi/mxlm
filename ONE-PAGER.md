# mxlm — My eXtension Language Model

**A private knowledge wiki and personal app factory that runs entirely on your machine.**

---

## What It Does

mxlm harvests your personal data — messages, emails, bookmarks, browsing history, AI conversations, code — synthesizes it into a living Wikipedia about your life using a local LLM, and fine-tunes the model weights to become *you*.

Nothing ever leaves your machine. No cloud APIs. No data sharing. Just your Mac, an open-source model, and everything you've ever thought.

## Architecture

```
DATA SOURCES (10)           LOCAL LLM                    OUTPUT
iMessage, Gmail,            Gemma 4 31B on               Wiki (markdown)
Chrome, Safari,             Apple Silicon via MLX         LoRA adapter (your weights)
X bookmarks, Apple     →    OpenAI-compatible API    →   Dashboard (web UI)
Notes, GitHub, ChatGPT,     Model-agnostic: swap         MCP server (12 tools)
Facebook/IG, AI memories    without code changes         QMD search index
```

**Three processing layers:**

1. **Harvest** — Automated extraction from 10 data sources. Local SQLite readers for iMessage/Notes/Chrome/Safari. AppleScript browser automation for X.com. Export parsers for Gmail/ChatGPT/Meta. API access for GitHub.

2. **Synthesize** — Local LLM reads entries and generates cross-referenced wiki articles. QMD (BM25 + vector + LLM reranking) handles retrieval at scale. Incremental — only processes new data.

3. **Fine-tune** — Training data generated from your writing voice, knowledge Q&A pairs, and reasoning patterns. LoRA adapters are model-specific but training data is portable. When a better model drops, re-run train, new adapter, same data.

## Key Capabilities

| Capability | How |
|-----------|-----|
| **16 CLI commands** | harvest, ingest, absorb, query, train, sync, schedule, challenge, timeline, apps, graph, 4n1d, ui, demo, status, init |
| **10 data harvesters** | iMessage, Apple Notes, Chrome, Safari, Gmail, ChatGPT/Gemini/Grok, GitHub, X/Twitter, Facebook/Instagram, AI platform memories |
| **QMD hybrid search** | BM25 + vector embeddings + LLM reranking. Scales to 10,000+ documents. |
| **App Factory** | Project lifecycle management (critical → maintained → active → dormant → frozen → proposed) — register your own apps in `registry.yaml` |
| **4N1D roadmaps** | NOW/NEXT/NOT-YET/NEVER/DONE framework scaffolded into any project's `docs/roadmap/` |
| **Code knowledge graphs** | Optional Graphify AST extraction across your codebases. Cross-project overlap detection. |
| **Assumption challenger** | Adversarial review that runs recent entries against the wiki to surface contradictions and stale claims |
| **Knowledge timeline** | Chronological tracking of how your thinking on any topic evolves |
| **MCP server** | 12 tools exposed via Model Context Protocol — any AI agent can natively query, ingest, and manage the wiki |
| **LoRA fine-tuning** | Model weights encode your voice, reasoning, and judgment. Disposable adapter, portable training data. |
| **Web dashboard** | One-click harvest, absorb, query. Quick-tap question pills. Shimmer loading. Train terminal. App factory view. |
| **Scheduled sync** | launchd daemon harvests all local sources hourly. Secure staging with auto-deletion. |

## Tech Stack

- **Language**: Python 3.10+
- **LLM**: Any model via OpenAI-compatible API (currently Gemma 4 31B via mlx_vlm)
- **Search**: QMD (Tobi Lütke) — hybrid BM25 + vector + Leiden clustering
- **Code analysis**: Graphify — tree-sitter AST extraction, NetworkX graphs
- **Browser automation**: AppleScript JS injection into real Chrome (no detection)
- **Fine-tuning**: MLX LoRA via mlx_lm
- **Integration**: MCP (Model Context Protocol) for Claude Code / Cursor / Codex

## Design Principles

1. **Privacy is the architecture, not a feature.** Every component runs locally. The model comes to the data.
2. **Model-agnostic.** OpenAI-compatible API abstraction. Swap models without changing code. Training data is the durable asset, not the weights.
3. **Writer, not clerk.** The LLM synthesizes understanding — cross-references, patterns, connections — not just stores facts.
4. **Incremental by default.** Only process what's new. QMD indexes stay fresh. Delta harvesting on every sync.
5. **Your data, your code, your weights.** Open source. MIT license. No vendor lock-in.

## What ships in the box

| | |
|---|---|
| Data sources | 10 automated harvesters |
| MCP tools | 12 |
| CLI commands | 16 |
| App lifecycle states | 5 |
| 4N1D roadmap files | NOW / NEXT / NOT-YET / NEVER / DONE |
| Cloud dependency | Zero |

The demo project (`mxlm demo`) populates a fictional wiki with 2,733 entries
and 14 cross-referenced articles so you can see what a fully-loaded mxlm
looks like before pointing it at your own data.
