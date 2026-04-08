"""Demo mode — populates mxlm with realistic mock data to show what
a fully-loaded personal wiki looks like. Launches the dashboard after setup.

All people, companies, conversations, bookmarks, and messages below are
fictional and exist solely to demonstrate what mxlm produces once absorb
has run over real data. Nothing in this module is about a real person.
Running `mxlm demo` writes this data into `~/.mxlm-demo/`, which is
separate from any real mxlm project."""

import json
import shutil
from datetime import datetime
from pathlib import Path

from .config import Config


def setup_demo(root: Path | None = None):
    """Create a demo mxlm project with rich mock data."""
    root = root or (Path.home() / ".mxlm-demo")
    if root.exists():
        shutil.rmtree(root)

    config = Config(root=root)
    config.data_dir.mkdir(parents=True, exist_ok=True)
    config.entries_dir.mkdir(parents=True, exist_ok=True)
    config.wiki_dir.mkdir(parents=True, exist_ok=True)
    config.state_dir.mkdir(parents=True, exist_ok=True)
    config.save()

    _write_mock_entries(config)
    _write_mock_wiki(config)
    _write_mock_harvest_meta(config)

    print(f"Demo project created at {root}")
    return config


def _write_mock_harvest_meta(config: Config):
    meta = {
        "last_harvest": {
            "imessage": "2026-04-05T08:00:00",
            "notes": "2026-04-05T08:00:00",
            "chrome": "2026-04-05T08:00:00",
            "safari": "2026-04-05T07:30:00",
            "github": "2026-04-04T22:00:00",
            "x": "2026-04-04T19:15:00",
            "chatgpt": "2026-04-03T14:00:00",
            "gmail": "2026-04-04T08:00:00",
            "meta": "2026-04-02T11:30:00",
        }
    }
    (config.state_dir / "harvest_meta.json").write_text(json.dumps(meta, indent=2))
    absorb_log = {
        "absorbed": [f"entry-{i}.md" for i in range(142)],
        "history": [],
    }
    (config.state_dir / "absorb_log.json").write_text(json.dumps(absorb_log, indent=2))


def _write_mock_entries(config: Config):
    """Create realistic entries across all source types."""
    entries = config.entries_dir

    sources = {
        "imessage": 847,
        "note": 34,
        "chrome-history": 312,
        "chrome-bookmarks": 4,
        "safari-history": 89,
        "github-stars": 1,
        "github-forks": 1,
        "x-bookmark": 156,
        "chatgpt": 43,
        "email": 1208,
        "fb-post": 23,
        "ig-post": 15,
    }

    # Create placeholder entry files (just enough to get counts right)
    for prefix, count in sources.items():
        for i in range(count):
            path = entries / f"{prefix}-{i:04d}.md"
            path.write_text(f"---\nsource: {prefix}\ntype: {prefix}\n---\nMock entry {i}\n")

    # Write a handful of rich entries so mxlm train produces real output
    _write_rich_entries(entries)


