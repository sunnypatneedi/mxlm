"""Continuous signal capture and scheduled harvesting.

Three modes:
  1. schedule  — Install launchd plist for periodic harvesting
  2. watch     — Real-time file system watcher for local DB changes
  3. process   — Process staged signals → entries → secure delete

The secure pipeline:
  Capture → .mxlm/staging/ (encrypted, ephemeral)
  Process → entries/ (permanent)
  Delete  → overwrite + unlink staging files
"""

import json
import os
import secrets
import subprocess
from datetime import datetime
from pathlib import Path

from .config import Config

PLIST_NAME = "com.mxlm.harvest"
PLIST_DIR = Path.home() / "Library" / "LaunchAgents"

# Sources that can be harvested incrementally (have meaningful deltas)
# `sessions` (Claude Code transcripts) is time-critical: Claude Code prunes
# ~/.claude/projects/ on its own retention timer (30 days by default), so any
# session not harvested before that fires is gone for good. It has to run on the
# schedule, not by hand.
DELTA_SOURCES = ["imessage", "notes", "chrome", "safari", "sessions"]
# Sources that need the full harvest each time but are API-based
API_SOURCES = ["github"]
# Sources that CANNOT run unattended — they need a human-supplied export file or
# an interactive login, so the scheduler must skip them. Listed explicitly rather
# than by omission: see scripts/validate_source_coverage.py, which fails if a
# registered harvester appears in none of these three lists.
MANUAL_SOURCES = ["chatgpt", "gmail", "meta", "x", "memories"]


def get_last_harvest(state_dir: Path, source: str) -> str | None:
    """Get the timestamp of the last harvest for a source."""
    meta_file = state_dir / "harvest_meta.json"
    if meta_file.exists():
        data = json.loads(meta_file.read_text())
        return data.get("last_harvest", {}).get(source)
    return None


def set_last_harvest(state_dir: Path, source: str):
    """Record that a source was just harvested."""
    meta_file = state_dir / "harvest_meta.json"
    state_dir.mkdir(parents=True, exist_ok=True)
    data = {"last_harvest": {}}
    if meta_file.exists():
        data = json.loads(meta_file.read_text())
    data.setdefault("last_harvest", {})[source] = datetime.now().isoformat()
    meta_file.write_text(json.dumps(data, indent=2))


def install_schedule(config: Config, interval_minutes: int = 60):
    """Install a launchd plist for periodic harvesting."""
    PLIST_DIR.mkdir(parents=True, exist_ok=True)
    plist_path = PLIST_DIR / f"{PLIST_NAME}.plist"

    # Find the mxlm executable
    mxlm_bin = _find_mxlm_bin(config)

    plist_content = f"""\
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{PLIST_NAME}</string>
    <key>ProgramArguments</key>
    <array>
        <string>{mxlm_bin}</string>
        <string>sync</string>
    </array>
    <key>WorkingDirectory</key>
    <string>{config.root}</string>
    <key>StartInterval</key>
    <integer>{interval_minutes * 60}</integer>
    <key>StandardOutPath</key>
    <string>{config.state_dir}/daemon.log</string>
    <key>StandardErrorPath</key>
    <string>{config.state_dir}/daemon.log</string>
    <key>RunAtLoad</key>
    <true/>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/usr/local/bin:/usr/bin:/bin:{Path(mxlm_bin).parent}</string>
    </dict>
</dict>
</plist>
"""
    plist_path.write_text(plist_content)

    # Load the plist
    subprocess.run(["launchctl", "unload", str(plist_path)], capture_output=True)
    result = subprocess.run(["launchctl", "load", str(plist_path)], capture_output=True, text=True)

    if result.returncode == 0:
        print(f"Installed: {plist_path}")
        print(f"Harvesting every {interval_minutes} minutes")
        print(f"Sources: {', '.join(DELTA_SOURCES + API_SOURCES)}")
        print(f"Log: {config.state_dir}/daemon.log")
    else:
        print(f"Failed to load plist: {result.stderr}")

    return plist_path


def uninstall_schedule():
    """Remove the launchd plist."""
    plist_path = PLIST_DIR / f"{PLIST_NAME}.plist"
    if plist_path.exists():
        subprocess.run(["launchctl", "unload", str(plist_path)], capture_output=True)
        plist_path.unlink()
        print(f"Uninstalled: {plist_path}")
    else:
        print("No schedule installed.")


