"""Harvest Gmail from Google Takeout MBOX export.

Export: https://takeout.google.com → select Mail → MBOX format
Output: One entry per email thread (grouped by subject)
"""

import email
import email.policy
import mailbox
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .base import write_entry, sanitize_filename

DESCRIPTION = "Gmail via Google Takeout MBOX export"


def source_exists() -> bool:
    return True


def harvest(entries_dir: Path, path: str | None = None, verbose: bool = False) -> list[Path]:
    if not path:
        print("  Provide the path to your MBOX file:")
        print("  mxlm harvest gmail --path ~/Downloads/Takeout/Mail/All\\ mail.mbox")
        print("")
        print("  How to export:")
        print("  1. Go to https://takeout.google.com")
        print("  2. Deselect all, then select only 'Mail'")
        print("  3. Choose MBOX format")
        print("  4. Export and download the archive")
        return []

    mbox_path = Path(path).expanduser()
    if not mbox_path.exists():
        print(f"  File not found: {mbox_path}")
        return []

    if verbose:
        print(f"  Reading {mbox_path}...")

    mbox = mailbox.mbox(str(mbox_path))
    new_entries = []
    count = 0

    for msg in mbox:
        count += 1
        subject = msg.get("subject", "No Subject")
        from_addr = msg.get("from", "")
        to_addr = msg.get("to", "")
        date_str = msg.get("date", "")

        # Parse date
        try:
            dt = email.utils.parsedate_to_datetime(date_str)
        except (TypeError, ValueError):
            dt = datetime.now()

        day = dt.strftime("%Y-%m-%d")

        # Extract body
        body = _get_body(msg)
        if not body or len(body) < 20:
            continue

        # Truncate extremely long emails
        if len(body) > 5000:
            body = body[:5000] + "\n\n[... truncated ...]"

        safe_subj = sanitize_filename(subject)
        entry_name = f"email-{day}-{safe_subj}.md"

        lines = [
            f"# {subject}\n",
            f"- **From**: {from_addr}",
            f"- **To**: {to_addr}",
            f"- **Date**: {dt.strftime('%Y-%m-%d %H:%M')}",
            f"",
            body,
        ]

        frontmatter = {
            "source": "gmail",
            "ingested": datetime.now().isoformat(),
            "type": "email",
            "subject": subject.replace('"', "'")[:100],
            "from": from_addr[:100],
            "date": day,
        }

        result = write_entry(entries_dir, entry_name, "\n".join(lines), frontmatter)
        if result:
            new_entries.append(result)

    if verbose:
        print(f"  Processed {count} emails, created {len(new_entries)} entries")

    return new_entries


def _get_body(msg: email.message.Message) -> str:
    """Extract plain text body from email message."""
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            if content_type == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    return payload.decode("utf-8", errors="replace")
        # Fallback: try HTML
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                payload = part.get_payload(decode=True)
                if payload:
                    import re
                    html = payload.decode("utf-8", errors="replace")
                    return re.sub(r"<[^>]+>", "", html).strip()
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            return payload.decode("utf-8", errors="replace")
    return ""
