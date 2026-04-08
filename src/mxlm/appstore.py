"""Personal App Factory — manage, monitor, and auto-propose apps.

The registry (registry.yaml) is the single source of truth for all apps.
Connects to mxlm's knowledge base to propose new apps from detected needs.
"""

import subprocess
from datetime import datetime
from pathlib import Path

import yaml

from .config import Config

STATUS_ICONS = {
    "critical": "🔴",
    "maintained": "🟢",
    "active": "🔵",
    "dormant": "⚪",
    "frozen": "🔒",
    "proposed": "💡",
    "prototyped": "🔨",
}

PRIORITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def load_registry(config: Config) -> dict:
    """Load the app registry."""
    reg_path = config.root / "registry.yaml"
    if not reg_path.exists():
        return {"apps": {}}
    with open(reg_path) as f:
        return yaml.safe_load(f) or {"apps": {}}


def save_registry(config: Config, registry: dict):
    """Save the app registry."""
    reg_path = config.root / "registry.yaml"
    with open(reg_path, "w") as f:
        yaml.dump(registry, f, default_flow_style=False, sort_keys=False)


def list_apps(config: Config, status_filter: str | None = None, verbose: bool = False) -> list[dict]:
    """List all apps, optionally filtered by status."""
    registry = load_registry(config)
    apps = []

    for name, data in registry.get("apps", {}).items():
        if status_filter and data.get("status") != status_filter:
            continue

        app = {"name": name, **data}

        # Live git data if verbose
        if verbose:
            path = Path(data.get("path", "")).expanduser()
            if path.exists():
                app["live"] = _get_live_status(path)

        apps.append(app)

    # Sort by status priority, then name
    status_order = {"critical": 0, "maintained": 1, "active": 2, "proposed": 3,
                    "prototyped": 4, "dormant": 5, "frozen": 6}
    apps.sort(key=lambda a: (status_order.get(a.get("status", ""), 9), a["name"]))
    return apps


def get_app(config: Config, name: str) -> dict | None:
    """Get a single app by name or alias."""
    registry = load_registry(config)
    for app_name, data in registry.get("apps", {}).items():
        if app_name == name or data.get("alias") == name:
            return {"name": app_name, **data}
    return None


def set_status(config: Config, name: str, status: str):
    """Change an app's status."""
    registry = load_registry(config)
    for app_name, data in registry.get("apps", {}).items():
        if app_name == name or data.get("alias") == name:
            data["status"] = status
            save_registry(config, registry)
            return True
    return False


def propose_app(config: Config, name: str, description: str, origin: str = "manual") -> dict:
    """Add a new proposed app to the registry."""
    registry = load_registry(config)
    registry.setdefault("apps", {})[name] = {
        "status": "proposed",
        "description": description,
        "origin": origin,
        "proposed_at": datetime.now().isoformat(),
        "priority": "medium",
    }
    save_registry(config, registry)
    return registry["apps"][name]


def approve_app(config: Config, name: str, path: str | None = None):
    """Promote a proposed/prototyped app to approved status."""
    registry = load_registry(config)
    app = registry.get("apps", {}).get(name)
    if not app:
        return False
    app["status"] = "maintained"
    if path:
        app["path"] = path
    app["approved_at"] = datetime.now().isoformat()
    save_registry(config, registry)
    return True


def health_check(config: Config) -> list[dict]:
    """Run health checks across all maintained/active apps."""
    issues = []
    registry = load_registry(config)

    for name, data in registry.get("apps", {}).items():
        status = data.get("status", "")
        if status in ("frozen", "dormant", "proposed"):
            continue

        path = Path(data.get("path", "")).expanduser()
        if not path.exists():
            issues.append({"app": name, "level": "error", "msg": f"Path not found: {path}"})
            continue

        live = _get_live_status(path)

        # Check for uncommitted changes
        if live.get("dirty"):
            issues.append({"app": name, "level": "warn", "msg": "Uncommitted changes"})

        # Check for stale maintained apps (no commits in 2+ weeks)
        if status in ("critical", "maintained"):
            days = live.get("days_since_commit", 999)
            if days > 14:
                issues.append({
                    "app": name, "level": "warn",
                    "msg": f"No commits in {days} days (status: {status})"
                })

    return issues


def dashboard_data(config: Config) -> dict:
    """Get data for the app store dashboard section."""
    apps = list_apps(config)
    by_status = {}
    for app in apps:
        s = app.get("status", "unknown")
        by_status[s] = by_status.get(s, 0) + 1

    return {
        "total": len(apps),
        "by_status": by_status,
        "apps": [
            {
                "name": a["name"],
                "status": a.get("status", "unknown"),
                "icon": STATUS_ICONS.get(a.get("status", ""), "❓"),
                "description": a.get("description", ""),
                "priority": a.get("priority", ""),
                "alias": a.get("alias", ""),
                "commits": a.get("commits", 0),
                "stack": a.get("stack", ""),
            }
            for a in apps
        ],
    }


def _get_live_status(path: Path) -> dict:
    """Get live git status for a project."""
    try:
        # Dirty check
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=path, capture_output=True, text=True, timeout=5,
        )
        dirty = bool(result.stdout.strip())

        # Last commit
        result = subprocess.run(
            ["git", "log", "-1", "--format=%ar|%s"],
            cwd=path, capture_output=True, text=True, timeout=5,
        )
        parts = result.stdout.strip().split("|", 1)
        last_commit_ago = parts[0] if parts else "unknown"
        last_commit_msg = parts[1] if len(parts) > 1 else ""

        # Days since last commit
        result = subprocess.run(
            ["git", "log", "-1", "--format=%ct"],
            cwd=path, capture_output=True, text=True, timeout=5,
        )
        ts = int(result.stdout.strip()) if result.stdout.strip() else 0
        days = (datetime.now().timestamp() - ts) / 86400 if ts else 999

        return {
            "dirty": dirty,
            "last_commit_ago": last_commit_ago,
            "last_commit_msg": last_commit_msg[:60],
            "days_since_commit": int(days),
        }
    except (subprocess.TimeoutExpired, ValueError, OSError):
        return {"dirty": False, "last_commit_ago": "unknown", "days_since_commit": 999}
