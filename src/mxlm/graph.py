"""Graphify integration — code/project knowledge graphs.

Uses graphify's local AST extraction (tree-sitter) to build knowledge graphs
of any project. ZERO LLM calls — pure deterministic AST parsing.

The graph is stored as JSON inside each project's docs/graph/ directory and
can be queried via mxlm to find:
  - God nodes (architectural bottlenecks)
  - Cross-project overlaps (duplication detection)
  - Exact paths between any two functions/classes
  - Communities (related code clusters)
"""

import json
from datetime import datetime
from pathlib import Path

from .config import Config


def graphify_available() -> bool:
    """Check if graphify is installed."""
    try:
        import graphify  # noqa: F401
        return True
    except ImportError:
        return False


def build_graph(project_path: Path, verbose: bool = False) -> dict | None:
    """Build a code knowledge graph for a project using graphify's AST extractor.

    Returns the graph as a dict with nodes/edges, or None on failure.
    Pure local — no network, no LLM calls.
    """
    if not graphify_available():
        if verbose:
            print("  graphify not installed")
        return None

    try:
        from graphify.extract import extract, collect_files
    except ImportError as e:
        if verbose:
            print(f"  graphify import error: {e}")
        return None

    project_path = Path(project_path).expanduser().resolve()
    if not project_path.exists():
        return None

    if verbose:
        print(f"  Scanning {project_path}...")

    files = collect_files(project_path)
    if not files:
        if verbose:
            print("  No source files found")
        return None

    if verbose:
        print(f"  Extracting from {len(files)} files...")

    extraction = extract(files)

    return extraction


def save_graph(project_path: Path, extraction: dict) -> Path:
    """Write the graph JSON to docs/graph/ inside the project."""
    project_path = Path(project_path).expanduser().resolve()
    graph_dir = project_path / "docs" / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)

    graph_path = graph_dir / "graph.json"
    metadata = {
        "built_at": datetime.now().isoformat(),
        "node_count": len(extraction.get("nodes", [])),
        "edge_count": len(extraction.get("edges", [])),
    }

    output = {**metadata, **extraction}
    graph_path.write_text(json.dumps(output, indent=2))
    return graph_path


def load_graph(project_path: Path) -> dict | None:
    """Load a previously built graph for a project."""
    graph_path = Path(project_path).expanduser() / "docs" / "graph" / "graph.json"
    if not graph_path.exists():
        return None
    return json.loads(graph_path.read_text())


def analyze_graph(extraction: dict) -> dict:
    """Find god nodes, hubs, and architectural insights."""
    nodes = extraction.get("nodes", [])
    edges = extraction.get("edges", [])

    if not nodes:
        return {"god_nodes": [], "stats": {}}

    # Count edge degree per node
    degree: dict[str, int] = {}
    for edge in edges:
        for key in ("source", "target"):
            n = edge.get(key, "")
            degree[n] = degree.get(n, 0) + 1

    # Build node lookup
    node_by_id = {n["id"]: n for n in nodes}

    # God nodes = top 10 by degree
    god_nodes = sorted(degree.items(), key=lambda x: x[1], reverse=True)[:10]
    god_node_data = []
    for node_id, deg in god_nodes:
        node = node_by_id.get(node_id, {})
        god_node_data.append({
            "id": node_id,
            "label": node.get("label", node_id),
            "type": node.get("file_type", node.get("type", "unknown")),
            "degree": deg,
            "file": node.get("source_file", ""),
        })

    # Stats — use file_type (graphify's actual field name)
    type_counts: dict[str, int] = {}
    for n in nodes:
        t = n.get("file_type", n.get("type", "unknown"))
        type_counts[t] = type_counts.get(t, 0) + 1

    return {
        "god_nodes": god_node_data,
        "stats": {
            "total_nodes": len(nodes),
            "total_edges": len(edges),
            "by_type": type_counts,
        },
    }


def find_overlaps(config: Config, verbose: bool = False) -> list[dict]:
    """Compare graphs across all maintained apps to find duplication.

    Looks for similar function/class names across projects that might
    indicate code that should be extracted to a shared library.
    """
    from .appstore import load_registry

    registry = load_registry(config)

    # Collect all node labels per project
    project_nodes: dict[str, set[str]] = {}

    for name, data in registry.get("apps", {}).items():
        if data.get("status") in ("frozen", "dormant", "proposed"):
            continue
        path = Path(data.get("path", "")).expanduser()
        graph = load_graph(path)
        if not graph:
            continue

        # Extract function/class names from graphify's format
        labels = set()
        for node in graph.get("nodes", []):
            ft = node.get("file_type", "")
            label = node.get("label", "")
            if ft != "code" or not label:
                continue
            # Skip node_modules and vendor paths
            src = node.get("source_file", "")
            if "node_modules" in src or "vendor" in src or ".venv" in src:
                continue
            # Functions have "()" in label, files end with common extensions
            if "()" in label or "(" in label:
                clean = label.replace("()", "").replace("(", "").lower().strip("_.")
                if len(clean) > 5 and not clean.startswith((".", "#", "__")):
                    labels.add(clean)
            elif not label.endswith((".py", ".ts", ".js", ".tsx", ".jsx", ".go", ".rs", ".md")):
                clean = label.lower().strip("_.")
                if len(clean) > 5 and not clean.startswith((".", "#", "__")):
                    labels.add(clean)

        if labels:
            project_nodes[name] = labels

    # Find pairs with significant overlap
    overlaps = []
    project_names = list(project_nodes.keys())
    for i in range(len(project_names)):
        for j in range(i + 1, len(project_names)):
            a, b = project_names[i], project_names[j]
            shared = project_nodes[a] & project_nodes[b]
            if len(shared) >= 3:
                overlaps.append({
                    "app_a": a,
                    "app_b": b,
                    "shared_count": len(shared),
                    "shared_names": sorted(shared)[:10],
                    "similarity": len(shared) / min(len(project_nodes[a]), len(project_nodes[b])),
                })

    overlaps.sort(key=lambda x: x["similarity"], reverse=True)
    return overlaps


def graph_summary(extraction: dict, max_items: int = 5) -> str:
    """Return a human-readable summary of a graph."""
    analysis = analyze_graph(extraction)
    stats = analysis["stats"]
    god_nodes = analysis["god_nodes"]

    lines = [
        f"Nodes: {stats.get('total_nodes', 0)}",
        f"Edges: {stats.get('total_edges', 0)}",
        "",
        "Types:",
    ]
    for t, c in sorted(stats.get("by_type", {}).items(), key=lambda x: x[1], reverse=True):
        lines.append(f"  {t}: {c}")

    if god_nodes:
        lines.append("")
        lines.append(f"Top {min(max_items, len(god_nodes))} god nodes (high-degree):")
        for n in god_nodes[:max_items]:
            lines.append(f"  {n['label']} ({n['type']}, degree {n['degree']})")

    return "\n".join(lines)
