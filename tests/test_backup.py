"""The database snapshot kept in the repository: compressed, without private fields, restorable."""

from __future__ import annotations

from datetime import datetime

import duckdb
import pytest

from src.db import backup
from src.db.init import close_con, db_path, get_con, init_tables
from src.watch import browse, store
from src.watch.models import FEED, ItemSpec, SourceSpec


@pytest.fixture
def private_watch(tmp_path, monkeypatch):
    init_tables()
    con = get_con()
    for table in ("watch_picks", "watch_items", "watch_sources"):
        con.execute(f"DELETE FROM {table}")
    spec = SourceSpec(FEED, "Alpha Lab", "https://alpha.org", fetch_url="https://alpha.org/feed",
                      why="a friend's recommendation", via="a post I read")
    store.upsert_source(spec, origin="user")
    row = [r for r in store.sources() if r.source_id == spec.source_id][0]
    now = datetime(2026, 12, 25, 9, 0)
    store.store_items(row, [ItemSpec("a", "https://alpha.org/a", "Post A", published_at=now)], now=now)
    item_id = con.execute("SELECT item_id FROM watch_items").fetchone()[0]
    con.execute("UPDATE watch_items SET why = 'my private reason' WHERE item_id = ?", [item_id])
    monkeypatch.setenv("SCOUT_WRITEUPS_DIR", str(tmp_path / "home" / "someone" / "code"))
    browse.pick(item_id, "picked for a private reason")
    browse.start(item_id, "post-a-check")
    close_con()  # the snapshot opens the file read-only, as the command does
    yield item_id
    con = get_con()
    for table in ("watch_picks", "watch_items", "watch_sources"):
        con.execute(f"DELETE FROM {table}")


def test_the_snapshot_leaves_out_private_fields_and_local_paths(private_watch, tmp_path):
    dest = tmp_path / "snapshot"
    counts = backup.backup(source=db_path(), dest=dest)
    assert counts["watch_items"] == 1 and counts["watch_picks"] == 1
    con = duckdb.connect()

    def read(table):
        cur = con.execute(f"SELECT * FROM read_parquet('{dest / (table + '.parquet')}')")
        names = [d[0] for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]

    (item,), (source,), (pick,) = read("watch_items"), read("watch_sources"), read("watch_picks")
    assert item["title"] == "Post A" and item["why"] is None
    assert source["why"] is None and source["via"] is None
    assert pick["why"] is None and pick["folder"] == "post-a-check" and pick["status"] == "started"
    for name in ("load.sql", "schema.sql"):
        text = (dest / name).read_text()
        assert str(tmp_path) not in text and "/Users/" not in text and "someone" not in text


def test_a_snapshot_restores_into_a_new_file_only(private_watch, tmp_path):
    dest = tmp_path / "snapshot"
    counts = backup.backup(source=db_path(), dest=dest)
    restored = backup.restore(tmp_path / "restored" / "scout.db", snapshot=dest)
    assert restored == counts
    con = duckdb.connect(str(tmp_path / "restored" / "scout.db"), read_only=True)
    assert con.execute("SELECT title, why FROM watch_items").fetchall() == [("Post A", None)]
    con.close()
    with pytest.raises(FileExistsError):
        backup.restore(tmp_path / "restored" / "scout.db", snapshot=dest)


def test_job_ad_text_is_left_out_but_the_role_is_kept(private_watch, tmp_path):
    con = get_con()
    con.execute("DELETE FROM roles")
    con.execute(
        "INSERT INTO roles (platform, token, external_id, company_name, title, url, raw, first_seen, last_seen) "
        "VALUES ('ashby', 'acme', '1', 'Acme', 'Research Engineer', 'https://jobs.ashbyhq.com/acme/1', "
        "'{\"descriptionPlain\": \"Questions? Write to jane.doe@acme.example\"}', now(), now())"
    )
    close_con()
    dest = tmp_path / "snapshot"
    backup.backup(source=db_path(), dest=dest)
    rows = duckdb.connect().execute(
        f"SELECT company_name, title, url, raw FROM read_parquet('{dest / 'roles.parquet'}')").fetchall()
    assert rows == [("Acme", "Research Engineer", "https://jobs.ashbyhq.com/acme/1", None)]
    get_con().execute("DELETE FROM roles")


