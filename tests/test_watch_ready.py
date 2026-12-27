"""When the scheduled daily run may start, and what it does when every fetch fails. No network."""

from __future__ import annotations

import argparse
import plistlib
from datetime import date, datetime

import pytest

from src.watch import commands, ready


def ioreg(*sessions) -> bytes:
    return plistlib.dumps({"IOConsoleUsers": list(sessions)})


def session(user="me", on_console=True, locked=None) -> dict:
    s = {"kCGSSessionUserNameKey": user, "kCGSSessionOnConsoleKey": on_console, "kCGSessionLoginDoneKey": True}
    if locked is not None:
        s["CGSSessionScreenIsLocked"] = locked
    return s


def test_the_screen_counts_as_unlocked_only_when_this_user_has_it_unlocked():
    assert not ready.console_locked(ioreg(session()), user="me")                  # macOS omits the key when unlocked
    assert ready.console_locked(ioreg(session(locked=True)), user="me")
    assert ready.console_locked(ioreg(session(user="other")), user="me")          # someone else has the screen
    assert ready.console_locked(ioreg(session(on_console=False)), user="me")       # switched away
    assert ready.console_locked(ioreg(), user="me")                                # the login window
    assert not ready.console_locked(b"not a plist", user="me")                     # cannot tell: do not hold back


@pytest.fixture
def at_the_desk(monkeypatch):
    monkeypatch.setattr(ready, "console_locked", lambda: False)
    monkeypatch.setattr(ready, "online", lambda host=ready.PROBE_HOST: True)
    ready.done_path().unlink(missing_ok=True)
    yield monkeypatch
    ready.done_path().unlink(missing_ok=True)


def test_the_run_waits_for_the_hour_the_desk_and_the_network(at_the_desk):
    morning = datetime(2026, 12, 26, 9, 30)
    assert ready.not_ready(7, datetime(2026, 12, 26, 6, 59)) == "before 7:00"
    assert ready.not_ready(7, morning) == ""
    at_the_desk.setattr(ready, "console_locked", lambda: True)
    assert ready.not_ready(7, morning) == "screen locked or nobody logged in"
    at_the_desk.setattr(ready, "console_locked", lambda: False)
    at_the_desk.setattr(ready, "online", lambda host=ready.PROBE_HOST: False)
    assert ready.not_ready(7, morning) == "offline"


def test_the_run_happens_once_a_day(at_the_desk):
    ready.mark_done(date(2026, 12, 26))
    assert ready.not_ready(7, datetime(2026, 12, 26, 9, 30)) == "already ran today"
    assert ready.not_ready(7, datetime(2026, 12, 27, 9, 30)) == ""


def daily_args() -> argparse.Namespace:
    return argparse.Namespace(when_ready=False, after=7)


def test_no_note_when_every_source_fails(at_the_desk, capsys):
    drafted = []
    at_the_desk.setattr(commands, "cmd_seed", lambda args: 0)
    at_the_desk.setattr(commands, "run_inbox", lambda: (0, 0))
    at_the_desk.setattr(commands, "run_fetch", lambda: (28, 0, 28))
    at_the_desk.setattr(commands, "cmd_note", lambda args: drafted.append(True) or 0)
    assert commands.cmd_daily(daily_args()) == 1
    assert not drafted and not ready.done_today()
    assert "no note was drafted" in capsys.readouterr().out


def test_a_run_with_some_sources_drafts_and_counts_as_done(at_the_desk):
    drafted = []
    at_the_desk.setattr(commands, "cmd_seed", lambda args: 0)
    at_the_desk.setattr(commands, "run_inbox", lambda: (0, 0))
    at_the_desk.setattr(commands, "run_fetch", lambda: (28, 5, 3))
    at_the_desk.setattr(commands, "cmd_note", lambda args: drafted.append(True) or 0)
    at_the_desk.setattr(commands, "refresh_funding", lambda: "funding: read 2 funders, 0 failed")
    assert commands.cmd_daily(daily_args()) == 0
    assert drafted and ready.done_today()


def test_a_failing_funding_refresh_does_not_cost_the_note(at_the_desk, capsys):
    at_the_desk.setattr(commands, "cmd_seed", lambda args: 0)
    at_the_desk.setattr(commands, "run_inbox", lambda: (0, 0))
    at_the_desk.setattr(commands, "run_fetch", lambda: (28, 5, 3))
    at_the_desk.setattr(commands, "cmd_note", lambda args: 0)

    def broken():
        raise ConnectionError("offline")

    at_the_desk.setattr(commands, "refresh_funding", broken)
    assert commands.cmd_daily(daily_args()) == 0 and ready.done_today()
    assert "funding: skipped (ConnectionError: offline)" in capsys.readouterr().out


def test_when_ready_exits_quietly_while_locked(at_the_desk, capsys):
    at_the_desk.setattr(ready, "console_locked", lambda: True)
    at_the_desk.setattr(commands, "run_fetch", lambda: pytest.fail("fetched while locked"))
    args = daily_args()
    args.when_ready = True
    assert commands.cmd_daily(args) == 0
    assert capsys.readouterr().out == ""
