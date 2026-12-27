"""Reading and writing the funding tables, and the funder list in funders.toml."""

from __future__ import annotations

import re
import time
import tomllib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import duckdb

from src.db.init import close_con, get_con, init_tables
from src.funding.readers import Grant, MapEntry, SiteFacts

FUNDERS_PATH = Path(__file__).with_name("funders.toml")
KINDS = ("philanthropy", "government", "venture")


@dataclass
class Funder:
    funder_id: str
    name: str
    kind: str
    url: str
    reader: str
    fetch_url: Optional[str] = None
    note: Optional[str] = None
    options: Dict[str, object] = field(default_factory=dict)   # fund, item_path, link_text, queries, since
    focus: Optional[str] = None        # a topic every AI company it funds counts under


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def load_config(path: Path = FUNDERS_PATH) -> Tuple[List[Funder], dict]:
    with open(path, "rb") as fh:
        data = tomllib.load(fh)
    funders = []
    for f in data.get("funder", []):
        if f["kind"] not in KINDS:
            raise ValueError(f"{f['name']}: kind must be one of {', '.join(KINDS)}")
        options = {k: v for k, v in f.items()
                   if k not in ("name", "kind", "url", "reader", "fetch_url", "note", "focus")}
        funders.append(Funder(slug(f["name"]), f["name"], f["kind"], f["url"], f["reader"],
                              f.get("fetch_url"), f.get("note"), options, f.get("focus")))
    return funders, data.get("map", {})


def weak_terms(path: Path = FUNDERS_PATH) -> List[str]:
    """Topic words that count for a portfolio company only beside a more specific one."""
    with open(path, "rb") as fh:
        return list(tomllib.load(fh).get("topics", {}).get("weak", []))


# The watch page and the daily run open the same database, each for a moment; a write
# that finds it held waits and tries again instead of losing what it was about to store.
LOCK_TRIES = 30
LOCK_WAIT_SECONDS = 2.0


def held(exc: Exception) -> bool:
    return isinstance(exc, duckdb.IOException) and "lock" in str(exc).lower()


def with_db(fn, tries: int = LOCK_TRIES, wait: float = LOCK_WAIT_SECONDS):
    """Run fn against the database, waiting out another process that holds it."""
    for attempt in range(tries):
        try:
            return fn()
        except duckdb.IOException as exc:
            close_con()
            if not held(exc) or attempt == tries - 1:
                raise
            time.sleep(wait)


def ensure() -> None:
    with_db(init_tables)


def sync_funders(funders: List[Funder]) -> None:
    """Make the funders table match funders.toml: add or update each, and mark
    funders no longer listed as inactive (what they funded stays)."""
    con = get_con()
    for f in funders:
        con.execute(
            """INSERT INTO funders (funder_id, name, kind, url, reader, note, focus, active)
               VALUES (?, ?, ?, ?, ?, ?, ?, TRUE)
               ON CONFLICT (funder_id) DO UPDATE SET name = excluded.name, kind = excluded.kind,
                 url = excluded.url, reader = excluded.reader, note = excluded.note, focus = excluded.focus,
                 active = TRUE""",
            [f.funder_id, f.name, f.kind, f.url, f.reader, f.note, f.focus],
        )
    ids = [f.funder_id for f in funders]
    con.execute(
        f"UPDATE funders SET active = FALSE WHERE funder_id NOT IN ({','.join('?' * len(ids))})", ids
    )


def save_reading(funder_id: str, grants: Iterable[Grant], left_out: int, at: datetime,
                 replace: bool = False) -> int:
    """Store one funder's reading. With replace, rows this reading did not find are removed."""
    con = get_con()
    n = 0
    grants = list(grants)
    if replace:
        keep = [g.grant_id(funder_id) for g in grants]
        con.execute(f"DELETE FROM fundings WHERE funder_id = ? AND grant_id NOT IN ({','.join('?' * len(keep)) or 'NULL'})",
                    [funder_id, *keep])
    for g in grants:
        con.execute(
            """INSERT INTO fundings (grant_id, funder_id, recipient, domain, detail_url, amount_usd, amount_text,
                                     round, year, award_date, purpose, about, kind, first_seen_at, last_seen_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (grant_id) DO UPDATE SET recipient = excluded.recipient, domain = excluded.domain,
                 detail_url = excluded.detail_url, amount_usd = excluded.amount_usd,
                 amount_text = excluded.amount_text, round = excluded.round, year = excluded.year,
                 award_date = excluded.award_date, purpose = excluded.purpose, about = excluded.about,
                 kind = excluded.kind, last_seen_at = excluded.last_seen_at""",
            [g.grant_id(funder_id), funder_id, g.recipient, g.domain, g.detail_url, g.amount_usd, g.amount_text,
             g.round, g.year, g.award_date, g.purpose, g.about, g.kind, at, at],
        )
        n += 1
    con.execute(
        """UPDATE funders SET last_fetched_at = ?, last_status = 'ok', last_error = NULL, last_count = ?,
           last_left_out = ? WHERE funder_id = ?""",
        [at, n, left_out, funder_id],
    )
    return n


