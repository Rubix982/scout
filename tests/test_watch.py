"""The watch, without the network: link classification, topic scoring, feed and
page parsing, storage rules and the drafted note."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from src.db.init import get_con, init_tables
from src.watch import fetch, note, notify, resolve, store
from src.watch.models import ARXIV, FEED, ItemSpec, SourceSpec
from src.watch.topics import load_topics, score


@pytest.fixture
def empty_watch():
    init_tables()
    con = get_con()
    con.execute("DELETE FROM watch_items")
    con.execute("DELETE FROM watch_sources")
    yield
    con.execute("DELETE FROM watch_items")
    con.execute("DELETE FROM watch_sources")


# --- links ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url, action, value",
    [
        ("https://www.linkedin.com/in/someone", "untracked", None),
        ("https://lnkd.in/abc123", "lnkd", None),
        ("https://x.com/someone/status/1", "untracked", None),
        ("https://scholar.google.com/citations?user=abc", "untracked", None),
        ("https://arxiv.org/abs/2611.10450v2", "arxiv_paper", "2611.10450"),
        ("arxiv.org/pdf/2611.10450", "arxiv_paper", "2611.10450"),
        ("https://huggingface.co/papers/2605.28839", "arxiv_paper", "2605.28839"),
        ("https://arxiv.org/a/bau_d_1", "arxiv_author", "bau_d_1"),
        ("https://openalex.org/authors/A5033305045", "openalex", "A5033305045"),
        ("https://github.com/kmeng01/memit", "github_repo", "kmeng01/memit"),
        ("https://github.com/kmeng01", "github_user", "kmeng01"),
        ("https://someone.substack.com/p/a-post", "substack", "someone.substack.com"),
        ("https://medium.com/@someone/a-post-123", "medium", "@someone"),
        ("https://metr.org/blog/2026-11-05-some-post/", "generic", None),
    ],
)
def test_classify(url, action, value):
    plan = resolve.classify(url)
    assert plan.action == action
    if value is not None:
        assert plan.value == value


def test_untracked_sites_say_what_to_add_instead():
    assert "add-author" in resolve.classify("https://www.linkedin.com/in/x").hint
    assert "OpenAlex" in resolve.classify("https://scholar.google.com/citations?user=x").hint


def test_normalise_drops_tracking_but_keeps_real_parameters():
    url = resolve.normalise("example.org/post?utm_source=li&trk=abc&id=7#top")
    assert url == "https://example.org/post?id=7"


# --- topics -----------------------------------------------------------------------


def test_scoring_weights_title_over_summary_and_respects_case():
    topics = load_topics()
    total_title, _, _ = score("Sparse autoencoders find features", "", topics)
    total_summary, _, _ = score("A paper", "Sparse autoencoders find features", topics)
    assert total_title > total_summary > 0
    # all-caps terms are case-sensitive whole words
    assert "SAE" in score("SAE features", "", topics)[2]
    assert "SAE" not in score("the saeculum", "", topics)[2]


def test_scoring_assigns_fields():
    topics = load_topics()
    _, per_topic, _ = score("Knowledge editing with MEMIT", "", topics)
    assert "knowledge" in per_topic
    _, per_topic, _ = score("A new jailbreak via prompt injection", "", topics)
    assert "model-safety" in per_topic


# --- parsing ----------------------------------------------------------------------

RSS = b"""<?xml version="1.0"?>
<rss version="2.0"><channel><title>Lab blog</title>
<item><title>Probing for beliefs</title><link>https://lab.org/p/1</link><guid>p1</guid>
<pubDate>Tue, 22 Dec 2026 10:00:00 GMT</pubDate><description>&lt;p&gt;We probe &lt;b&gt;beliefs&lt;/b&gt;.&lt;/p&gt;</description></item>
<item><title>Old post</title><link>https://lab.org/p/0</link><guid>p0</guid>
<pubDate>Mon, 02 Mar 2026 10:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_feed_items_parse_dates_and_strip_html():
    items = fetch.items_from_feed(RSS)
    assert [i.key for i in items] == ["p1", "p0"]
    assert items[0].summary == "We probe beliefs ."
    assert items[0].published_at == datetime(2026, 12, 22, 10, 0)


def test_page_links_keep_articles_under_the_prefix():
    html = """
      <a href="/research">Research</a>
      <a href="/research/new-paper">A new paper</a>
      <a href="/research/new-paper#top">A new paper again</a>
      <a href="/about">About</a>
      <a href="https://x.com/lab">X</a>
      <a href="mailto:a@b.c">mail</a>
    """
    items = fetch.page_links("https://lab.org/research", html, "/research/")
    assert [i.url for i in items] == ["https://lab.org/research/new-paper"]


# --- storage and the note ----------------------------------------------------------


def _source(name: str, focused: bool = True, topic=None, priority: bool = False) -> store.SourceRow:
    spec = SourceSpec(FEED, name, f"https://{name}.org", fetch_url=f"https://{name}.org/feed",
                      focused=focused, topic=topic, priority=priority)
    store.upsert_source(spec, origin="seed")
    return [r for r in store.sources() if r.source_id == spec.source_id][0]


def test_first_fetch_keeps_old_items_as_background(empty_watch):
    row = _source("alpha")
    now = datetime(2026, 12, 25, 9, 0)
    items = [
        ItemSpec("new", "https://alpha.org/new", "Recent", published_at=now - timedelta(days=2)),
        ItemSpec("old", "https://alpha.org/old", "Old", published_at=now - timedelta(days=60)),
        ItemSpec("undated", "https://alpha.org/u", "Undated"),
    ]
    assert len(store.store_items(row, items, now=now)) == 1
    store.record_fetch(row.source_id, "ok", None, 1)
    row = [r for r in store.sources() if r.source_id == row.source_id][0]
    # later fetches: everything unseen counts, dated or not
    more = [ItemSpec("later", "https://alpha.org/later", "Later")]
    assert len(store.store_items(row, more, now=now)) == 1
    assert store.store_items(row, more, now=now) == []


