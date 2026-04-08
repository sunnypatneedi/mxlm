"""Absorb entries into wiki articles using LLM synthesis."""
from pathlib import Path
from datetime import datetime
import json
import re

from .llm import LLM
from .wiki import Wiki

SYSTEM_PROMPT = (
    "You are a writer compiling a personal knowledge wiki from someone's personal data. "
    "You are a thoughtful biographer mapping one entire human mind — not a filing clerk.\n\n"
    "Writing style:\n"
    "- Wikipedia-like neutral tone\n"
    "- Rich, specific details over vague summaries\n"
    "- Use [[Wiki Links]] to connect related articles\n"
    "- No AI editorial voice (no 'interestingly', 'notably', 'it is worth mentioning')\n"
    "- First person for thoughts/feelings, factual tone for events and facts"
)

PLAN_PROMPT = """\
Here is the current state of the wiki:

## Wiki Index
{index}

## Existing Articles (previews)
{articles_summary}

---

## New Entry to Absorb

{entry_content}

---

Analyze this entry and decide what wiki articles to create or update.

Rules:
- Every meaningful piece of information must be captured
- Only CREATE a new article if there is enough material for 3+ rich paragraphs
- UPDATE existing articles when the entry adds relevant information
- Categories: people/, concepts/, projects/, events/, patterns/, places/
- Look for connections and patterns, not just facts

Respond with EXACTLY this format, one action per line:
CREATE <folder/filename.md> | <description of what the article covers>
UPDATE <folder/filename.md> | <what new information to weave in>
SKIP | <reason if nothing meaningful>

Use lowercase-kebab-case for filenames."""

CREATE_PROMPT = """\
Write a new wiki article.

Article path: {path}
Focus: {description}

Source material:
{entry_content}

{context}

Requirements:
- Start with YAML frontmatter: title, created (today's date), tags (list)
- Write 3+ substantive paragraphs minimum
- Use [[Wiki Links]] for related concepts, people, projects
- Include specific details, quotes, dates from the source
- No AI filler phrases
- Write as a biographer, not a summarizer"""

UPDATE_PROMPT = """\
Update this wiki article with new information.

Current article:
{existing_content}

New information to incorporate:
{entry_content}

What to add: {description}

Requirements:
- Preserve existing content and structure
- Weave new information naturally — do not just append
- Add new [[Wiki Links]] where connections exist
- Update frontmatter: set 'updated' to today's date
- Maintain existing tone and depth

Write the complete updated article."""


def parse_plan(plan_text: str) -> list[dict]:
    """Parse the LLM plan into structured actions."""
    actions = []
    for line in plan_text.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        match = re.match(
            r"^(CREATE|UPDATE|SKIP)\s+(.+?)(?:\s*\|\s*(.+))?$", line, re.IGNORECASE
        )
        if match:
            actions.append(
                {
                    "type": match.group(1).lower(),
                    "path": match.group(2).strip(),
                    "description": (match.group(3) or "").strip(),
                }
            )
    return actions


def _articles_preview(all_articles: dict[str, str]) -> str:
    """Build a compact summary of existing articles for the planning prompt."""
    if not all_articles:
        return "(No articles exist yet)"
    parts = []
    for path, content in all_articles.items():
        lines = content.split("\n")
        preview = "\n".join(lines[:12])
        parts.append(f"### {path}\n{preview}\n...")
    return "\n".join(parts)


def absorb_entry(
    entry_path: Path, wiki: Wiki, llm: LLM, verbose: bool = False
) -> list[str]:
    """Absorb one entry into the wiki. Returns affected article paths."""
    entry_content = entry_path.read_text()
    index = wiki.read_index()

    # Use QMD to find related articles (scales to thousands)
    # Falls back to reading all articles for small wikis
    from .search import qmd_available, search_wiki
    if qmd_available():
        if verbose:
            print("  Finding related articles via QMD...")
        results = search_wiki(entry_content[:500], limit=5)
        related = {}
        for r in results:
            p = r["path"].replace("qmd://wiki/", "")
            content = wiki.read_article(p)
            if content:
                related[p] = content
        all_articles = related
    else:
        all_articles = wiki.read_all_articles()

    # --- Step 1: Plan ---
    plan_prompt = PLAN_PROMPT.format(
        index=index,
        articles_summary=_articles_preview(all_articles),
        entry_content=entry_content,
    )

    if verbose:
        print("  Planning...")

    plan_text = llm.generate(plan_prompt, system=SYSTEM_PROMPT, max_tokens=1024)

    if verbose:
        print(f"  Plan:\n{plan_text}\n")

    actions = parse_plan(plan_text)
    affected: list[str] = []

    if not actions:
        if verbose:
            print(f"  No actions parsed. Raw:\n{plan_text}")
        return affected

    # --- Step 2: Execute ---
    for action in actions:
        if action["type"] == "skip":
            if verbose:
                print(f"  Skipped: {action['description']}")
            continue

        path = action["path"]
        desc = action["description"]

        if action["type"] == "create":
            context = ""
            if all_articles:
                context = "Existing wiki context (for cross-referencing):\n"
                for art_path, art_content in list(all_articles.items())[:5]:
                    context += f"\n--- {art_path} ---\n{art_content[:500]}\n"

            prompt = CREATE_PROMPT.format(
                path=path,
                description=desc,
                entry_content=entry_content,
                context=context,
            )
            if verbose:
                print(f"  Creating: {path}")
            content = llm.generate(prompt, system=SYSTEM_PROMPT)
            wiki.write_article(path, content)
            affected.append(path)

        elif action["type"] == "update":
            existing = wiki.read_article(path)
            if not existing:
                if verbose:
                    print(f"  {path} not found, creating instead")
                prompt = CREATE_PROMPT.format(
                    path=path,
                    description=desc,
                    entry_content=entry_content,
                    context="",
                )
            else:
                prompt = UPDATE_PROMPT.format(
                    existing_content=existing,
                    entry_content=entry_content,
                    description=desc,
                )

            if verbose:
                print(f"  {'Updating' if existing else 'Creating'}: {path}")
            content = llm.generate(prompt, system=SYSTEM_PROMPT)
            wiki.write_article(path, content)
            affected.append(path)

    return affected


# --- Absorb log persistence ---


def get_absorbed(state_dir: Path) -> set[str]:
    log = state_dir / "absorb_log.json"
    if log.exists():
        with open(log) as f:
            return set(json.load(f).get("absorbed", []))
    return set()


def mark_absorbed(entry_path: Path, affected: list[str], state_dir: Path):
    log = state_dir / "absorb_log.json"
    state_dir.mkdir(parents=True, exist_ok=True)
    data = {"absorbed": [], "history": []}
    if log.exists():
        with open(log) as f:
            data = json.load(f)
    data["absorbed"].append(entry_path.name)
    data["history"].append(
        {
            "entry": entry_path.name,
            "affected": affected,
            "timestamp": datetime.now().isoformat(),
        }
    )
    with open(log, "w") as f:
        json.dump(data, f, indent=2)
