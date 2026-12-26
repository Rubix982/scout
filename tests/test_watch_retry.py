"""Retries for rate limits, the OpenAlex road to arXiv, and sources no longer followed. No network."""

from __future__ import annotations

from datetime import datetime

import pytest
import requests

from src.watch import browse, fetch, net, store
from src.watch.models import FEED, ItemSpec, SourceSpec


class FakeResponse:
    def __init__(self, status=200, body=b"", headers=None, data=None):
        self.status_code, self.content, self.headers, self._data = status, body, headers or {}, data
        self.url = "https://example.org/"

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}", response=self)


class FakeSession:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), 0

    def get(self, url, params=None, timeout=None):
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def waits(monkeypatch):
    slept = []
    monkeypatch.setattr(net.time, "sleep", lambda s: slept.append(s))
    monkeypatch.setattr(net, "_last_call", {})
    return slept


def use(monkeypatch, answers) -> FakeSession:
    session = FakeSession(answers)
    monkeypatch.setattr(net, "_get_session", lambda: session)
    return session


def test_a_rate_limit_is_waited_out(monkeypatch, waits):
    session = use(monkeypatch, [FakeResponse(429), FakeResponse(503), FakeResponse(200, b"ok")])
    assert net.get("https://example.org/feed").content == b"ok"
    assert session.calls == 3 and [w for w in waits if w >= 10] == [15.0, 45.0]


def test_retry_after_is_honoured_up_to_a_cap(monkeypatch, waits):
    use(monkeypatch, [FakeResponse(429, headers={"Retry-After": "120"}), FakeResponse(429, headers={"Retry-After": "9999"}),
                      FakeResponse(200)])
    net.get("https://example.org/feed")
    assert [w for w in waits if w >= 10] == [120.0, net.MAX_RETRY_AFTER]


def test_other_errors_are_not_retried_and_the_last_refusal_is_raised(monkeypatch, waits):
    session = use(monkeypatch, [FakeResponse(404)])
    with pytest.raises(requests.HTTPError):
        net.get("https://example.org/missing")
    assert session.calls == 1
    session = use(monkeypatch, [requests.ReadTimeout(), FakeResponse(429), FakeResponse(429)])
    with pytest.raises(requests.HTTPError):
        net.get("https://example.org/slow")
    assert session.calls == 3


def test_arxiv_queries_become_openalex_searches():
    assert fetch.openalex_terms('abs:"knowledge editing" OR abs:"model editing"') == '"knowledge editing" OR "model editing"'
    assert fetch.openalex_terms('(abs:jailbreak OR abs:"prompt injection") AND (cat:cs.CL OR cat:cs.LG)') == 'jailbreak OR "prompt injection"'


OPENALEX_WORKS = {"results": [{
    "id": "https://openalex.org/W1", "title": "Editing  facts in GPT-2", "publication_date": "2026-12-24",
    "primary_location": {"landing_page_url": "https://arxiv.org/abs/2612.40208v2"},
    "abstract_inverted_index": {"We": [0], "edit": [1], "facts.": [2]},
    "authorships": [{"author": {"display_name": "A. Author"}}],
}]}


def test_a_refusing_arxiv_sends_its_searches_through_openalex(monkeypatch, capsys):
    monkeypatch.setattr(fetch, "_arxiv_refusing", False)
    asked = []

    def fake_get(url, params=None, **kw):
        asked.append(url)
        if url == fetch.ARXIV_API:
            raise requests.HTTPError("429", response=FakeResponse(429))
        return FakeResponse(data=OPENALEX_WORKS)

    monkeypatch.setattr(fetch.net, "get", fake_get)
    (item,) = fetch.fetch_arxiv('abs:"knowledge editing"')
    assert item.key == "arxiv:2612.40208" and item.url == "https://arxiv.org/abs/2612.40208"   # the same key arXiv gives
    assert item.title == "Editing facts in GPT-2" and item.summary == "We edit facts." and item.authors == ["A. Author"]
    fetch.fetch_arxiv('abs:"model editing"')
    assert asked == [fetch.ARXIV_API, fetch.OPENALEX_WORKS, fetch.OPENALEX_WORKS]   # arXiv asked once per run
    assert "through OpenAlex" in capsys.readouterr().out
    monkeypatch.setattr(fetch, "_arxiv_refusing", False)


def test_an_arxiv_error_that_is_not_a_refusal_is_reported(monkeypatch):
    monkeypatch.setattr(fetch, "_arxiv_refusing", False)

    def fake_get(url, params=None, **kw):
        raise requests.HTTPError("400", response=FakeResponse(400))

    monkeypatch.setattr(fetch.net, "get", fake_get)
    with pytest.raises(requests.HTTPError):
        fetch.fetch_arxiv('abs:"x"')
    assert fetch._arxiv_refusing is False


def test_items_of_a_source_no_longer_followed_leave_new_and_archive(monkeypatch):
    from src.db.init import get_con, init_tables

    init_tables()
    con = get_con()
    for table in ("watch_picks", "watch_items", "watch_sources"):
        con.execute(f"DELETE FROM {table}")
    spec = SourceSpec(FEED, "Old Lab", "https://old.org", fetch_url="https://old.org/feed")
    store.upsert_source(spec, origin="seed")
    row = [r for r in store.sources() if r.source_id == spec.source_id][0]
    now = datetime(2026, 12, 25, 9, 0)
    store.store_items(row, [ItemSpec("a", "https://old.org/a", "Post A", published_at=now),
                            ItemSpec("b", "https://old.org/b", "Post B", published_at=now)], now=now)
    picked = get_con().execute("SELECT item_id FROM watch_items WHERE url = 'https://old.org/a'").fetchone()[0]
    browse.pick(picked, "keep this one")
    store.set_active(spec.source_id, False)
    assert browse.items("new")["total"] == 0 and browse.items("archive")["total"] == 0
    assert browse.items("picked")["total"] == 1
    assert browse.meta()["tabs"] == {"new": 0, "archive": 0, "picked": 1}
    for table in ("watch_picks", "watch_items", "watch_sources"):
        get_con().execute(f"DELETE FROM {table}")
