"""mxlm menu bar app — always-on personal AI in your Mac menu bar.

Click the icon → type a question → get answers from your wiki.
Also: quick ingest from clipboard, status at a glance, one-click harvest.

Usage:
  mxlm menubar
"""

import json
import subprocess
import threading
from pathlib import Path

import rumps

from .config import Config


class MxlmMenuBar(rumps.App):
    def __init__(self, config: Config):
        super().__init__("mxlm", icon=None, title="⚡")
        self.config = config
        self._build_menu()

    def _build_menu(self):
        self.menu = [
            rumps.MenuItem("Ask your wiki...", callback=self.ask_wiki),
            rumps.MenuItem("Ingest from clipboard", callback=self.ingest_clipboard),
            None,  # separator
            rumps.MenuItem("Quick harvest", callback=None),
            None,
            rumps.MenuItem("Status", callback=self.show_status),
            rumps.MenuItem("Open dashboard", callback=self.open_dashboard),
        ]

        # Build harvest submenu
        harvest_item = self.menu["Quick harvest"]
        sources = [
            ("Chrome", "chrome"),
            ("GitHub stars", "github"),
            ("Sessions", "sessions"),
            ("X bookmarks", "x"),
            ("AI memories", "memories"),
        ]
        for label, source in sources:
            item = rumps.MenuItem(label, callback=lambda sender, s=source: self.harvest(s))
            harvest_item.add(item)

    @rumps.clicked("Ask your wiki...")
    def ask_wiki(self, _):
        window = rumps.Window(
            message="Ask your knowledge wiki anything:",
            title="mxlm",
            default_text="",
            ok="Ask",
            cancel="Cancel",
            dimensions=(400, 60),
        )
        response = window.run()
        if response.clicked and response.text.strip():
            question = response.text.strip()
            self.title = "⚡ thinking..."
            threading.Thread(
                target=self._query_async, args=(question,), daemon=True
            ).start()

    def _query_async(self, question: str):
        try:
            result = subprocess.run(
                [self._mxlm_bin(), "query", question],
                capture_output=True, text=True, timeout=120,
                cwd=str(self.config.root),
            )
            answer = result.stdout.strip() or result.stderr.strip() or "No answer (is the LLM server running?)"
        except subprocess.TimeoutExpired:
            answer = "Query timed out (LLM may be slow or offline)"
        except Exception as e:
            answer = f"Error: {e}"

        self.title = "⚡"

        # Truncate for display
        display = answer[:2000]

        rumps.notification(
            title="mxlm",
            subtitle=question[:80],
            message=display[:500],
            sound=False,
        )

        # Also show in a window for longer answers
        if len(answer) > 200:
            window = rumps.Window(
                message=display,
                title=f"mxlm — {question[:60]}",
                ok="OK",
                cancel="Copy to clipboard",
                dimensions=(500, 300),
            )
            resp = window.run()
            if not resp.clicked:
                subprocess.run(["pbcopy"], input=answer.encode(), check=False)

    @rumps.clicked("Ingest from clipboard")
    def ingest_clipboard(self, _):
        try:
            result = subprocess.run(["pbpaste"], capture_output=True, text=True)
            text = result.stdout.strip()
        except Exception:
            text = ""

        if not text:
            rumps.notification("mxlm", "Clipboard empty", "Nothing to ingest")
            return

        if len(text) < 20:
            rumps.notification("mxlm", "Too short", "Clipboard text too short to ingest")
            return

        # Write as entry
        from datetime import datetime
        from .harvest.base import write_entry

        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        entry_name = f"clipboard-{timestamp}.md"
        frontmatter = {
            "source": "clipboard",
            "ingested": datetime.now().isoformat(),
            "type": "clipboard",
        }
        entry = write_entry(self.config.entries_dir, entry_name, text, frontmatter)

        if entry:
            rumps.notification(
                "mxlm", "Ingested",
                f"{len(text)} chars saved as {entry_name}"
            )
        else:
            rumps.notification("mxlm", "Already exists", "This content was already ingested")

    def harvest(self, source: str):
        self.title = f"⚡ harvesting {source}..."
        threading.Thread(
            target=self._harvest_async, args=(source,), daemon=True
        ).start()

    def _harvest_async(self, source: str):
        try:
            result = subprocess.run(
                [self._mxlm_bin(), "harvest", source],
                capture_output=True, text=True, timeout=300,
                cwd=str(self.config.root),
            )
            output = result.stdout.strip()
            # Extract the entry count
            for line in output.split("\n"):
                if "new entr" in line:
                    rumps.notification("mxlm", f"Harvested {source}", line.strip())
                    self.title = "⚡"
                    return
            rumps.notification("mxlm", f"Harvested {source}", output[-200:] if output else "Done")
        except subprocess.TimeoutExpired:
            rumps.notification("mxlm", source, "Harvest timed out")
        except Exception as e:
            rumps.notification("mxlm", source, f"Error: {e}")
        self.title = "⚡"

    @rumps.clicked("Status")
    def show_status(self, _):
        try:
            result = subprocess.run(
                [self._mxlm_bin(), "status"],
                capture_output=True, text=True, timeout=10,
                cwd=str(self.config.root),
            )
            status = result.stdout.strip()
        except Exception as e:
            status = f"Error: {e}"

        window = rumps.Window(
            message=status,
            title="mxlm status",
            ok="OK",
            dimensions=(400, 200),
        )
        window.run()

    @rumps.clicked("Open dashboard")
    def open_dashboard(self, _):
        import webbrowser
        # Start dashboard in background if not running
        threading.Thread(target=self._ensure_dashboard, daemon=True).start()
        webbrowser.open("http://localhost:9876")

    def _ensure_dashboard(self):
        import urllib.request
        try:
            urllib.request.urlopen("http://localhost:9876/api/status", timeout=2)
        except Exception:
            subprocess.Popen(
                [self._mxlm_bin(), "ui"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=str(self.config.root),
            )

    def _mxlm_bin(self) -> str:
        venv = self.config.root / ".venv" / "bin" / "mxlm"
        if venv.exists():
            return str(venv)
        return "mxlm"


def main():
    config = Config.load()
    app = MxlmMenuBar(config)
    app.run()