def save_failure(funder_id: str, error: str, at: datetime) -> None:
    get_con().execute(
        "UPDATE funders SET last_fetched_at = ?, last_status = 'error', last_error = ? WHERE funder_id = ?",
        [at, error[:500], funder_id],
    )


def save_map(entries: List[MapEntry], at: datetime) -> int:
    con = get_con()
    for e in entries:
        con.execute(
            """INSERT INTO funding_map (map_id, name, domain, description, categories, seen_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT (map_id) DO UPDATE SET name = excluded.name, domain = excluded.domain,
                 description = excluded.description, categories = excluded.categories, seen_at = excluded.seen_at""",
            [e.map_id, e.name, e.domain, e.description, e.categories, at],
        )
    return len(entries)


def last_full_fetch() -> Optional[datetime]:
    row = get_con().execute(
        "SELECT min(last_fetched_at) FROM funders WHERE active AND reader <> 'none'"
    ).fetchone()
    return row[0] if row else None


# --- sites: what an organisation's own site, or a funder's page about it, says -----------


def sites_to_check(limit: int) -> List[Tuple[str, str, str]]:
    """(site_key, url, why) for organisations Scout knows nothing about yet: a company's
    own site when a funder links it, otherwise the funder's page about the company.
    Organisations that several funders back, and those whose words already suggest
    AI, come first; then sites read before Scout kept their opening text."""
    con = get_con()
    rows = con.execute(
        """
        WITH wanted AS (
            SELECT COALESCE(f.domain, f.detail_url) AS site_key,
                   CASE WHEN f.domain IS NOT NULL THEN 'https://' || f.domain || '/' ELSE f.detail_url END AS url,
                   CASE WHEN f.domain IS NOT NULL THEN 'site' ELSE 'funder page' END AS why,
                   count(*) AS mentions,
                   max(CASE WHEN regexp_matches(f.recipient || ' ' || COALESCE(f.purpose, ''),
                        '(\\bAI\\b|\\.ai\\b|[Aa]rtificial [Ii]ntelligence|[Mm]achine [Ll]earning|\\bLLM|[Mm]odel)')
                        THEN 1 ELSE 0 END) AS ai_words
            FROM fundings f JOIN funders d USING (funder_id)
            WHERE d.active AND d.kind = 'venture' AND COALESCE(f.domain, f.detail_url) IS NOT NULL
            GROUP BY 1, 2, 3
        )
        SELECT w.site_key, w.url, w.why FROM wanted w
        LEFT JOIN funding_sites s ON s.site_key = w.site_key
        WHERE s.site_key IS NULL OR (s.status = 'ok' AND s.page_text IS NULL)
        ORDER BY (s.site_key IS NULL) DESC, w.ai_words DESC, w.mentions DESC, w.site_key
        LIMIT ?
        """,
        [limit],
    ).fetchall()
    return [tuple(r) for r in rows]


def save_site(site_key: str, facts: Optional[SiteFacts], status: str, at: datetime) -> None:
    get_con().execute(
        """INSERT INTO funding_sites (site_key, name, domain, website, description, page_text, status, checked_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT (site_key) DO UPDATE SET name = excluded.name, domain = excluded.domain,
             website = excluded.website, description = excluded.description, page_text = excluded.page_text,
             status = excluded.status, checked_at = excluded.checked_at""",
        [site_key, facts.name if facts else None, facts.domain if facts else None,
         facts.website if facts else None, facts.description if facts else None,
         facts.text if facts else None, status, at],
    )