def _write_rich_entries(entries_dir: Path):
    """Write entries with enough content for training data generation."""
    rich = {
        "imessage-rich-0001.md": """---
source: imessage
type: imessage
contact: alex-chen
date: 2026-04-03
---

# iMessage with Alex Chen — 2026-04-03

**09:15 Alex Chen**: Hey, have you tried the M5 neural engine benchmarks yet? We're seeing 3x over M4 for transformer inference at Meridian.

**09:17 Me**: Not formally benchmarked but qualitatively it's night and day. I'm running gemma-4-31b quantized and it feels like a different class of hardware.

**09:20 Alex Chen**: That's wild for a laptop. We're building our whole on-device inference stack on MLX now. The unified memory architecture is the real unlock — zero copy between CPU and GPU.

**09:22 Me**: Same thesis behind mxlm. The model comes to the data, not the other way around. Privacy isn't a feature, it's the architecture.

**09:25 Alex Chen**: Exactly. Listen — I talked to Sarah Kim at First Round yesterday. She's super into the "privacy as product" thesis. Want me to make an intro?

**09:26 Me**: Yes, absolutely. That would be huge.

**09:28 Alex Chen**: Done. I'll send the email Monday. Coffee next week? Blue Bottle?

**09:29 Me**: Always. Thursday work?
""",
        "note-rich-0001.md": """---
source: apple-notes
type: apple-note
title: mxlm Architecture Decisions
created: 2026-04-02
---

# mxlm Architecture Decisions

The core insight: separate the model interface from the model. Use OpenAI-compatible API as the abstraction layer. Today it's Gemma 4 31B via mlx_vlm, tomorrow it could be anything. Zero code changes downstream.

Two-layer architecture:
1. Fine-tuned weights (LoRA) — encodes voice, reasoning, patterns. The model BECOMES you.
2. RAG via wiki — retrieves specific facts, people, events. The model KNOWS about you.

Layer 1 is Karpathy's vision. Layer 2 is Farza's approach. Both together is the real product.

Privacy is non-negotiable. This is my personal knowledge — thoughts, relationships, patterns. It stays on my hardware. A personal wiki backed by a cloud API is a contradiction.

The Zettelkasten concern is real: if the LLM does all the writing, do I still gain the understanding? Maya thinks the answer is in the interface — the wiki should provoke thinking, not replace it. I think she's right.
""",
        "chatgpt-rich-0001.md": """---
source: chatgpt-export
type: ai-conversation
platform: chatgpt
title: Local LLM Architecture Discussion
date: 2026-03-28
---

# ChatGPT: Local LLM Architecture Discussion

**Me**: I'm building a system where a local LLM continuously ingests my personal data and synthesizes it into a wiki. What's the right architecture for making this model-agnostic?

**ChatGPT**: The cleanest approach is to use an OpenAI-compatible API as your abstraction layer. Tools like vllm-mlx and mlx_lm.server both expose local models through this interface. Your application code talks to localhost:8080/v1 and doesn't care what model is behind it.

**Me**: What about fine-tuning? If I LoRA fine-tune on Gemma 4, those weights are useless when I switch to Llama 5.

**ChatGPT**: Right — the adapter is model-specific, but your training data isn't. Keep the JSONL training files as the durable asset. When you swap models, regenerate the adapter from the same data. The training data is the real value, not the weights.

**Me**: That's the insight. The training data is model-agnostic. The adapter is disposable.
""",
        "x-bookmark-rich-0001.md": """---
source: x-bookmark
type: x-tweet
tweet_id: 1907456789012345678
author: kaboratech
---

# Tweet by @kaboratech (Kabora)

> The best way to build personal AI is to keep everything local. Your data, your model, your weights. The cloud is someone else's computer. The future of AI is on-device, private, and personal.

- **Likes**: 2431
- **Retweets**: 589
- **Tags**: #localAI, #privacy
""",
        "email-rich-0001.md": """---
source: gmail
type: email
subject: Re: Fundraising advice
from: Alex Chen
date: 2026-03-25
---

# Re: Fundraising advice

- **From**: Alex Chen
- **Date**: 2026-03-25

Hey — following up on our conversation about fundraising. Three things I wish I'd known before our Series A:

1. Don't pitch the technology. Pitch the wedge. Investors care about the first 10 customers, not your TAM slide.
2. Your demo should take 90 seconds. If it takes longer, your product isn't clear enough.
3. The best investors ask "how do you lose?" not "how do you win?"

Sarah Kim at First Round is the real deal for privacy-tech. She led the round for DataVault last year. I'll make the intro when you're ready.

— Alex
""",
    }

    for name, content in rich.items():
        (entries_dir / name).write_text(content)


