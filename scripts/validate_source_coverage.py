#!/usr/bin/env python3
"""Fail if any registered harvester is not classified for the scheduler.

Why this exists
---------------
`HARVESTERS` (harvest/__init__.py) is the registry the CLI dispatches from, and
`DELTA_SOURCES` / `API_SOURCES` (daemon.py) are what `mxlm sync` actually walks.
Nothing tied them together, so a harvester could be registered, documented, and
reachable via `mxlm harvest <name>` while the scheduler never touched it.

That is not hypothetical. `sessions` (Claude Code transcripts) sat unscheduled
while `mxlm sync` ran happily on every other source. Claude Code prunes
~/.claude/projects/ on a 30-day timer, so ~2.5 months of transcripts aged out
and were unrecoverable before anyone noticed. The failure is silent by
construction: a source that is never scheduled produces no error, no empty
result, and no log line — just an absence.

So: every key in HARVESTERS must appear in exactly one of DELTA_SOURCES,
API_SOURCES, or MANUAL_SOURCES. Adding a harvester now forces the "should this
run unattended?" decision instead of defaulting to silent no.

Parses with `ast` rather than importing, so it runs with no deps and no import
side effects:  python3 scripts/validate_source_coverage.py
"""
import ast
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src" / "mxlm"


def _literal(path: Path, name: str):
    """Read a module-level list/dict literal by name without importing."""
    tree = ast.parse(path.read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise SystemExit(f"error: {name} not found in {path}")


def main() -> int:
    registry = _literal(SRC / "harvest" / "__init__.py", "HARVESTERS")
    daemon = SRC / "daemon.py"
    buckets = {n: set(_literal(daemon, n))
               for n in ("DELTA_SOURCES", "API_SOURCES", "MANUAL_SOURCES")}

    known = set(registry)
    failed = False

    unclassified = known - set().union(*buckets.values())
    if unclassified:
        failed = True
        print("error: harvester(s) registered but never classified for the "
              "scheduler — they will silently never run:")
        for s in sorted(unclassified):
            print(f"  - {s}")
        print("  fix: add each to DELTA_SOURCES, API_SOURCES, or "
              "MANUAL_SOURCES in src/mxlm/daemon.py")

    for name, members in buckets.items():
        unknown = members - known
        if unknown:
            failed = True
            print(f"error: {name} lists source(s) with no harvester in "
                  f"HARVESTERS: {', '.join(sorted(unknown))}")

    seen = {}
    for name, members in buckets.items():
        for s in members:
            seen.setdefault(s, []).append(name)
    for s, names in sorted(seen.items()):
        if len(names) > 1:
            failed = True
            print(f"error: '{s}' is in more than one bucket: "
                  f"{', '.join(sorted(names))}")

    if failed:
        return 1
    print(f"ok: all {len(known)} registered harvesters are classified "
          f"({len(buckets['DELTA_SOURCES'])} delta, "
          f"{len(buckets['API_SOURCES'])} api, "
          f"{len(buckets['MANUAL_SOURCES'])} manual)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