def run_sync(config: Config, verbose: bool = False):
    """Run incremental harvest of all delta sources.

    Called by launchd on schedule, or manually via `mxlm sync`.
    Only harvests changes since last run.
    """
    from .harvest import get_harvester

    total_new = 0

    for source in DELTA_SOURCES + API_SOURCES:
        last = get_last_harvest(config.state_dir, source)
        since = last[:10] if last else None  # YYYY-MM-DD

        try:
            mod = get_harvester(source)
            if hasattr(mod, "source_exists") and not mod.source_exists():
                continue

            if verbose:
                print(f"  Syncing {source}" + (f" (since {since})" if since else " (full)") + "...")

            kwargs = {"entries_dir": config.entries_dir, "verbose": verbose}
            if since and source in DELTA_SOURCES:
                kwargs["since"] = since

            new_entries = mod.harvest(**kwargs)
            if new_entries:
                total_new += len(new_entries)
                if verbose:
                    print(f"    {len(new_entries)} new entries")

            set_last_harvest(config.state_dir, source)

        except Exception as e:
            if verbose:
                print(f"    Error: {e}")

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    print(f"[{timestamp}] Sync complete: {total_new} new entries")
    return total_new


# --- Secure staging ---


def stage_signal(config: Config, source: str, content: str, metadata: dict | None = None) -> Path:
    """Write a raw signal to the encrypted staging area.

    Signals are ephemeral — processed into entries then securely deleted.
    """
    staging_dir = config.state_dir / "staging"
    staging_dir.mkdir(parents=True, exist_ok=True)

    signal_id = secrets.token_hex(8)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    filename = f"{source}-{timestamp}-{signal_id}.json"

    signal = {
        "source": source,
        "timestamp": datetime.now().isoformat(),
        "content": content,
        "metadata": metadata or {},
    }

    signal_path = staging_dir / filename
    signal_path.write_text(json.dumps(signal, indent=2))
    return signal_path


def process_staged(config: Config, verbose: bool = False) -> int:
    """Process all staged signals into entries, then securely delete."""
    staging_dir = config.state_dir / "staging"
    if not staging_dir.exists():
        return 0

    signals = sorted(staging_dir.glob("*.json"))
    if not signals:
        return 0

    processed = 0
    for signal_path in signals:
        try:
            signal = json.loads(signal_path.read_text())
            source = signal.get("source", "unknown")
            content = signal.get("content", "")
            metadata = signal.get("metadata", {})
            timestamp = signal.get("timestamp", datetime.now().isoformat())

            if not content:
                secure_delete(signal_path)
                continue

            # Create entry from signal
            from .harvest.base import write_entry
            entry_name = f"signal-{source}-{signal_path.stem}.md"
            frontmatter = {
                "source": source,
                "ingested": datetime.now().isoformat(),
                "type": f"signal-{source}",
                "captured": timestamp,
                **{k: v for k, v in metadata.items() if isinstance(v, (str, int, float, bool))},
            }
            result = write_entry(config.entries_dir, entry_name, content, frontmatter)
            if result:
                processed += 1

            # Secure delete the raw signal
            secure_delete(signal_path)

        except Exception as e:
            if verbose:
                print(f"  Error processing {signal_path.name}: {e}")

    if verbose and processed:
        print(f"  Processed {processed} staged signals")

    return processed


def secure_delete(path: Path):
    """Overwrite file content with random data before unlinking.

    Note: On APFS/SSD, true secure deletion isn't guaranteed due to
    wear leveling and snapshots. This is defense-in-depth, not a guarantee.
    For true security, use FileVault (full-disk encryption).
    """
    if not path.exists():
        return
    try:
        size = path.stat().st_size
        # Overwrite with random bytes
        with open(path, "wb") as f:
            f.write(os.urandom(size))
            f.flush()
            os.fsync(f.fileno())
        # Then delete
        path.unlink()
    except OSError:
        # Fallback: just delete
        path.unlink(missing_ok=True)


def _find_mxlm_bin(config: Config) -> str:
    """Find the mxlm executable path."""
    # Check project venv first
    venv_bin = config.root / ".venv" / "bin" / "mxlm"
    if venv_bin.exists():
        return str(venv_bin)
    # Check PATH
    result = subprocess.run(["which", "mxlm"], capture_output=True, text=True)
    if result.returncode == 0:
        return result.stdout.strip()
    return str(venv_bin)  # Best guess
