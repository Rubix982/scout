"""What the watch page shows: every item collected, and the items picked for a writeup.

New items are those found after a source's first fetch; the archive is what a first
fetch found already published. Items of a source no longer followed (`watch remove`)
leave both, though a pick of one stays under Picked. An item's field is the one its title and summary match
best, as in the daily note, else its source's field.
"""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.db import get_con
from src.watch.models import PASTED
from src.watch.topics import load_topics, score

OTHER = "other"
STATUSES = ("picked", "started", "done", "dropped")
FOLDER_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")

_FIELD_CACHE: Dict[Tuple[str, str], Tuple[str, List[str]]] = {}


@dataclass
class Item:
    item_id: str
    url: Optional[str]
    title: str
    summary: str
    authors: str
    published: Optional[str]
    first_seen: str
    baseline: bool
    why: Optional[str]
    noted_on: Optional[str]
    in_note: Optional[bool]
    source_id: str
    source: str
    saved_by_hand: bool
    followed_closely: bool
    field: str
    matched: List[str]
    pick: Optional[dict]
    source_active: bool = True

    @property
    def status(self) -> str:
        if self.noted_on is None:
            return "waiting"
        return "in a note" if self.in_note else "set aside"


def _day(value) -> Optional[str]:
    return value.isoformat()[:10] if value else None


def field_of(title: str, summary: str, source_topic: Optional[str], topics) -> Tuple[str, List[str]]:
    key = (title or "", summary or "")
    if key not in _FIELD_CACHE:
        _, per_topic, matched = score(title or "", summary or "", topics)
        best = max(per_topic.items(), key=lambda kv: kv[1])[0] if per_topic else None
        _FIELD_CACHE[key] = (best or source_topic or OTHER, matched)
    return _FIELD_CACHE[key]


def all_items() -> List[Item]:
    topics = load_topics()
    rows = get_con().execute(
        """
        SELECT i.item_id, i.url, i.title, COALESCE(i.summary, ''), COALESCE(i.authors, ''),
               i.published_at, i.first_seen_at, i.baseline, i.why, i.noted_on, i.in_note,
               s.source_id, s.name, s.kind, COALESCE(s.priority, FALSE), s.topic,
               p.picked_at, p.why, p.status, p.folder, p.status_at, COALESCE(s.active, TRUE)
        FROM watch_items i
        JOIN watch_sources s USING (source_id)
        LEFT JOIN watch_picks p USING (item_id)
        """
    ).fetchall()
    out = []
    for r in rows:
        field, matched = field_of(r[2], r[3], r[15], topics)
        pick = None
        if r[16] is not None:
            pick = {"picked_at": r[16].isoformat(timespec="minutes"), "why": r[17], "status": r[18],
                    "folder": r[19], "status_at": r[20].isoformat(timespec="minutes") if r[20] else None}
        out.append(Item(
            item_id=r[0], url=r[1], title=r[2] or r[1] or "(untitled)", summary=r[3], authors=r[4],
            published=_day(r[5]), first_seen=r[6].isoformat(timespec="minutes"), baseline=bool(r[7]),
            why=r[8], noted_on=_day(r[9]), in_note=r[10], source_id=r[11], source=r[12],
            saved_by_hand=r[13] == PASTED, followed_closely=bool(r[14]), field=field, matched=matched, pick=pick,
            source_active=bool(r[21]),
        ))
    return out


def _tab_of(item: Item) -> Optional[str]:
    """new or archive; None for an item of a source no longer followed."""
    if not item.source_active:
        return None
    return "archive" if item.baseline else "new"


def items(tab: str = "new", field: str = "", source: str = "", status: str = "", closely: bool = False,
          q: str = "", limit: int = 60, offset: int = 0) -> dict:
    """One page of items for a tab, newest first, with the number that match."""
    rows = all_items()
    if tab == "picked":
        rows = [i for i in rows if i.pick]
        rows.sort(key=lambda i: i.pick["picked_at"], reverse=True)
    else:
        rows = [i for i in rows if _tab_of(i) == tab]
        if tab == "new":
            rows.sort(key=lambda i: (i.first_seen[:10], i.published or "", i.first_seen), reverse=True)
        else:
            rows.sort(key=lambda i: (i.published or "", i.first_seen), reverse=True)
    if field:
        rows = [i for i in rows if i.field == field]
    if source:
        rows = [i for i in rows if i.source_id == source]
    if status:
        rows = [i for i in rows if (i.pick["status"] if tab == "picked" else i.status) == status]
    if closely:
        rows = [i for i in rows if i.followed_closely]
    for word in q.lower().split():
        rows = [i for i in rows if word in f"{i.title} {i.summary} {i.authors} {i.source}".lower()]
    page = rows[offset: offset + limit]
    return {"total": len(rows), "items": [dict(asdict(i), status=i.status) for i in page]}


def everything() -> List[dict]:
    """Every item on a tab or picked, for the page that filters in the browser."""
    return [dict(asdict(i), status=i.status, tab=_tab_of(i)) for i in all_items() if _tab_of(i) or i.pick]


