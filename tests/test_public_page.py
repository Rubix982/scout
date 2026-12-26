"""The public page built from the snapshot: what it shows, and what it must leave out. No network."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from src import public_page
from src.db import backup
from src.db.init import close_con, db_path, get_con, init_tables
from src.watch import browse, store
from src.watch.models import FEED, ItemSpec, SourceSpec

NOW = datetime(2026, 12, 25, 9, 0)
TABLES = ("watch_picks", "watch_items", "watch_sources", "role_changes", "roles", "runs", "company_ats", "companies")


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    init_tables()
    con = get_con()
    for table in TABLES:
        con.execute(f"DELETE FROM {table}")
    # the research watch: one followed source, one no longer followed
    kept = SourceSpec(FEED, "Alpha Lab", "https://alpha.org", fetch_url="https://alpha.org/feed")
    gone = SourceSpec(FEED, "Old Lab", "https://old.org", fetch_url="https://old.org/feed")
    for spec in (kept, gone):
        store.upsert_source(spec, origin="seed")
        row = [r for r in store.sources() if r.source_id == spec.source_id][0]
        store.store_items(row, [ItemSpec("a", spec.url + "/a", f"Post from {spec.name}", published_at=NOW)], now=NOW)
    store.set_active(gone.source_id, False)
    picked = con.execute("SELECT item_id FROM watch_items WHERE url = 'https://alpha.org/a'").fetchone()[0]
    monkeypatch.setenv("SCOUT_WRITEUPS_DIR", str(tmp_path / "home" / "someone" / "code"))
    browse.pick(picked, "a private reason")
    browse.start(picked, "alpha-check")
    # the hiring watch: a followed board, an unfollowed one, and the 80,000 Hours feed
    con.execute("""INSERT INTO companies (company_name, link, entity_type, board_url, source) VALUES
        ('Acme', 'https://acme.example', 'employer', 'https://jobs.ashbyhq.com/acme', 'sheet'),
        ('Crux', 'https://crux.example', 'employer', NULL, 'sheet'),
        ('Some Lab', NULL, 'employer', NULL, '80000hours')""")
    con.execute("""INSERT INTO company_ats (company_name, platform, token, status, reason) VALUES
        ('Acme', 'ashby', 'acme', 'resolved', NULL),
        ('Crux', NULL, NULL, 'unresolved', 'no_board_url')""")
    con.execute("""INSERT INTO roles (platform, token, external_id, company_name, title, url, tags, first_seen, last_seen, is_evergreen) VALUES
        ('ashby', 'acme', '1', 'Acme', 'Research Engineer', 'https://jobs.ashbyhq.com/acme/1', NULL, ?, ?, FALSE),
        ('ashby', 'acme', '2', 'Acme', 'Join our talent community', 'https://jobs.ashbyhq.com/acme/2', NULL, ?, ?, TRUE),
        ('ashby', 'crux', '9', 'Crux', 'Data Centre Manager', 'https://jobs.ashbyhq.com/crux/9', NULL, ?, ?, FALSE),
        ('80000hours', '80000hours', 'x', 'Some Lab', 'Research Scientist', 'https://jobs.80000hours.org/x', '["Research", "Software engineering"]', ?, ?, FALSE)""",
                [NOW] * 8)
    con.execute("INSERT INTO runs (run_id, started_at, finished_at, companies_attempted, companies_fetched, companies_failed, roles_seen) "
                "VALUES (1, ?, ?, 1, 1, 0, 2)", [NOW, NOW])
    con.execute("""INSERT INTO role_changes (run_id, platform, token, external_id, company_name, title, change_type, changed_at) VALUES
        (1, 'ashby', 'acme', '1', 'Acme', 'Research Engineer', 'appeared', ?),
        (1, 'ashby', 'oldboard', '5', 'Acme', 'A role on a board Scout dropped', 'closed', ?)""", [NOW, NOW])
    close_con()
    dest = tmp_path / "snapshot"
    backup.backup(source=db_path(), dest=dest)
    yield dest
    con = get_con()
    for table in TABLES:
        con.execute(f"DELETE FROM {table}")


def test_the_public_page_leaves_out_what_is_private(snapshot, tmp_path):
    out = tmp_path / "site"
    public_page.build(out, snapshot=snapshot)
    page = (out / "index.html").read_text()
    assert 'window.SCOUT_STATIC = "data/"' in page and (out / ".nojekyll").exists()
    meta = json.loads((out / "data" / "meta.json").read_text())
    items = json.loads((out / "data" / "items.json").read_text())
    assert "writeups_dir" not in meta and meta["open_cards"] == [] and meta["repo"].startswith("https://github.com/")
    assert [i["title"] for i in items] == ["Post from Alpha Lab"]          # the source no longer followed is gone
    (item,) = items
    assert item["why"] is None and set(item["pick"]) == {"picked_at", "status", "status_at"}
    text = "".join(p.read_text() for p in (out / "data").iterdir())
    assert "private reason" not in text and "someone" not in text and str(tmp_path) not in text


def test_hiring_shows_only_boards_scout_follows(snapshot, tmp_path):
    out = tmp_path / "site"
    public_page.build(out, snapshot=snapshot)
    hiring = json.loads((out / "data" / "hiring.json").read_text())
    by_name = {c["name"]: c for c in hiring["companies"]}
    assert [r["title"] for r in by_name["Acme"]["roles"]] == ["Research Engineer"]   # not the talent pool
    assert by_name["Crux"]["roles"] == [] and by_name["Crux"]["reason"] == "no_board_url"
    assert by_name["Some Lab"]["roles"][0]["tags"] == "Research, Software engineering"
    (role,) = by_name["Acme"]["roles"]
    assert (role["kind"], role["level"], role["place"]) == ("Research", "Not stated", "Not stated")
    assert hiring["open"] == {"list": 1, "feed": 1}
    assert [(c["change"], c["title"]) for c in hiring["changes"]] == [("appeared", "Research Engineer")]
    assert hiring["run"]["id"] == 1


@pytest.mark.parametrize("title, department, tags, kind", [
    ("Research Engineer, Interpretability", "", "", "Research"),
    ("Sales Engineer, EMEA", "", "", "Sales and partnerships"),
    ("AI Policy Associate / AI Policy Researcher", "", "", "Policy and governance"),
    ("Senior Security Analyst", "", "", "Security"),
    ("Data Scientist", "", "", "Data and analytics"),
    ("Software Engineer I, Backend", "", "", "Engineering"),
    ("Senior Product Manager", "", "", "Product and design"),
    ("RN - Cardiology", "", "", "Clinical and care"),
    ("Internal Auditor I, Early Career", "", "", "Operations, finance and legal"),
    ("Odysea", "Order Fulfillment", "", "Other"),
    ("Generalist", "", "Research, Information security", "Research"),   # the 80,000 Hours tag decides
])
def test_kind_of_work_is_read_from_the_title_first(title, department, tags, kind):
    assert public_page.kind_of(title, department, tags) == kind


@pytest.mark.parametrize("title, level", [
    ("Research Intern", "Intern or fellow"),
    ("Software Engineer I, Backend", "Junior or entry"),
    ("Compensation Analyst I, Early Career", "Junior or entry"),
    ("Staff Software Engineer", "Senior, staff or lead"),
    ("Director of Communications", "Head, director or above"),
    ("Product Manager", "Not stated"),      # a product manager manages a product, not people
])
def test_level_is_read_from_the_title(title, level):
    assert public_page.level_of(title) == level


@pytest.mark.parametrize("location, place", [
    ("San Francisco Bay Area", "San Francisco Bay Area"), ("San Francisco", "San Francisco Bay Area"),
    ("New York City", "New York"), ("Hybrid: New York, NY", "New York"),
    ("Remote, Global", "Remote"), ("Remote US", "Remote"), ("Remote - Americas", "Remote"),
    ("London, UK", "London"), ("Stockholm HQ", "Stockholm"), ("Berlin, Germany", "Berlin"),
    ("Helsinki, Finland", "Helsinki"), ("", "Not stated"),
])
def test_one_place_whatever_the_spelling(location, place):
    assert public_page.place_of(location) == place
