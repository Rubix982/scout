"""Who funds what, for the public copy of the watch page.

The public page is built in GitHub from data/snapshot/, which leaves out the text
Scout reads to decide topics (each company's page, award descriptions, the field
map's lines). So `make backup` works out the Funding view here, from the full local
database, and writes a public-safe copy of it next to the snapshot as funding.json:

- a description is only the organisation's own words (its site's description), and
  none that says who founded or leads it. A funder's line about a company is never
  used: some are biographies of its founders. An entry whose own site speaks in the
  first person is a person's page, and is left out altogether;
- a grant's purpose is kept only for government awards (their titles); philanthropic
  grants are described by the people paid, and a portfolio page's line about a company
  can be its founders' biography or its partners' names;
- nothing else from the field map than the fact that an organisation is on it and
  its categories.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

import duckdb

from src.funding import view

FILE = "funding.json"
_NAMES_SOMEONE = re.compile(
    r"\b(founded|co-?founded|led|run|started|created|headed)\b[^.]{0,40}?\bby\b|\bfeaturing\b"
    r"|\b(he|she|they)\s+(founded|co-?founded|started|created|built|leads|led|runs|ran|was|is)\b",
    re.I)
_FIRST_PERSON = re.compile(r"(^|[.!?]\s+)(I|I've|I'm|I am|My)\b")


def _description(org: dict) -> tuple:
    text = org.get("own_words")
    if text and not _NAMES_SOMEONE.search(text):
        return text, "own site"
    return None, None


def _a_person(org: dict) -> bool:
    return bool(org.get("own_words") and _FIRST_PERSON.search(org["own_words"]))


def public_view(data: dict) -> dict:
    kinds = {f["id"]: f["kind"] for f in data["funders"]}
    orgs = []
    for o in data["orgs"]:
        if _a_person(o):
            continue
        description, source = _description(o)
        orgs.append({
            **{k: o[k] for k in ("key", "name", "site", "url", "kind", "on_map", "map_categories", "ai", "topics",
                                 "terms", "focus_from", "funders", "total_usd", "latest_year", "hiring")},
            "description": description, "described_by": source,
            "grants": [{**g, "purpose": g["purpose"] if kinds.get(g["funder"]) == "government" else None}
                       for g in o["grants"]],
        })
    return {"funders": data["funders"], "funder_names": data["funder_names"], "topics": data["topics"],
            "orgs": orgs, "map_size": data["map_size"]}


def write(dest: Path, db: Path) -> Optional[int]:
    """Write funding.json into `dest` from the database at `db`. Returns the number of
    organisations on the topics, or None when the database holds no funding yet."""
    con = duckdb.connect(str(db), read_only=True)
    try:
        if not con.execute("SELECT count(*) FROM information_schema.tables WHERE table_name = 'fundings'"
                           ).fetchone()[0] or not con.execute("SELECT count(*) FROM fundings").fetchone()[0]:
            return None
        data = public_view(view.funding(con))
    finally:
        con.close()
    (dest / FILE).write_text(json.dumps(data, separators=(",", ":"), default=str), encoding="utf-8")
    return sum(1 for o in data["orgs"] if o["topics"])