def test_grant_text_naming_people_is_left_out(private_watch, tmp_path):
    from src.funding import store as funding_store
    from src.funding.readers import Grant

    con = get_con()
    con.execute("DELETE FROM fundings")
    con.execute("DELETE FROM funders")
    funding_store.sync_funders([
        funding_store.Funder("long-term-future-fund", "Long-Term Future Fund", "philanthropy", "https://x", "eafunds"),
        funding_store.Funder("survival-and-flourishing-fund", "SFF", "philanthropy", "https://y", "sff"),
    ])
    at = datetime(2026, 12, 27, 9, 0)
    funding_store.save_reading("long-term-future-fund", [
        Grant("Dioptra (Jane Doe's research community)", purpose="Supports Jane Doe and collaborators", ref="a"),
    ], 0, at)
    funding_store.save_reading("survival-and-flourishing-fund", [Grant("Apollo Research", purpose="General support",
                                                                       about="A long description.")], 0, at)
    from src.funding.readers import SiteFacts
    funding_store.save_site("apolloresearch.ai", SiteFacts("Apollo", "Evals.", "apolloresearch.ai",
                                                            text="The page's opening text."), "ok", at)
    close_con()
    dest = tmp_path / "snapshot"
    backup.backup(source=db_path(), dest=dest)
    con = duckdb.connect()
    rows = con.execute(
        f"SELECT funder_id, recipient, purpose, about FROM read_parquet('{dest / 'fundings.parquet'}') ORDER BY 1"
    ).fetchall()
    assert rows == [("long-term-future-fund", "Dioptra", None, None),
                    ("survival-and-flourishing-fund", "Apollo Research", None, None)]
    assert con.execute(f"SELECT count(*) FROM read_parquet('{dest / 'funding_sites.parquet'}') "
                       "WHERE page_text IS NOT NULL").fetchone() == (0,)
    con = get_con()
    for table in ("fundings", "funders", "funding_sites"):
        con.execute(f"DELETE FROM {table}")


def test_every_government_funder_keeps_its_award_titles():
    from src.funding import store as funding_store

    expression = backup.LEFT_OUT["fundings"]["purpose"]
    government = [f.funder_id for f in funding_store.load_config()[0] if f.kind == "government"]
    assert government and all(f"'{fid}'" in expression for fid in government)


def test_a_company_description_naming_its_founder_is_left_out(private_watch, tmp_path):
    from src.funding import store as funding_store
    from src.funding.readers import SiteFacts

    at = datetime(2026, 12, 27, 9, 0)
    init_tables()
    con = get_con()
    con.execute("DELETE FROM funding_sites")
    funding_store.save_site("a.com", SiteFacts("Alpha", "Alpha was founded in 2017 by Jane Doe.", "a.com"), "ok", at)
    funding_store.save_site("b.com", SiteFacts("Jane Doe", "I've founded three companies.", "b.com"), "ok", at)
    funding_store.save_site("c.com", SiteFacts("Gamma", "Gamma builds tools for AI safety.", "c.com"), "ok", at)
    close_con()
    dest = tmp_path / "snapshot"
    backup.backup(source=db_path(), dest=dest)
    rows = duckdb.connect().execute(
        f"SELECT site_key, name, description FROM read_parquet('{dest / 'funding_sites.parquet'}') ORDER BY 1"
    ).fetchall()
    assert rows == [("a.com", "Alpha", None), ("b.com", None, None), ("c.com", "Gamma", "Gamma builds tools for AI safety.")]
    get_con().execute("DELETE FROM funding_sites")