def meta() -> dict:
    """Counts for the tabs and filters, and how the last fetch went."""
    rows = all_items()
    labels = {t.key: t.label for t in load_topics()}
    labels[OTHER] = "Other"
    con = get_con()
    sources = con.execute(
        "SELECT source_id, name, COALESCE(priority, FALSE) FROM watch_sources WHERE active ORDER BY lower(name)"
    ).fetchall()
    # counts per tab, so a filter can say how many items it has on the tab in view
    per_source: Dict[str, Dict[str, int]] = {}
    per_field: Dict[str, Dict[str, int]] = {}
    for i in rows:
        for table, key in ((per_source, i.source_id), (per_field, i.field)):
            if _tab_of(i) is None and not i.pick:
                continue
            counts = table.setdefault(key, {"new": 0, "archive": 0, "picked": 0})
            if _tab_of(i):
                counts[_tab_of(i)] += 1
            counts["picked"] += bool(i.pick)
    last = con.execute(
        """SELECT max(last_fetched_at), count(*) FILTER (WHERE last_status = 'ok'),
                  count(*) FILTER (WHERE last_status = 'error')
           FROM watch_sources WHERE active AND last_fetched_at >= (SELECT max(last_fetched_at) - INTERVAL 1 HOUR
                                                                 FROM watch_sources)"""
    ).fetchone()
    return {
        "tabs": {
            "new": sum(_tab_of(i) == "new" for i in rows),
            "archive": sum(_tab_of(i) == "archive" for i in rows),
            "picked": sum(bool(i.pick) for i in rows),
        },
        "fields": [{"key": k, "label": labels.get(k, k), "counts": per_field[k]}
                   for k in [*labels] if k in per_field],
        "sources": [{"id": s[0], "name": s[1], "closely": bool(s[2]), "counts": per_source[s[0]]}
                    for s in sources if s[0] in per_source],
        "last_fetch": {"at": last[0].isoformat(timespec="minutes") if last and last[0] else None,
                       "ok": last[1] if last else 0, "failed": last[2] if last else 0},
        "writeups_dir": str(writeups_dir()),
        "open_cards": [i.pick["folder"] for i in rows if i.pick and i.pick["status"] == "started"],
    }


# --- picks ------------------------------------------------------------------------------


def pick(item_id: str, why: str = "") -> None:
    con = get_con()
    if not con.execute("SELECT 1 FROM watch_items WHERE item_id = ?", [item_id]).fetchone():
        raise KeyError(item_id)
    now = datetime.now()
    con.execute(
        """INSERT INTO watch_picks (item_id, picked_at, why, status, status_at) VALUES (?, ?, ?, 'picked', ?)
           ON CONFLICT (item_id) DO UPDATE SET why = excluded.why""",
        [item_id, now, why.strip() or None, now],
    )


def unpick(item_id: str) -> None:
    """Take an item off the list. A pick with a writeup folder is dropped instead, so the folder stays known."""
    con = get_con()
    row = con.execute("SELECT status FROM watch_picks WHERE item_id = ?", [item_id]).fetchone()
    if row and row[0] in ("started", "done"):
        raise ValueError("this pick has a writeup folder; mark it dropped instead")
    con.execute("DELETE FROM watch_picks WHERE item_id = ?", [item_id])


def set_status(item_id: str, status: str) -> None:
    if status not in STATUSES:
        raise ValueError(f"status must be one of {', '.join(STATUSES)}")
    con = get_con()
    if not con.execute("SELECT 1 FROM watch_picks WHERE item_id = ?", [item_id]).fetchone():
        raise KeyError(item_id)
    con.execute("UPDATE watch_picks SET status = ?, status_at = ? WHERE item_id = ?", [status, datetime.now(), item_id])


# --- starting a writeup ---------------------------------------------------------------


def writeups_dir() -> Path:
    """Where writeup folders are made: SCOUT_WRITEUPS_DIR, else ~/code."""
    return Path(os.environ.get("SCOUT_WRITEUPS_DIR") or "~/code").expanduser()


def suggest_folder(title: str) -> str:
    words = [w for w in re.findall(r"[a-z0-9]+", title.lower()) if w not in _SMALL_WORDS][:4]
    return "-".join(words + ["check"]) if words else "new-check"


_SMALL_WORDS = set("a an and are as at be by for from how in into is it of on or our the their this to we what when "
                   "why with your you new".split())


CARD_TEMPLATE = """# CARD

One card open at a time. Closes with a number, or a sentence that could have come out the other way.

---

## {card_id} · (the question, in one line)

**Status:** open, not filled in yet
**Opened:** {today}
**From:** a Scout pick: [{title}]({url}), {source}, {when}
{why_line}
**1. Where we are.**
The last thing established, as a number or a fact. One sentence.

**2. What we are doing.**
One action, stated so a second person could carry it out without asking.

**3. Why.**
What is not known now that will be known after.

**4. What is affected.**
Which claims, files or numbers change if this comes back either way.

**5. Conclusion.**
- **If** … → we claim …
- **If not** … → we claim …

**6. If not done.**
What breaks, stalls or stays unknown if this is skipped. If the honest answer is "nothing", close the card unstarted.
"""


def start(item_id: str, folder: str) -> Path:
    """Make the writeup folder with a CARD.md filled in from the item, and mark the pick started."""
    folder = folder.strip()
    if not FOLDER_NAME.match(folder):
        raise ValueError("folder names use lower-case letters, digits and hyphens")
    path = writeups_dir() / folder
    if path.exists():
        raise FileExistsError(f"{path} already exists")
    item = next((i for i in all_items() if i.item_id == item_id), None)
    if item is None or not item.pick:
        raise KeyError(item_id)
    when = f"published {item.published}" if item.published else f"seen {item.first_seen[:10]}"
    why = item.pick.get("why")
    card = CARD_TEMPLATE.format(
        card_id=f"{folder[0].upper()}-001", today=date.today().isoformat(), title=item.title.replace("]", ")"),
        url=item.url or "", source=item.source, when=when,
        why_line=f"**Why picked:** {why}\n" if why else "",
    )
    path.mkdir(parents=True)
    (path / "CARD.md").write_text(card, encoding="utf-8")
    get_con().execute(
        "UPDATE watch_picks SET status = 'started', folder = ?, status_at = ? WHERE item_id = ?",
        [str(path), datetime.now(), item_id],
    )
    return path