def test_user_add_does_not_change_a_seed(empty_watch):
    _source("beta", focused=True, topic="safety")
    user_spec = SourceSpec(FEED, "Beta Blog", "https://beta.org/x", fetch_url="https://beta.org/feed", why="liked it")
    assert store.upsert_source(user_spec, origin="user") is False
    (row,) = [r for r in store.sources() if r.fetch_url == "https://beta.org/feed"]
    assert row.focused and row.topic == "safety" and row.why == "liked it"


def test_note_keeps_a_few_sets_the_rest_aside_and_escapes_mdx(empty_watch, tmp_path):
    a = _source("gamma", focused=True, topic="interpretability")
    b = _source("delta", focused=False)
    now = datetime.now()
    store.store_items(a, [
        ItemSpec(f"g{i}", f"https://gamma.org/{i}", f"Sparse autoencoder study {i}", published_at=now)
        for i in range(5)
    ] + [ItemSpec("cross", "https://gamma.org/cross", "A shared report [crosspost]", published_at=now)], now=now)
    store.store_items(b, [
        ItemSpec("d1", "https://delta.org/1", "Weather <b>today</b> {x}", published_at=now),
        ItemSpec("d2", "https://delta.org/2", "Jailbreak <tricks> {y}", published_at=now),
        ItemSpec("d3", "https://delta.org/3", "A shared report", published_at=now),
    ], now=now)
    store.save_pasted_item(ItemSpec("arxiv:1", "https://arxiv.org/abs/1", "Pasted paper"), "it is ours", None)

    result = note.draft(date(2026, 12, 25), force=True, keep=4)
    text = result.path.read_text()

    assert "draft: true" in text
    assert "Pasted paper" in text and "You saved it because: it is ours" in text
    assert text.count("Sparse autoencoder study") <= 3          # per-source cap
    assert "Weather" not in text                               # unfocused, no topic term
    assert "Jailbreak &lt;tricks&gt; &#123;y&#125;" in text    # MDX-safe
    assert text.count("shared report") <= 1                    # cross-post kept once
    assert result.kept == 1 + 4
    # what was not kept is set aside for good
    assert store.candidates(up_to=datetime.now()) == []
    # a second draft for the same day does not overwrite
    assert note.draft(date(2026, 12, 25)).created is False

    items, no_depth, no_line = note.unfinished(text)
    assert items == no_depth == no_line == 5


def test_page_paths_find_articles_in_embedded_data():
    html = """<script>{"posts":[{"href":"/research/can-saes-capture-geometry"},
      {"url":"https://www.goodfire.ai/research/a-geometric-calculator/"}]}</script>
      <a href="/research">Research</a>"""
    items = fetch.page_paths("https://www.goodfire.ai/research", html, "/research/")
    assert sorted(i.url for i in items) == [
        "https://www.goodfire.ai/research/a-geometric-calculator",
        "https://www.goodfire.ai/research/can-saes-capture-geometry",
    ]
    assert items[0].title == "Can saes capture geometry"


def test_changing_how_a_seed_is_fetched_starts_it_afresh(empty_watch):
    spec = SourceSpec("page", "lab", "https://lab.org/r", fetch_url="https://lab.org/r", mode="hash")
    store.upsert_source(spec, origin="seed")
    store.record_fetch(spec.source_id, "ok", None, 0)
    spec.mode, spec.match_prefix = "paths", "/r/"
    store.upsert_source(spec, origin="seed")
    (row,) = [r for r in store.sources() if r.source_id == spec.source_id]
    assert row.mode == "paths" and row.last_fetched_at is None


def test_followed_sources_are_all_kept_outside_the_cap(empty_watch):
    close = _source("eighty", focused=True, topic="safety", priority=True)
    other = _source("busy", focused=True, topic="interpretability")
    now = datetime.now()
    store.store_items(close, [
        ItemSpec(f"e{i}", f"https://eighty.org/{i}", f"Career post {i}", published_at=now) for i in range(5)
    ], now=now)
    store.store_items(other, [
        ItemSpec(f"b{i}", f"https://busy.org/{i}", f"Circuit study {i}", published_at=now) for i in range(5)
    ], now=now)
    result = note.draft(date(2026, 12, 26), force=True, keep=2)
    text = result.path.read_text()
    assert "### From eighty" in text
    assert all(f"Career post {i}" in text for i in range(5))
    assert sum(f"Circuit study {i}" in text for i in range(5)) == 2
    assert result.kept == 7


def test_notification_text():
    assert notify.message_for([("80,000 Hours", "A new article")]) == ("Scout: 80,000 Hours", "A new article")
    title, body = notify.message_for([("A", "one"), ("B", "two"), ("A", "three"), ("B", "four")])
    assert title == "Scout: 4 new from A, B"
    assert body.endswith("and 1 more")


def test_the_same_post_from_two_followed_feeds_appears_once(empty_watch):
    main = _source("main", priority=True, topic="safety")
    pod = _source("pod", priority=True, topic="safety")
    now = datetime.now()
    store.store_items(main, [ItemSpec("m1", "https://x.org/episodes/one/", "Four states sue", published_at=now)], now=now)
    (iid,) = store.store_items(pod, [ItemSpec("p1", "https://x.org/episodes/one", "4 states sue", published_at=now)], now=now)
    assert store.seen_elsewhere(iid)
    text = note.draft(date(2026, 12, 27), force=True).path.read_text()
    assert text.count("x.org/episodes/one") == 1
