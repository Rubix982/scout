"""The watch page: what it lists, picks, starting a writeup, and the server's guards. No network."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from http.server import HTTPServer

import pytest

from src.db.init import get_con, init_tables
from src.watch import browse, store, ui
from src.watch.models import FEED, ItemSpec, SourceSpec

NOW = datetime(2026, 12, 25, 9, 0)


@pytest.fixture
def watch():
    init_tables()
    con = get_con()
    for table in ("watch_picks", "watch_items", "watch_sources"):
        con.execute(f"DELETE FROM {table}")
    spec = SourceSpec(FEED, "Alpha Lab", "https://alpha.org", fetch_url="https://alpha.org/feed", topic="safety")
    store.upsert_source(spec, origin="seed")
    row = [r for r in store.sources() if r.source_id == spec.source_id][0]
    store.store_items(row, [
        ItemSpec("sae", "https://alpha.org/sae", "Sparse autoencoder features of refusal",
                 summary="We train a sparse autoencoder on residual activations.", published_at=NOW - timedelta(days=1)),
        ItemSpec("policy", "https://alpha.org/policy", "A note on lab policy", published_at=NOW - timedelta(days=2)),
        ItemSpec("old", "https://alpha.org/old", "An old post", published_at=NOW - timedelta(days=90)),
    ], now=NOW)
    ids = {r[1]: r[0] for r in con.execute("SELECT item_id, url FROM watch_items").fetchall()}
    yield {"sae": ids["https://alpha.org/sae"], "policy": ids["https://alpha.org/policy"], "old": ids["https://alpha.org/old"]}
    for table in ("watch_picks", "watch_items", "watch_sources"):
        get_con().execute(f"DELETE FROM {table}")  # the server closes connections after each request


def test_new_and_archive_are_split_by_the_first_fetch(watch):
    new = browse.items("new")
    assert new["total"] == 2 and [i["title"] for i in new["items"]][0] == "Sparse autoencoder features of refusal"
    assert browse.items("archive")["total"] == 1
    assert browse.meta()["tabs"] == {"new": 2, "archive": 1, "picked": 0}
    # filters count per tab: a source's archive items are not offered as new ones
    (alpha,) = browse.meta()["sources"]
    assert alpha["counts"] == {"new": 2, "archive": 1, "picked": 0}


def test_an_item_takes_the_field_it_matches_else_its_sources(watch):
    fields = {i["title"]: i["field"] for i in browse.items("new")["items"]}
    assert fields["Sparse autoencoder features of refusal"] == "interpretability"
    assert fields["A note on lab policy"] == "safety"          # nothing matched: the source's field
    assert browse.items("new", field="interpretability")["total"] == 1
    assert browse.items("new", q="autoencoder residual")["total"] == 1
    assert browse.items("new", status="waiting")["total"] == 2


def test_picks_move_through_their_statuses(watch):
    browse.pick(watch["sae"], "  could reproduce on GPT-2  ")
    picked = browse.items("picked")["items"]
    assert len(picked) == 1 and picked[0]["pick"]["why"] == "could reproduce on GPT-2" and picked[0]["pick"]["status"] == "picked"
    browse.set_status(watch["sae"], "dropped")
    assert browse.items("picked", status="dropped")["total"] == 1
    with pytest.raises(ValueError):
        browse.set_status(watch["sae"], "finished")
    browse.unpick(watch["sae"])
    assert browse.items("picked")["total"] == 0
    with pytest.raises(KeyError):
        browse.pick("no-such-item")


def test_starting_a_writeup_makes_the_folder_and_card(watch, tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUT_WRITEUPS_DIR", str(tmp_path))
    browse.pick(watch["sae"], "refusal features")
    assert browse.suggest_folder("Sparse autoencoder features of refusal") == "sparse-autoencoder-features-refusal-check"
    with pytest.raises(ValueError):
        browse.start(watch["sae"], "../outside")
    path = browse.start(watch["sae"], "refusal-sae-check")
    card = (path / "CARD.md").read_text()
    assert path == tmp_path / "refusal-sae-check"
    assert "## R-001 ·" in card and "https://alpha.org/sae" in card and "**Why picked:** refusal features" in card
    assert browse.meta()["open_cards"] == [str(path)]
    with pytest.raises(FileExistsError):
        browse.start(watch["sae"], "refusal-sae-check")
    with pytest.raises(ValueError):
        browse.unpick(watch["sae"])                            # a started pick is dropped, not deleted
    with pytest.raises(KeyError):
        browse.start(watch["policy"], "policy-check")          # not picked


@pytest.fixture
def server(watch):
    srv = HTTPServer(("127.0.0.1", 0), ui.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", watch
    srv.shutdown()
    srv.server_close()


def _post(url, body, headers=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, None


def test_the_server_serves_items_and_guards_writes(server):   # the page itself: test_ui_page.py
    base, ids = server
    with urllib.request.urlopen(base + "/api/everything") as r:
        assert {i["tab"] for i in json.loads(r.read())} == {"new", "archive"}
    with urllib.request.urlopen(base + "/api/items?tab=new") as r:
        assert json.loads(r.read())["total"] == 2
    assert _post(base + "/api/pick", {"item_id": ids["sae"]})[0] == 403            # no page header
    assert _post(base + "/api/pick", {"item_id": ids["sae"]}, {"X-Scout-Page": "1", "Host": "evil.example"})[0] == 403
    assert _post(base + "/api/pick", {"item_id": ids["sae"], "why": "x"}, {"X-Scout-Page": "1"}) == (200, {"ok": True})
    assert _post(base + "/api/start", {"item_id": ids["sae"], "folder": "Bad Name"}, {"X-Scout-Page": "1"})[0] == 400