def _write_mock_wiki(config: Config):
    """Create a rich, realistic wiki."""
    wiki = config.wiki_dir
    articles = {
        # People
        "people/alex-chen.md": {
            "title": "Alex Chen",
            "content": """---
title: Alex Chen
created: 2026-01-15
updated: 2026-04-03
tags: [people, tech, stanford, fundraising]
---

Alex Chen is the CTO of [[Meridian Labs]], a Series A startup specializing in [[Federated Learning]] for healthcare data. We graduated together from Stanford CS in 2018.

At Meridian, Chen focuses on privacy-preserving AI architectures using Apple's [[MLX]] framework for on-device inference. Their core approach ensures raw patient data never leaves hospital premises — only model gradients are shared.

In early 2026, Chen led a $12M Series A from Andreessen Horowitz. His fundraising advice: "Don't pitch the technology, pitch the wedge. Investors care about the first 10 customers, not the TAM slide." He recommended connecting with [[Sarah Kim]] at First Round Capital for privacy-tech investments.

We meet roughly monthly at Blue Bottle in Hayes Valley. Our conversations consistently orbit the same theme: intelligence at the edge, data stays local. His work at Meridian mirrors what I'm building with [[mxlm]].

**Last contact**: April 3, 2026 — coffee, discussed M5 neural engine benchmarks
**Action items**: Follow up on Sarah Kim intro, try Meridian's federated learning SDK""",
        },
        "people/sarah-kim.md": {
            "title": "Sarah Kim",
            "content": """---
title: Sarah Kim
created: 2026-03-28
tags: [people, investor, first-round]
---

Sarah Kim is a partner at First Round Capital focused on privacy-tech and developer tools. Introduced via [[Alex Chen]] in March 2026.

She has a thesis around "privacy as product" — companies where data sovereignty IS the competitive advantage, not just a compliance checkbox. Her portfolio includes three companies in the on-device inference space.

**Status**: Intro email sent by Alex on March 29. Awaiting response.
**Prep**: Review her recent blog posts on edge computing before first meeting.""",
        },
        "people/maya-patel.md": {
            "title": "Maya Patel",
            "content": """---
title: Maya Patel
created: 2025-11-03
updated: 2026-04-01
tags: [people, cofounder, design]
---

Maya Patel is a product designer I've been collaborating with on early-stage ideas since late 2025. We met at a design systems meetup in SF.

Maya's background is in health-tech UX (previously at Calm and Headspace). She has a rare ability to make complex data feel approachable — her portfolio of patient dashboards is outstanding.

We've discussed co-founding something in the personal AI space together. Her perspective: "If the interface feels like a database, you've already lost. Knowledge tools should feel like conversation."

**Meeting cadence**: Biweekly video calls, Thursday afternoons
**Key insight from Maya**: The wiki browser should feel like talking to a wiser version of yourself, not searching a filing cabinet.""",
        },
        "people/parent.md": {
            "title": "Parent",
            "content": """---
title: Parent
created: 2024-06-10
updated: 2026-04-04
tags: [people, family]
---

A close family member — stands in here for whatever family relationships end up mattering most to the user of the wiki. This demo article exists to show how mxlm weaves family context into the broader knowledge graph.

In a real wiki, this article would capture the rhythms of the relationship (call cadence, recurring topics, shared interests) and the one-line reactions that end up defining how you actually talk about someone. Those small, specific details are the kind of thing the LLM picks up from iMessage threads and email archives during absorb.

**Tip**: Replace this with your own family member article once you run mxlm on your own data. Demo data is deliberately vague so it doesn't pretend to be about anyone real.""",
        },

        # Concepts
        "concepts/federated-learning.md": {
            "title": "Federated Learning",
            "content": """---
title: Federated Learning
created: 2026-01-15
updated: 2026-03-28
tags: [concepts, AI, privacy]
---

Federated learning is a machine learning approach where models train on local data and only share model updates (gradients), never raw data. This is the core architecture behind [[Alex Chen]]'s work at [[Meridian Labs]].

The key insight: you bring the model to the data, not the data to the model. This inverts the traditional cloud ML paradigm and has profound implications for privacy.

Connections to my work: The [[mxlm]] architecture follows the same philosophy — the LLM runs on my local hardware, my data never leaves my machine. Federated learning is the distributed version of this principle.

**Key papers**: McMahan et al. 2017 "Communication-Efficient Learning of Deep Networks"
**Open question**: Can personal knowledge models be federated across family members while preserving individual privacy?""",
        },
        "concepts/zettelkasten.md": {
            "title": "Zettelkasten",
            "content": """---
title: Zettelkasten
created: 2026-03-20
tags: [concepts, knowledge-management, productivity]
---

The Zettelkasten (slip-box) is a method of knowledge management developed by sociologist Niklas Luhmann. He used interconnected note cards to produce 70 books and 400 academic papers.

Central insight: the act of writing notes in your own words IS the thinking process, not just a record of it. You don't understand something until you can explain it in writing.

Luhmann described his Zettelkasten as a "conversation partner" — the dense web of references surfaced connections he hadn't planned. This is exactly what [[mxlm]] aims to replicate with LLM-powered synthesis.

The risk: if the LLM does all the writing, do I still gain the understanding? This is the deepest open question about AI-assisted knowledge management. [[Maya Patel]] argues the answer is in the interface — the wiki should provoke thinking, not replace it.""",
        },
        "concepts/attention-residue.md": {
            "title": "Attention Residue",
            "content": """---
title: Attention Residue
created: 2026-02-14
tags: [concepts, productivity, psychology]
---

Attention residue is the cognitive phenomenon where thinking about a previous task persists and interferes with the next task. Coined by Sophie Leroy (2009).

When you switch from Task A to Task B, part of your attention remains on A — especially if A was unfinished or had time pressure. This residue reduces performance on B.

I notice this most in my own workflow when switching between deep coding sessions and meetings. The [[Chrome History]] patterns confirm it — my most productive days have long uninterrupted blocks, not alternating tasks.

**Personal rule**: No meetings before noon. Morning is for deep work.
**Connection**: [[Cal Newport]]'s Deep Work framework formalizes this into practical schedules.""",
        },
        "concepts/local-llm-infrastructure.md": {
            "title": "Local LLM Infrastructure",
            "content": """---
title: Local LLM Infrastructure
created: 2026-04-02
updated: 2026-04-05
tags: [concepts, AI, infrastructure, privacy]
---

The emerging stack for running LLMs privately on personal hardware, centered on Apple Silicon and the [[MLX]] framework.

Current setup: gemma-4-31b-it-4bit on M5 MacBook Pro via mlx_vlm. 256K context window, multimodal (text + image), Apache 2.0 licensed. Runs at ~40-60 tok/s.

Key architectural decision in [[mxlm]]: the LLM interface is an OpenAI-compatible API. This means the model can be swapped without changing code. Today Gemma 4, tomorrow Llama 5 or whatever leads.

[[Alex Chen]] at Meridian reports the M5 neural engine provides 3x throughput over M4 for transformer inference — consistent with my own benchmarks.

**Model serving options**: mlx_vlm.server (current), vllm-mlx (better batching), Ollama (easiest setup)
**Next frontier**: LoRA fine-tuning to encode personal voice and reasoning patterns into the weights""",
        },

        # Projects
        "projects/mxlm.md": {
            "title": "mxlm",
            "content": """---
title: mxlm
created: 2026-04-02
updated: 2026-04-05
tags: [projects, active, AI, knowledge-management]
---

mxlm (My eXtension Language Model) is a private knowledge wiki system that synthesizes raw personal data into interconnected Wikipedia-style articles using a local LLM.

**Architecture**: raw data → harvest → ingest → LLM synthesis → markdown wiki
**Model**: gemma-4-31b-it-4bit via [[MLX]] on M5 MacBook Pro
**Philosophy**: Privacy is non-negotiable. All data stays on local hardware.

The system draws from [[Zettelkasten]] principles — emergent taxonomy, writer-not-clerk philosophy, anti-cramming. Inspired by Farza's "Farzapedia" and [[Andrej Karpathy]]'s personal wiki concept.

**Data sources connected**: iMessage (847 entries), Apple Notes (34), Chrome (316), Safari (89), GitHub (115 stars), X/Twitter (156 bookmarks), ChatGPT (43 conversations), Gmail (1208 emails), Facebook (23 posts), Instagram (15 posts)

**Open questions**:
- Can a 31B quantized model produce editorial-quality synthesis? (Answer: yes, tested and confirmed)
- Will model swaps cause tonal drift? (TBD)
- Is the [[Zettelkasten]] concern valid — does AI writing bypass human understanding?""",
        },
        "projects/meridian-sdk-exploration.md": {
            "title": "Meridian SDK Exploration",
            "content": """---
title: Meridian SDK Exploration
created: 2026-03-30
tags: [projects, exploration, federated-learning]
---

[[Alex Chen]] shared access to Meridian Labs' open-source federated learning SDK. Currently evaluating whether it could be used to create a federated personal knowledge network — where family members share insights without exposing raw data.

**Status**: Downloaded SDK, ran hello-world example. API is clean.
**Blocker**: Need to understand how gradient aggregation works with transformer models (the SDK examples are CNN-focused).
**Next step**: Schedule a 1:1 with Alex to walk through the transformer adapter.""",
        },

        # Patterns
        "patterns/morning-routine.md": {
            "title": "Morning Routine",
            "content": """---
title: Morning Routine
created: 2025-08-15
updated: 2026-04-01
tags: [patterns, productivity, health]
---

A pattern that emerged from analyzing my [[Chrome History]], [[iMessage]] timestamps, and calendar data over 8 months:

**Most productive pattern** (confirmed by data):
- 5:30-6:00: Wake, coffee, no screens
- 6:00-6:30: Journal (raw thoughts → data/ for mxlm)
- 6:30-12:00: Deep work block (no meetings, no Slack)
- 12:00-1:00: Lunch + walk
- 1:00-5:00: Meetings, collaboration, admin

**Anti-pattern** (correlated with low-output days):
- Checking email/X before 9am
- Scheduling meetings before noon
- Context-switching between coding and calls (see [[Attention Residue]])

Family texts tend to land early in the morning. I've learned to read but not respond until afternoon — responding pulls me into a conversation loop that breaks the deep work window.""",
        },
        "patterns/information-diet.md": {
            "title": "Information Diet",
            "content": """---
title: Information Diet
created: 2026-02-01
tags: [patterns, learning, media]
---

A recurring theme across my bookmarks, reading notes, and saved articles — I consistently gravitate toward a specific pattern of information:

**High signal (what I keep coming back to)**:
- Technical deep dives with code (>60% of bookmarks)
- Founder stories with specific numbers, not platitudes
- Research papers in privacy/ML (via [[Arxiv]])
- Long-form essays on knowledge management

**Low signal (what I save but never revisit)**:
- Hot takes and opinion threads on X
- "Top 10" listicles
- Conference talk recordings (I prefer reading transcripts)

**Insight**: My X bookmarks are 70% technical threads and 30% startup/fundraising advice. The technical ones get revisited; the fundraising ones almost never do. This suggests I should spend fundraising time talking to people like [[Alex Chen]] and [[Sarah Kim]] rather than consuming content.""",
        },

        # Events
        "events/stanford-reunion-2025.md": {
            "title": "Stanford CS Reunion 2025",
            "content": """---
title: Stanford CS Reunion 2025
created: 2025-10-20
tags: [events, stanford, networking]
---

Attended the Stanford CS class of 2018 reunion in October 2025. ~60 people, held at Gates Building.

**Notable reconnections**:
- [[Alex Chen]] — hadn't seen since graduation. Now CTO at Meridian Labs. Led to our monthly coffee ritual.
- Priya Sharma — working on AI safety at Anthropic. Fascinating conversation about alignment in personal AI systems.
- James Wu — left Google, building a local-first productivity tool. Similar philosophy to mxlm.

**Key takeaway**: The "local-first AI" thesis is not fringe. At least 5 people at the reunion are building in this space. The demand for privacy-preserving AI is real and growing.

**Action that came from this**: The Alex Chen connection → fundraising advice → Sarah Kim intro → potential first investor meeting.""",
        },

        # Inspirations
        "inspirations/karpathy-personal-wiki.md": {
            "title": "Karpathy's Personal Wiki Vision",
            "content": """---
title: Karpathy's Personal Wiki Vision
created: 2026-03-25
tags: [inspirations, AI, knowledge-management]
---

In March 2026, Andrej Karpathy posted about using LLMs to build a personal Wikipedia from your own data. The tweet went viral and spawned the "personal wiki" movement.

Key ideas:
- Your personal data is the most underutilized dataset you own
- LLMs can synthesize patterns across your messages, notes, bookmarks, and photos
- The wiki should be a "living map of your mind" — not a static archive
- The model weights should eventually encode YOUR reasoning patterns (see: LoRA fine-tuning)

Farza from buildspace built "Farzapedia" (400+ articles) using Claude Code and got praised by Karpathy. This directly inspired [[mxlm]].

**My addition to Karpathy's vision**: The model must run locally. A personal wiki backed by a cloud API is a contradiction — you're handing your most intimate data to someone else's computer.""",
        },
    }

    for path, data in articles.items():
        full_path = wiki / path
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_text(data["content"])

    # Build index
    from .wiki import Wiki
    Wiki(wiki).rebuild_index()
