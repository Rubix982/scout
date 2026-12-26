"""Reading and writing the watch tables."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List, Optional

from src.db.init import db_path, get_con, init_tables
from src.watch.models import PASTED, ItemSpec, SourceSpec

# On a source's first fetch, only items published this recently count as new.
FIRST_FETCH_WINDOW = timedelta(days=7)

PASTED_SOURCE = SourceSpec(kind=PASTED, name="Saved by hand", url="scout:pasted", fetch_url="scout:pasted")


def data_dir() -> Path:
    """Where personal files live: next to the database (~/.scout by default)."""
    return db_path().parent


def ensure() -> None:
    init_tables()


@dataclass
class SourceRow:
    source_id: str
    kind: str
    name: str
    url: str
    fetch_url: Optional[str]
    mode: Optional[str]
    match_prefix: Optional[str]
    focused: bool
    topic: Optional[str]
    why: Optional[str]
    via: Optional[str]
    origin: str
    active: bool
    last_fetched_at: Optional[datetime]
    last_status: Optional[str]
    last_error: Optional[str]
    last_new: Optional[int]
    priority: bool = False


_SOURCE_COLUMNS = (
    "source_id, kind, name, url, fetch_url, mode, match_prefix, focused, topic, why, via, origin, "
    "active, last_fetched_at, last_status, last_error, last_new, COALESCE(priority, FALSE)"
)


def retire_seeds(specs: List[SourceSpec]) -> List[str]:
    """Stop following default sources that seeds.toml no longer lists (a seed replaced
    by a better way to follow the same lab, say). Their items stay stored; sources
    the user added are never touched. Returns the names retired."""
    con = get_con()
    ids = {s.source_id for s in specs}
    fetch_urls = {s.fetch_url for s in specs}
    gone = [
        (sid, name)
        for sid, name, fetch_url in con.execute(
            "SELECT source_id, name, fetch_url FROM watch_sources WHERE origin = 'seed' AND active"
        ).fetchall()
        if sid not in ids and fetch_url not in fetch_urls
    ]
    for sid, _ in gone:
        set_active(sid, False)
    return [name for _, name in gone]


def upsert_source(spec: SourceSpec, origin: str = "user") -> bool:
    """Add a source, or refresh its settings. Returns True when it was new.

    `active` is never changed here, so a seed the user removed stays removed.
    `why` and `via` are only filled in, never overwritten with nothing."""
    con = get_con()
    sid = spec.source_id
    row = con.execute(
        "SELECT source_id, fetch_url, mode, match_prefix, origin FROM watch_sources "
        "WHERE source_id = ? OR (fetch_url = ? AND kind = ?) "
        "ORDER BY source_id = ? DESC LIMIT 1",
        [sid, spec.fetch_url, spec.kind, sid],
    ).fetchone()
    if row:
        sid, old_fetch_url, old_mode, old_prefix, old_origin = row
        if origin == "seed" and old_origin == "seed":
            # seeds.toml is the source of truth for a seed's settings
            con.execute(
                """
                UPDATE watch_sources SET name = ?, url = ?, fetch_url = ?, mode = ?,
                  match_prefix = ?, focused = ?, topic = ?, priority = ?
                WHERE source_id = ?
                """,
                [spec.name, spec.url, spec.fetch_url, spec.mode, spec.match_prefix, spec.focused,
                 spec.topic, spec.priority, sid],
            )
            if (old_fetch_url, old_mode, old_prefix) != (spec.fetch_url, spec.mode, spec.match_prefix):
                # Fetched differently now: the next fetch is a first fetch again, so
                # what it finds becomes background instead of a flood of "new".
                con.execute("UPDATE watch_sources SET last_fetched_at = NULL WHERE source_id = ?", [sid])
        con.execute(
            "UPDATE watch_sources SET why = COALESCE(why, ?), via = COALESCE(via, ?) WHERE source_id = ?",
            [spec.why, spec.via, sid],
        )
        return False
    con.execute(
        f"""
        INSERT INTO watch_sources (source_id, kind, name, url, fetch_url, mode, match_prefix,
          focused, topic, priority, why, via, origin, active)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, TRUE)
        """,
        [sid, spec.kind, spec.name, spec.url, spec.fetch_url, spec.mode, spec.match_prefix,
         spec.focused, spec.topic, spec.priority, spec.why, spec.via, origin],
    )
    return True


def sources(active_only: bool = True, fetchable_only: bool = False) -> List[SourceRow]:
    where = []
    if active_only:
        where.append("active")
    if fetchable_only:
        where.append(f"kind <> '{PASTED}'")
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    rows = get_con().execute(
        f"SELECT {_SOURCE_COLUMNS} FROM watch_sources {clause} ORDER BY origin, name"
    ).fetchall()
    return [SourceRow(*r) for r in rows]


def find_sources(term: str) -> List[SourceRow]:
    like = f"%{term.lower()}%"
    rows = get_con().execute(
        f"SELECT {_SOURCE_COLUMNS} FROM watch_sources "
        "WHERE source_id = ? OR lower(name) LIKE ? OR lower(url) LIKE ? ORDER BY name",
        [term, like, like],
    ).fetchall()
    return [SourceRow(*r) for r in rows]


def set_active(source_id: str, active: bool) -> None:
    get_con().execute("UPDATE watch_sources SET active = ? WHERE source_id = ?", [active, source_id])


def set_priority(source_id: str, priority: bool) -> None:
    get_con().execute("UPDATE watch_sources SET priority = ? WHERE source_id = ?", [priority, source_id])


def update_item(item_id: str, title: Optional[str], summary: Optional[str], published_at: Optional[datetime]) -> None:
    get_con().execute(
        """
        UPDATE watch_items SET title = COALESCE(?, title), summary = COALESCE(?, summary),
          published_at = COALESCE(?, published_at)
        WHERE item_id = ?
        """,
        [title, summary, published_at, item_id],
    )


def seen_elsewhere(item_id: str) -> bool:
    """True when another source already brought in the same URL."""
    return bool(
        get_con().execute(
            """
            SELECT 1 FROM watch_items a JOIN watch_items b
              ON lower(rtrim(a.url, '/')) = lower(rtrim(b.url, '/')) AND a.item_id <> b.item_id
            WHERE a.item_id = ? AND a.url IS NOT NULL
            LIMIT 1
            """,
            [item_id],
        ).fetchone()
    )


def item(item_id: str) -> Optional[tuple]:
    return get_con().execute(
        "SELECT item_id, url, title FROM watch_items WHERE item_id = ?", [item_id]
    ).fetchone()


def record_fetch(source_id: str, status: str, error: Optional[str], new: int) -> None:
    get_con().execute(
        """
        UPDATE watch_sources
        SET last_fetched_at = CURRENT_TIMESTAMP, last_status = ?, last_error = ?, last_new = ?
        WHERE source_id = ?
        """,
        [status, error, new, source_id],
    )


def store_items(source: SourceRow, items: List[ItemSpec], now: Optional[datetime] = None) -> List[str]:
    """Insert the items not seen before. Returns the ids of those that count as new.

    On a source's first fetch, anything older than FIRST_FETCH_WINDOW (or with no
    date) is stored as baseline: seen, but never offered to a note."""
    now = now or datetime.now()
    first_fetch = source.last_fetched_at is None
    con = get_con()
    new: List[str] = []
    for item in items:
        iid = item.item_id(source.source_id)
        if con.execute("SELECT 1 FROM watch_items WHERE item_id = ?", [iid]).fetchone():
            continue
        baseline = False
        if first_fetch:
            recent = item.published_at is not None and item.published_at >= now - FIRST_FETCH_WINDOW
            baseline = not recent
        con.execute(
            """
            INSERT INTO watch_items (item_id, source_id, url, title, summary, authors,
              published_at, first_seen_at, baseline)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [iid, source.source_id, item.url, item.title, item.summary,
             ", ".join(a for a in item.authors if a), item.published_at, now, baseline],
        )
        if not baseline:
            new.append(iid)
    return new


