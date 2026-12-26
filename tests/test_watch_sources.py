"""Reading pages without their furniture, page encodings, citing works, and retired seeds. No network."""

from __future__ import annotations

import requests

from src.watch import fetch, net, page, store
from src.watch.models import FEED, SourceSpec

PAGE_HTML = """
<html><body>
<header><nav><a href="/about">About</a><a href="/research">Research</a></nav></header>
<main>
  <article><header><h2><a href="/introspective-oversight">Training Models for <b>Introspective</b> Oversight</a></h2></header>
    <p>Summary.</p></article>
  <a href="/pcd"><span>Report</span><span>Predictive Concept Decoders</span></a>
</main>
<footer><a href="/donate">Donate</a><a href="/press">Press</a></footer>
</body></html>
"""


def test_menus_and_footers_are_not_content():
    pg = page.read(PAGE_HTML, "https://transluce.org/research")
    content = [h.rsplit("/", 1)[-1] for h, _ in pg.content_links]
    assert content == ["introspective-oversight", "pcd"]          # a post's own <header> is kept
    assert len(pg.links) == 6                                     # everything is still in .links
    assert dict(pg.content_links)["https://transluce.org/pcd"] == "Report Predictive Concept Decoders"  # words stay apart
    titles = [i.title for i in fetch.page_links("https://transluce.org/research", PAGE_HTML, None)]
    assert titles == ["Training Models for Introspective Oversight", "Report Predictive Concept Decoders"]


def test_a_page_without_a_charset_is_read_as_what_its_bytes_are():
    r = requests.Response()
    r._content = ("Learn more about NDIF → the research fabric for interpretability → "
                  "open access to model internals, résumé of results, naïve café ").encode() * 4
    r.headers["Content-Type"] = "text/html"
    r.encoding = "ISO-8859-1"                                     # what requests assumes
    net._fix_encoding(r)
    assert "NDIF →" in r.text and "â" not in r.text
    declared = requests.Response()
    declared.headers["Content-Type"] = "text/html; charset=ISO-8859-1"
    declared.encoding = "ISO-8859-1"
    net._fix_encoding(declared)
    assert declared.encoding == "ISO-8859-1"                      # a declared charset is left alone


def test_an_openalex_work_id_follows_the_works_citing_it(monkeypatch):
    asked = []

    class Answer:
        def json(self):
            return {"results": []}

    monkeypatch.setattr(fetch.net, "get", lambda url, params=None, **kw: asked.append(params) or Answer())
    fetch.fetch_openalex("W4405896755")
    fetch.fetch_openalex("A5033305045")
    assert [p["filter"] for p in asked] == ["cites:W4405896755", "author.id:A5033305045"]


def test_seeds_dropped_from_seeds_toml_are_retired_but_user_sources_are_not():
    from src.db.init import get_con, init_tables

    init_tables()
    con = get_con()
    con.execute("DELETE FROM watch_items")
    con.execute("DELETE FROM watch_sources")
    kept = SourceSpec(FEED, "Kept Lab", "https://kept.org", fetch_url="https://kept.org/feed")
    old = SourceSpec(FEED, "Old Lab", "https://old.org", fetch_url="https://old.org/feed")
    mine = SourceSpec(FEED, "My Blog", "https://mine.org", fetch_url="https://mine.org/feed")
    store.upsert_source(kept, origin="seed")
    store.upsert_source(old, origin="seed")
    store.upsert_source(mine, origin="user")
    assert store.retire_seeds([kept]) == ["Old Lab"]
    active = {r.name for r in store.sources(active_only=True)}
    assert active == {"Kept Lab", "My Blog"}
    assert store.retire_seeds([kept]) == []                       # nothing left to retire
    con.execute("DELETE FROM watch_sources")
