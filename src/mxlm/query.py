"""Query the wiki using QMD search + LLM synthesis.

Uses QMD (hybrid BM25 + vector + reranking) for retrieval when available,
falls back to reading all files for small wikis.
"""

from .llm import LLM
from .wiki import Wiki

SYSTEM_PROMPT = (
    "You answer questions based on a personal knowledge wiki. "
    "Cite articles using [[Wiki Links]]. "
    "If the wiki lacks information, say so. Be direct and specific."
)

ANSWER_PROMPT = """\
Answer this question using ONLY the wiki articles and entries below.

## Relevant Context

{articles}

## Question

{question}

Cite articles with [[Wiki Links]]. Be specific, draw from actual content."""


def query(question: str, wiki: Wiki, llm: LLM, verbose: bool = False) -> str:
    """Answer a question from the wiki using QMD search."""
    from .search import qmd_available, search_all

    # Try QMD first (scales to thousands of documents)
    if qmd_available():
        if verbose:
            print("Searching via QMD...")

        results = search_all(question, limit=8)

        if results:
            articles_text = ""
            for r in results:
                path = r["path"]
                content = r["content"]
                if content:
                    articles_text += f"\n---\n## {path}\n\n{content}\n"

            if verbose:
                print(f"Found {len(results)} relevant documents")

            if articles_text:
                return llm.generate(
                    ANSWER_PROMPT.format(articles=articles_text, question=question),
                    system=SYSTEM_PROMPT,
                    max_tokens=2048,
                )

    # Fallback: read all wiki articles (works for small wikis)
    all_articles = wiki.read_all_articles()
    if not all_articles:
        return "The wiki is empty. Run `mxlm ingest` then `mxlm absorb` first."

    if verbose:
        print(f"QMD not available, reading all {len(all_articles)} articles")

    articles_text = ""
    for path, content in list(all_articles.items())[:15]:
        articles_text += f"\n---\n## {path}\n\n{content}\n"

    return llm.generate(
        ANSWER_PROMPT.format(articles=articles_text, question=question),
        system=SYSTEM_PROMPT,
        max_tokens=2048,
    )
