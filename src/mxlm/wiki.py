"""Wiki file management — index, articles, backlinks."""
from pathlib import Path


class Wiki:
    def __init__(self, wiki_dir: Path):
        self.dir = wiki_dir
        self.index_path = wiki_dir / "_index.md"

    def init(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        if not self.index_path.exists():
            self.index_path.write_text("# Wiki Index\n\nNo articles yet.\n")

    def read_index(self) -> str:
        if self.index_path.exists():
            return self.index_path.read_text()
        return "# Wiki Index\n\nNo articles yet.\n"

    def read_article(self, path: str) -> str:
        article_path = self.dir / path
        if article_path.exists():
            return article_path.read_text()
        return ""

    def write_article(self, path: str, content: str):
        article_path = self.dir / path
        article_path.parent.mkdir(parents=True, exist_ok=True)
        article_path.write_text(content)

    def list_articles(self) -> list[Path]:
        if not self.dir.exists():
            return []
        return sorted(
            p for p in self.dir.rglob("*.md") if p.name != "_index.md"
        )

    def read_all_articles(self) -> dict[str, str]:
        articles = {}
        for path in self.list_articles():
            rel = path.relative_to(self.dir)
            articles[str(rel)] = path.read_text()
        return articles

    def rebuild_index(self):
        articles = self.list_articles()
        if not articles:
            self.index_path.write_text("# Wiki Index\n\nNo articles yet.\n")
            return

        lines = ["# Wiki Index\n"]
        by_dir: dict[str, list[Path]] = {}
        for path in articles:
            rel = path.relative_to(self.dir)
            dir_name = str(rel.parent) if str(rel.parent) != "." else "general"
            by_dir.setdefault(dir_name, []).append(rel)

        for dir_name in sorted(by_dir):
            lines.append(f"\n## {dir_name.replace('/', ' / ').title()}\n")
            for rel in sorted(by_dir[dir_name]):
                title = _extract_title(self.dir / rel)
                stem = rel.with_suffix("")
                lines.append(f"- [[{stem}]] — {title}")

        lines.append("")
        self.index_path.write_text("\n".join(lines))


def _extract_title(path: Path) -> str:
    """Extract title from frontmatter or derive from filename."""
    content = path.read_text()
    for line in content.split("\n"):
        if line.startswith("title:"):
            return line.split(":", 1)[1].strip().strip("\"'")
    return path.stem.replace("-", " ").title()
