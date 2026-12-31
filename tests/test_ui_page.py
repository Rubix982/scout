"""The rebuilt page: served from its build folder at /, and nothing else is."""

import http.client
import json
import os
import threading
from http.server import ThreadingHTTPServer

import pytest

from src.watch import ui


@pytest.fixture
def ask(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<title>new page</title>")
    (dist / "assets" / "app.js").write_text("1")
    (tmp_path / "secret.txt").write_text("private")
    monkeypatch.setattr(ui, "WEB", dist)
    server = ThreadingHTTPServer(("127.0.0.1", 0), ui.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def fetch(path, host="127.0.0.1", post=None):
        con = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        con.request("POST" if post is not None else "GET", path, body=json.dumps(post) if post is not None else None,
                    headers={"Host": host, "X-Scout-Page": "1"})
        r = con.getresponse()
        return r.status, r.getheader("Content-Type"), r.getheader("Location"), r.read().decode()

    fetch.port = server.server_port
    yield fetch
    server.shutdown()
    server.server_close()


def test_the_page_and_its_files_are_served(ask):
    assert ask("/")[::3] == (200, "<title>new page</title>")
    assert ask("/?tab=hiring&kind=Research")[0] == 200
    assert ask("/assets/app.js")[:2] == (200, "text/javascript")
    assert ask("/old")[0] == 404                      # the page before this one is not served


def test_the_first_address_of_the_hiring_tab_still_works(ask):
    assert ask("/next/?kind=Research")[:3:2] == (302, "/?tab=hiring&kind=Research")
    assert ask("/next")[2] == "/?tab=hiring"


@pytest.mark.parametrize("path", ["/assets/../../secret.txt", "/assets/%2e%2e/%2e%2e/secret.txt", "/assets//etc/hosts", "/assets/", "/assets/no.js"])
def test_nothing_outside_the_build_is_served(ask, path):
    status, _, _, body = ask(path)
    assert status == 404 and "private" not in body


def test_another_host_is_refused(ask):
    assert ask("/", host="evil.example")[0] == 403


def test_an_unbuilt_page_says_how_to_build_it(ask, tmp_path, monkeypatch):
    monkeypatch.setattr(ui, "WEB", tmp_path / "nowhere")
    status, _, _, body = ask("/")
    assert status == 503 and "make web" in body


def test_a_pick_does_not_throw_the_funding_data_away(ask, tmp_path, monkeypatch):
    db = tmp_path / "scout.db"
    db.write_text("1")
    monkeypatch.setattr(ui, "db_path", lambda: db)
    monkeypatch.setattr(ui.browse, "pick", lambda *a: os.utime(db, ns=(5, 5)))
    monkeypatch.setattr(ui, "_funding_kept", {"stamp": ui._stamp(), "data": {}})
    assert ask("/api/pick", post={"item_id": "x"})[0] == 200
    with ui.TURN:   # the answer comes just before the request is finished; this waits for the rest
        pass
    assert ui._funding_kept["stamp"] == ui._stamp() == (str(db), 5)
    monkeypatch.setattr(ui, "_funding_kept", {"stamp": "older", "data": {}})     # already out of date: stays so
    ask("/api/pick", post={"item_id": "x"})
    with ui.TURN:
        pass
    assert ui._funding_kept["stamp"] == "older"


@pytest.mark.parametrize("path, kept", [("/", False), ("/assets/app.js", True), ("/assets/no.js", False), ("/api/suggest-folder?title=x", False)])
def test_only_the_built_files_are_kept_by_the_browser(ask, path, kept):
    con = http.client.HTTPConnection("127.0.0.1", ask.port, timeout=5)
    con.request("GET", path)
    assert con.getresponse().getheader("Cache-Control") == (ui.KEEP if kept else "no-store")


def test_a_slow_data_request_does_not_hold_up_the_page(ask):
    with ui.TURN:   # as while the funding data is worked out
        assert ask("/")[0] == ask("/assets/app.js")[0] == 200
