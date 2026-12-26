"""When the scheduled daily run may start.

launchd tries `scout watch daily --when-ready` every 15 minutes and at login. The
run goes ahead once a day: after the set hour, with you logged in at the screen
and the screen unlocked, and with the network up. Until then each try exits
without a word, so a Mac that wakes locked at 7 does not fetch into a dead network.
"""

from __future__ import annotations

import getpass
import plistlib
import socket
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from src.watch import store

# A host the daily run needs anyway; if its name does not resolve, nothing will.
PROBE_HOST = "export.arxiv.org"


def done_path() -> Path:
    return store.data_dir() / "watch-daily.last"


def done_today(today: Optional[date] = None) -> bool:
    try:
        return done_path().read_text(encoding="utf-8").strip() == (today or date.today()).isoformat()
    except OSError:
        return False


def mark_done(today: Optional[date] = None) -> None:
    done_path().write_text((today or date.today()).isoformat() + "\n", encoding="utf-8")


def console_locked(ioreg_plist: Optional[bytes] = None, user: Optional[str] = None) -> bool:
    """True unless this user is at the screen with it unlocked: the screen is locked,
    the login window is showing, or another user has the screen."""
    if ioreg_plist is None:
        if sys.platform != "darwin":
            return False
        try:
            ioreg_plist = subprocess.run(["ioreg", "-n", "Root", "-d1", "-a"], capture_output=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            return False  # cannot tell: do not hold the run back
    try:
        root = plistlib.loads(ioreg_plist)
    except Exception:
        return False
    if isinstance(root, list):
        root = root[0] if root else {}
    user = user or getpass.getuser()
    for session in root.get("IOConsoleUsers") or []:
        if session.get("kCGSSessionUserNameKey") == user and session.get("kCGSSessionOnConsoleKey"):
            return bool(session.get("CGSSessionScreenIsLocked"))
    return True


def online(host: str = PROBE_HOST) -> bool:
    try:
        socket.getaddrinfo(host, 443)
        return True
    except OSError:
        return False


def not_ready(after_hour: int, now: Optional[datetime] = None) -> str:
    """Why the scheduled run should wait, or "" when it may start."""
    now = now or datetime.now()
    if now.hour < after_hour:
        return f"before {after_hour}:00"
    if done_today(now.date()):
        return "already ran today"
    if console_locked():
        return "screen locked or nobody logged in"
    if not online():
        return "offline"
    return ""