def save_pasted_item(item: ItemSpec, why: Optional[str], via: Optional[str]) -> bool:
    """Keep a pasted paper or post for the next note. Returns False if already saved."""
    upsert_source(PASTED_SOURCE, origin="system")
    con = get_con()
    iid = item.item_id(PASTED_SOURCE.source_id)
    if con.execute("SELECT 1 FROM watch_items WHERE item_id = ?", [iid]).fetchone():
        return False
    con.execute(
        """
        INSERT INTO watch_items (item_id, source_id, url, title, summary, authors,
          published_at, first_seen_at, baseline, why)
        VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, FALSE, ?)
        """,
        [iid, PASTED_SOURCE.source_id, item.url, item.title, item.summary,
         ", ".join(a for a in item.authors if a), item.published_at, why],
    )
    return True


@dataclass
class Candidate:
    item_id: str
    source_id: str
    source_name: str
    kind: str
    focused: bool
    source_topic: Optional[str]
    priority: bool
    url: Optional[str]
    title: str
    summary: str
    authors: str
    published_at: Optional[datetime]
    first_seen_at: datetime
    why: Optional[str] = None


def candidates(up_to: datetime) -> List[Candidate]:
    """New items not yet considered by any note, seen up to `up_to`."""
    rows = get_con().execute(
        """
        SELECT i.item_id, i.source_id, s.name, s.kind, s.focused, s.topic,
               COALESCE(s.priority, FALSE), i.url, i.title,
               COALESCE(i.summary, ''), COALESCE(i.authors, ''), i.published_at, i.first_seen_at,
               i.why
        FROM watch_items i JOIN watch_sources s USING (source_id)
        WHERE NOT i.baseline AND i.noted_on IS NULL AND i.first_seen_at <= ?
        """,
        [up_to],
    ).fetchall()
    return [Candidate(*r) for r in rows]


def mark_noted(item_ids: List[str], day: date, in_note: bool) -> None:
    con = get_con()
    for iid in item_ids:
        con.execute(
            "UPDATE watch_items SET noted_on = ?, in_note = ? WHERE item_id = ?",
            [day, in_note, iid],
        )


def unmark_day(day: date) -> int:
    """Return a day's items to the pool, so its note can be drafted again."""
    con = get_con()
    count = con.execute("SELECT count(*) FROM watch_items WHERE noted_on = ?", [day]).fetchone()[0]
    con.execute("UPDATE watch_items SET noted_on = NULL, in_note = NULL WHERE noted_on = ?", [day])
    return int(count)


def counts() -> dict:
    con = get_con()
    row = con.execute(
        """
        SELECT count(*),
               count(*) FILTER (WHERE baseline),
               count(*) FILTER (WHERE NOT baseline AND noted_on IS NULL),
               count(*) FILTER (WHERE in_note)
        FROM watch_items
        """
    ).fetchone()
    return {"items": row[0], "baseline": row[1], "waiting": row[2], "in_notes": row[3]}
