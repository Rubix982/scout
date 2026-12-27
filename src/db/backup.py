"""A compressed copy of Scout's database, kept in the repository at data/snapshot/.

`make backup` exports every table as Parquet with zstd compression (a few MB, where
the database file is hundreds) plus DuckDB's schema.sql and load.sql. The repository
is public, so the copy leaves out what is private: the reason given for saving or
picking an item, where a link was found, and the full path of a writeup folder
(which names the computer's user); only the folder's own name is kept. It also
leaves out the full text of each job ad (`roles.raw`), which names recruiters and
staff, with their emails and profiles; every role keeps its title, company,
location, link, dates and history, and `make snapshot` fetches the text again for
roles still open. Of the funding tables it keeps a grant's purpose only for government
awards (elsewhere it often names the people paid, a company's founders or a firm's
partners), drops bracketed words in the Long-Term Future Fund's grantee names, and
leaves out text copied from other sites that is read only for topic words: award
descriptions, the opening of each company's page, and the AI safety field map's line
about each organisation. The local database keeps all of it.

`make restore` loads a snapshot into a database file that does not exist yet, so it
can never overwrite the live one. Restored, the private fields are empty.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Dict, Optional

import duckdb

from src.db.init import db_path

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT_DIR = ROOT / "data" / "snapshot"

# column -> what the public copy holds instead
LEFT_OUT: Dict[str, Dict[str, str]] = {
    "watch_items": {"why": "CAST(NULL AS VARCHAR)"},
    "watch_sources": {"why": "CAST(NULL AS VARCHAR)", "via": "CAST(NULL AS VARCHAR)"},
    "watch_picks": {"why": "CAST(NULL AS VARCHAR)", "folder": "regexp_extract(folder, '[^/]+$')"},
    "roles": {"raw": "CAST(NULL AS VARCHAR)"},  # other people's names, emails and profiles
    # A grant's purpose is kept only where it is a government award's title or description.
    # Elsewhere it often names people: the Long-Term Future Fund's and the Survival and
    # Flourishing Fund's grants are described by the people paid ("General support of
    # Dr. ..."), and a portfolio page's line about a company can be its founders'
    # biography or its partners' names. Some grantee names carry a person's name in brackets.
    "fundings": {
        "purpose": "CASE WHEN funder_id IN ('us-national-science-foundation', 'us-federal-contracts-and-grants') "
                   "THEN purpose ELSE CAST(NULL AS VARCHAR) END",
        "recipient": "CASE WHEN funder_id = 'long-term-future-fund' "
                     "THEN trim(regexp_replace(recipient, '\\s*\\([^)]*\\)', '', 'g')) ELSE recipient END",
        "about": "CAST(NULL AS VARCHAR)",          # award descriptions, read only for topic words
    },
    # Text copied from other sites, read only for topic words, and fetched again by
    # `scout funding describe`: the opening of each company's page, and the field map's
    # line about each organisation (some of which name people).
    # A company's own description stays, unless it says who founded or leads it, or the
    # page speaks in the first person (a person's page, not a company's).
    "funding_sites": {
        "page_text": "CAST(NULL AS VARCHAR)",
        "description": "CASE WHEN regexp_matches(COALESCE(description, ''), "
                       "'(?i)\\b(founded|co-?founded|led|run|started|created|headed)\\b[^.]{0,40}\\bby\\b|featuring"
                       "|\\b(he|she|they)\\s+(founded|started|created|built|leads|led|runs|ran|was|is)\\b') "
                       "OR regexp_matches(COALESCE(description, ''), '(^|[.!?]\\s+)(I|I''ve|I''m|I am|My)\\b') "
                       "THEN CAST(NULL AS VARCHAR) ELSE description END",
        "name": "CASE WHEN regexp_matches(COALESCE(description, ''), '(^|[.!?]\\s+)(I|I''ve|I''m|I am|My)\\b') "
                "THEN CAST(NULL AS VARCHAR) ELSE name END",
    },
    "funding_map": {"description": "CAST(NULL AS VARCHAR)"},
}


class BusyError(RuntimeError):
    pass


def backup(source: Optional[Path] = None, dest: Path = SNAPSHOT_DIR) -> Dict[str, int]:
    """Write the snapshot to `dest`, replacing the previous one. Returns rows per table."""
    source = Path(source or db_path())
    try:
        con = duckdb.connect(str(source), read_only=True)
    except duckdb.IOException as exc:
        raise BusyError("the database is open for writing (the daily run?); try again in a minute") from exc
    work = Path(tempfile.mkdtemp(prefix="scout-snapshot-"))
    try:
        out = work / "snapshot"
        con.execute(f"EXPORT DATABASE '{out}' (FORMAT PARQUET, COMPRESSION ZSTD)")
        counts = {
            table: con.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
            for (table,) in con.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main' ORDER BY 1"
            ).fetchall()
        }
        con.close()
        _blank_private(out)
        # load.sql names each file by the path it was written to; keep only the file
        # names, so the snapshot holds no local path and restores from wherever it is
        load = out / "load.sql"
        load.write_text(load.read_text(encoding="utf-8").replace(f"'{out}/", "'"), encoding="utf-8")
        if dest.exists():
            shutil.rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(out), str(dest))
        return counts
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _blank_private(snapshot: Path) -> None:
    con = duckdb.connect()
    for table, replace in LEFT_OUT.items():
        path = snapshot / f"{table}.parquet"
        if not path.exists():
            continue
        columns = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{path}')").fetchall()}
        swaps = ", ".join(f"{expr} AS {col}" for col, expr in replace.items() if col in columns)
        if not swaps:
            continue
        tmp = path.with_suffix(".tmp.parquet")
        con.execute(
            f"COPY (SELECT * REPLACE ({swaps}) FROM read_parquet('{path}')) TO '{tmp}' (FORMAT PARQUET, COMPRESSION ZSTD)"
        )
        tmp.replace(path)
    con.close()


def restore(target: Path, snapshot: Path = SNAPSHOT_DIR) -> Dict[str, int]:
    """Load a snapshot into a new database file. Refuses a file that already exists."""
    target = Path(target).expanduser()
    if target.exists():
        raise FileExistsError(f"{target} already exists; restore into a new file, or move this one aside first")
    if not (snapshot / "schema.sql").exists():
        raise FileNotFoundError(f"no snapshot in {snapshot}")
    target.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(target))
    try:
        con.execute((snapshot / "schema.sql").read_text(encoding="utf-8"))
        load = (snapshot / "load.sql").read_text(encoding="utf-8")
        con.execute(load.replace("FROM '", f"FROM '{snapshot.resolve()}/"))
        return {
            table: con.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
            for (table,) in con.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main' ORDER BY 1"
            ).fetchall()
        }
    finally:
        con.close()
