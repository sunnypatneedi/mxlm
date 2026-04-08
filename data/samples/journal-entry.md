<!--
Fictional sample entry shipped with mxlm for demos and tests.
All people, companies, and conversations below are invented. Delete this file
when you start using mxlm on your own data.
-->

# April 2, 2026 — Building my knowledge system

Today I spent the afternoon researching personal knowledge management systems. The idea started from seeing Karpathy's tweet about using LLMs to build a personal Wikipedia from your own data. Farza from buildspace built one called "Farzapedia" using Claude Code and got praised by Karpathy himself.

What excites me most is running this entirely locally. No cloud APIs, no data leaving my machine. I'm already running gemma-4-31b-it-4bit on my M5 MacBook Pro through MLX. The model is surprisingly capable for a quantized local model — 256K context window, multimodal (can process images too), and Apache 2.0 licensed.

The key insight I had: the LLM interface should be an OpenAI-compatible API. This means I can swap models without changing any code. Today it's Gemma 4, tomorrow it could be Llama 5 or whatever open-source model leads the pack. The abstraction layer is what makes this future-proof.

I'm calling the project "mxlm" — a nod to MLX (Apple's ML framework) and the LLM that powers it. The architecture has clear layers: raw data → ingestion → LLM synthesis → wiki output. Everything stored as plain markdown files, versioned with git.

Privacy is non-negotiable. This is my personal knowledge — thoughts, relationships, patterns, learnings. It stays on my hardware.
