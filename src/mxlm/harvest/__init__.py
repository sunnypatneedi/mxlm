"""Data source harvesters for mxlm."""

HARVESTERS = {
    "imessage": "mxlm.harvest.imessage",
    "notes": "mxlm.harvest.apple_notes",
    "chrome": "mxlm.harvest.chrome",
    "safari": "mxlm.harvest.safari",
    "chatgpt": "mxlm.harvest.chatgpt",
    "github": "mxlm.harvest.github_stars",
    "gmail": "mxlm.harvest.gmail",
    "meta": "mxlm.harvest.meta",
    "x": "mxlm.harvest.x_twitter",
    "memories": "mxlm.harvest.ai_memories",
    "sessions": "mxlm.harvest.claude_sessions",
}


def get_harvester(name: str):
    """Import and return a harvester module by name."""
    import importlib

    if name not in HARVESTERS:
        raise ValueError(
            f"Unknown source: {name}. Available: {', '.join(sorted(HARVESTERS))}"
        )
    mod = importlib.import_module(HARVESTERS[name])
    return mod
