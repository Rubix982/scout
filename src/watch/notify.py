"""A Mac notification when a source you follow closely publishes something.

Uses AppleScript's `display notification`, so nothing leaves the machine. The
notification comes from Script Editor, which macOS silently blocks until allowed.
It only shows up in System Settings, Notifications after asking once: run
`display notification "test"` in Script Editor and click Allow. SCOUT_NOTIFY=0 turns it off.
"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import List, Tuple


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def message_for(new: List[Tuple[str, str]]) -> Tuple[str, str]:
    """(title, body) for a list of (source name, item title)."""
    sources = list(dict.fromkeys(name for name, _ in new))
    if len(new) == 1:
        return f"Scout: {sources[0]}", new[0][1]
    head = f"Scout: {len(new)} new from {', '.join(sources[:3])}"
    body = " · ".join(title for _, title in new[:3])
    if len(new) > 3:
        body += f" · and {len(new) - 3} more"
    return head, body


def notify(new: List[Tuple[str, str]]) -> bool:
    if not new or os.environ.get("SCOUT_NOTIFY", "1") == "0" or sys.platform != "darwin":
        return False
    title, body = message_for(new)
    script = f"display notification {_quote(body[:240])} with title {_quote(title[:100])} sound name \"Glass\""
    try:
        subprocess.run(["osascript", "-e", script], check=False, timeout=10, capture_output=True)
    except Exception:
        return False
    return True
