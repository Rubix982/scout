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
    (dest / "funding.json").write_text(json.dumps({
        "topics": [{"key": "safety", "label": "AI safety"}],
        "funders": [{"id": "ltff", "name": "LTFF", "kind": "philanthropy", "url": None}],
        "orgs": [{"name": "Acme", "site": "acme.example", "description": None, "topics": ["safety"], "funders": ["ltff"],
                  "grants": [], "hiring": {"company": "Acme", "open": 1}}]}))
    web = tmp_path / "dist"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<html><head><title>Scout</title></head></html>")
    (web / "assets" / "app.js").write_text("1")
    monkeypatch.setattr(public_page, "WEB", web)
    yield dest
    con = get_con()
    for table in TABLES:
        con.execute(f"DELETE FROM {table}")


def test_the_public_page_leaves_out_what_is_private(snapshot, tmp_path):
    out = tmp_path / "site"
    public_page.build(out, snapshot=snapshot, web=public_page.WEB)
    page = (out / "index.html").read_text()
    assert '<meta name="scout-data" content="data/" />' in page and (out / ".nojekyll").exists()
    assert (out / "assets" / "app.js").exists()
    meta = json.loads((out / "data" / "meta.json").read_text())
    items = json.loads((out / "data" / "everything.json").read_text())
    assert "writeups_dir" not in meta and meta["open_cards"] == [] and meta["repo"].startswith("https://github.com/")
    assert [i["title"] for i in items] == ["Post from Alpha Lab"]          # the source no longer followed is gone
    (item,) = items
    assert item["why"] is None and set(item["pick"]) == {"picked_at", "status", "status_at"}
    text = "".join(p.read_text() for p in (out / "data").iterdir())
    assert "private reason" not in text and "someone" not in text and str(tmp_path) not in text


def test_hiring_shows_only_boards_scout_follows(snapshot, tmp_path):
    out = tmp_path / "site"
    public_page.build(out, snapshot=snapshot, web=public_page.WEB)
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


def test_the_public_page_carries_funding_worked_out_from_the_full_database(snapshot, tmp_path):
    from src.funding import public

    data = {
        "funders": [{"id": "long-term-future-fund", "name": "LTFF", "kind": "philanthropy", "url": None},
                    {"id": "us-national-science-foundation", "name": "NSF", "kind": "government", "url": None}],
        "funder_names": {"long-term-future-fund": "LTFF", "us-national-science-foundation": "NSF"},
        "topics": [{"key": "safety", "label": "AI safety"}], "map_size": 1,
        "orgs": [
            {"key": "d:a.org", "name": "Alpha", "site": "a.org", "url": "https://a.org/", "kind": "nonprofit",
             "on_map": True, "map_categories": "Research", "ai": True, "topics": ["safety"], "terms": [],
             "focus_from": [], "funders": ["long-term-future-fund"], "total_usd": 5.0, "latest_year": 2026, "hiring": None,
             "description": "A line from the field map, featuring a named person.", "described_by": "field map",
             "own_words": "Alpha studies AI safety.", "funder_line": None,
             "grants": [{"funder": "long-term-future-fund", "purpose": "Support for a named person", "amount_usd": 5.0},
                        {"funder": "us-national-science-foundation", "purpose": "CAREER: Interpretability",
                         "amount_usd": 9.0}]},
            {"key": "d:b.ai", "name": "Beta", "site": "b.ai", "url": "https://b.ai/", "kind": "company",
             "on_map": False, "map_categories": None, "ai": True, "topics": [], "terms": [], "focus_from": [],
             "funders": ["long-term-future-fund"], "total_usd": None, "latest_year": None, "hiring": None,
             "description": "x", "described_by": "own site",
             "own_words": "Beta was founded in 2019 by Somebody Famous.", "funder_line": "Agents for finance.",
             "grants": []},
        ],
    }
    view = public.public_view(data)
    alpha, beta = view["orgs"]
    assert (alpha["description"], alpha["described_by"]) == ("Alpha studies AI safety.", "own site")
    assert [g["purpose"] for g in alpha["grants"]] == [None, "CAREER: Interpretability"]
    assert "own_words" not in alpha and "funder_line" not in alpha
    assert (beta["description"], beta["described_by"]) == (None, None)     # never a funder's line
    data["orgs"].append({**data["orgs"][1], "key": "d:me.com", "name": "Some Person",
                         "own_words": "I've founded three companies and now run growth."})
    assert [o["name"] for o in public.public_view(data)["orgs"]] == ["Alpha", "Beta"]

    (snapshot / "funding.json").write_text(json.dumps(view))
    out = tmp_path / "site"
    public_page.build(out, snapshot=snapshot, web=public_page.WEB)
    assert json.loads((out / "data" / "funding.json").read_text())["orgs"][0]["name"] == "Alpha"
    assert json.loads((out / "data" / "backers.json").read_text())["on_topic"] == 1


def test_the_map_is_joined_from_the_public_funding_file(snapshot, tmp_path):
    public_page.build(tmp_path / "site", snapshot=snapshot, web=public_page.WEB)
    backers = json.loads((tmp_path / "site" / "data" / "backers.json").read_text())
    assert backers["companies"]["Acme"]["funders"] == ["ltff"] and backers["funders"][0]["name"] == "LTFF"


@pytest.mark.parametrize("change", [
    {"why": "a private reason"}, {"folder": "x"}, {"pick": {"picked_at": "2026-12-25", "folder": "x"}},
    {"title": "see /Users/someone/code"}, {"summary": "\n/home/someone/notes"},
])
def test_the_build_stops_when_something_private_is_left_in(change):
    item = {"item_id": "1", "title": "A post", "why": None, "pick": None, "url": "https://a.org/Users/someone"}
    public_page._check_public({"everything": [item]})
    with pytest.raises(RuntimeError, match="not public"):
        public_page._check_public({"everything": [{**item, **change}]})


def test_a_missing_page_or_funding_file_says_what_to_run(snapshot, tmp_path):
    with pytest.raises(RuntimeError, match="make web"):
        public_page.build(tmp_path / "site", snapshot=snapshot, web=tmp_path / "nowhere")
    (snapshot / "funding.json").unlink()
    with pytest.raises(RuntimeError, match="make backup"):
        public_page.build(tmp_path / "site", snapshot=snapshot, web=public_page.WEB)
