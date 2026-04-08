"""Generate training data from wiki + entries and fine-tune LoRA adapter.

Two-layer philosophy:
  - Layer 1 (this): Fine-tune weights to learn voice, reasoning, patterns
  - Layer 2 (absorb/query): RAG for specific facts, people, events

Training data types:
  - Voice: raw writing → completion pairs (teaches style/tone)
  - Knowledge: wiki articles → Q&A pairs (teaches understanding)
  - Reasoning: entries with decisions → chain-of-thought (teaches thinking)
"""

import json
from datetime import datetime
from pathlib import Path

from .config import Config
from .llm import LLM
from .wiki import Wiki


# --- Training data generation ---

QA_SYSTEM = (
    "You generate training data for fine-tuning a personal knowledge model. "
    "Given a wiki article about someone's life, generate 3-5 natural question/answer pairs. "
    "Questions should be things someone might ask this person. "
    "Answers should be in first person, using the person's actual voice and knowledge."
)

QA_PROMPT = """\
Generate training pairs from this wiki article.

Article ({path}):
{content}

Return ONLY valid JSON — a list of objects with "question" and "answer" fields.
Answers should be first-person, conversational, and reflect genuine understanding.
Do not invent facts not present in the article.

Example format:
[
  {{"question": "What's your take on X?", "answer": "I think..."}},
  {{"question": "Tell me about Y", "answer": "Y is something I..."}}
]"""


def generate_voice_data(entries_dir: Path) -> list[dict]:
    """Convert raw entries into completion-style training data.

    No LLM needed — just formats your writing as training examples.
    """
    samples = []
    if not entries_dir.exists():
        return samples

    for entry in sorted(entries_dir.glob("*.md")):
        content = entry.read_text()
        # Strip frontmatter
        if content.startswith("---"):
            end = content.find("---", 3)
            if end != -1:
                content = content[end + 3 :].strip()

        if len(content) < 100:
            continue

        # Format as chat completion training data
        samples.append(
            {
                "messages": [
                    {
                        "role": "system",
                        "content": "You are writing in your personal voice. Be authentic and specific.",
                    },
                    {
                        "role": "user",
                        "content": "Continue writing your thoughts.",
                    },
                    {"role": "assistant", "content": content},
                ]
            }
        )

    return samples


def generate_knowledge_data(wiki: Wiki, llm: LLM) -> list[dict]:
    """Convert wiki articles into Q&A training pairs using LLM.

    This teaches the model your understanding of topics.
    """
    samples = []
    articles = wiki.read_all_articles()

    for path, content in articles.items():
        if len(content) < 200:
            continue

        prompt = QA_PROMPT.format(path=path, content=content)

        try:
            response = llm.generate(prompt, system=QA_SYSTEM, max_tokens=2048)
            # Extract JSON from response
            start = response.find("[")
            end = response.rfind("]") + 1
            if start >= 0 and end > start:
                pairs = json.loads(response[start:end])
                for pair in pairs:
                    if "question" in pair and "answer" in pair:
                        samples.append(
                            {
                                "messages": [
                                    {"role": "user", "content": pair["question"]},
                                    {"role": "assistant", "content": pair["answer"]},
                                ]
                            }
                        )
        except (json.JSONDecodeError, Exception) as e:
            print(f"  Skipping {path}: {e}")

    return samples


def prepare_training_data(
    config: Config, llm: LLM | None = None, verbose: bool = False
) -> Path:
    """Generate all training data and write to JSONL files.

    Returns the path to the training data directory.
    """
    train_dir = config.state_dir / "training"
    train_dir.mkdir(parents=True, exist_ok=True)

    all_samples: list[dict] = []

    # Voice data (no LLM needed)
    if verbose:
        print("Generating voice training data from entries...")
    voice = generate_voice_data(config.entries_dir)
    if verbose:
        print(f"  {len(voice)} voice samples")
    all_samples.extend(voice)

    # Knowledge data (needs LLM)
    if llm:
        wiki = Wiki(config.wiki_dir)
        if verbose:
            print("Generating knowledge Q&A pairs from wiki...")
        knowledge = generate_knowledge_data(wiki, llm)
        if verbose:
            print(f"  {len(knowledge)} knowledge samples")
        all_samples.extend(knowledge)

    if not all_samples:
        print("No training data generated.")
        return train_dir

    # Shuffle deterministically
    import random

    random.seed(42)
    random.shuffle(all_samples)

    # Split 90/10 train/valid
    split = max(1, int(len(all_samples) * 0.9))
    train = all_samples[:split]
    valid = all_samples[split:]

    # Write JSONL
    train_file = train_dir / "train.jsonl"
    valid_file = train_dir / "valid.jsonl"

    for path, data in [(train_file, train), (valid_file, valid)]:
        with open(path, "w") as f:
            for sample in data:
                f.write(json.dumps(sample) + "\n")

    # Write metadata
    meta = {
        "generated": datetime.now().isoformat(),
        "total_samples": len(all_samples),
        "train_samples": len(train),
        "valid_samples": len(valid),
        "voice_samples": len(voice),
        "knowledge_samples": len(all_samples) - len(voice),
    }
    with open(train_dir / "meta.json", "w") as f:
        json.dump(meta, f, indent=2)

    if verbose:
        print(f"\nTraining data written to {train_dir}")
        print(f"  Train: {len(train)} samples")
        print(f"  Valid: {len(valid)} samples")

    return train_dir


def get_train_command(config: Config) -> str:
    """Return the mlx_lm LoRA training command."""
    train_dir = config.state_dir / "training"
    adapter_dir = config.state_dir / "adapters"

    return (
        f"python -m mlx_lm lora "
        f"--model {config.model} "
        f"--train "
        f"--data {train_dir} "
        f"--adapter-path {adapter_dir} "
        f"--iters 600 "
        f"--learning-rate 1e-5 "
        f"--batch-size 1 "
        f"--num-layers 8 "
        f"--steps-per-eval 50 "
        f"--save-every 100"
    )


def get_serve_command(config: Config) -> str:
    """Return the server command with LoRA adapter loaded."""
    adapter_dir = config.state_dir / "adapters"

    return (
        f"python -m mlx_vlm.server "
        f"--model {config.model} "
        f"--adapter-path {adapter_dir} "
        f"--port 8080"
    )
