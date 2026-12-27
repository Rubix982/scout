"""Fetch a source and return its items. One function per kind of source."""

from __future__ import annotations

import calendar
import hashlib
import re
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

import feedparser
import requests

from src.watch import net, page
from src.watch.models import ARXIV, FEED, OPENALEX, PAGE, ItemSpec

MAX_ITEMS_PER_FETCH = 100
SUMMARY_CHARS = 1200

ARXIV_API = "https://export.arxiv.org/api/query"
OPENALEX_WORKS = "https://api.openalex.org/works"
# arXiv as a source in OpenAlex: the second road to arXiv papers when arXiv's own API refuses.
ARXIV_IN_OPENALEX = "S4306400194"
ARXIV_FALLBACK_DAYS = 14

# Links on a watched page that are never articles.
_SKIP_HOSTS = (
    "x.com",
    "twitter.com",
    "linkedin.com",
    "facebook.com",
    "instagram.com",
    "youtube.com",
    "bsky.app",
    "threads.net",
    "mastodon.social",
)
_SKIP_SCHEMES = ("mailto", "javascript", "tel")
_ARXIV_ID = re.compile(r"(\d{4}\.\d{4,5})(v\d+)?")


class FetchError(Exception):
    pass


def _when(entry) -> Optional[datetime]:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        value = entry.get(key)
        if value:
            return datetime.fromtimestamp(calendar.timegm(value), tz=timezone.utc).replace(tzinfo=None)
    return None


def items_from_feed(content: bytes) -> List[ItemSpec]:
    parsed = feedparser.parse(content)
    if parsed.bozo and not parsed.entries:
        raise FetchError(f"not a readable feed ({type(parsed.bozo_exception).__name__})")
    items = []
    for entry in parsed.entries[:MAX_ITEMS_PER_FETCH]:
        link = entry.get("link")
        key = entry.get("id") or link or entry.get("title", "")
        summary = page.strip_html(entry.get("summary", ""))[:SUMMARY_CHARS]
        authors = [a.get("name", "") for a in entry.get("authors", []) if a.get("name")]
        items.append(
            ItemSpec(
                key=key,
                url=link,
                title=" ".join(entry.get("title", "").split()) or (link or "untitled"),
                summary=summary,
                authors=authors,
                published_at=_when(entry),
            )
        )
    return items


def fetch_feed(fetch_url: str) -> List[ItemSpec]:
    return items_from_feed(net.get(fetch_url).content)


def arxiv_params(query: str, max_results: int = 30) -> Dict[str, str]:
    return {
        "search_query": query,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
        "max_results": str(max_results),
    }


# Set once arXiv's API has refused in this run; the remaining searches go to OpenAlex
# straight away, since a refusing arXiv can take a minute to answer each one.
_arxiv_refusing = False


def _key_on_arxiv_id(item: ItemSpec, text: Optional[str]) -> ItemSpec:
    match = _ARXIV_ID.search(text or "")
    if match:
        # Key on the id without its version, so a v2 is not a new item, and so the
        # same paper from arXiv and from OpenAlex is one item.
        item.key = f"arxiv:{match.group(1)}"
        item.url = f"https://arxiv.org/abs/{match.group(1)}"
    return item


def fetch_arxiv(query: str) -> List[ItemSpec]:
    """An arXiv search, newest first; through OpenAlex when arXiv's API refuses or times out."""
    global _arxiv_refusing
    if not _arxiv_refusing:
        try:
            items = items_from_feed(net.get(ARXIV_API, params=arxiv_params(query)).content)
            return [_key_on_arxiv_id(item, item.key) for item in items]
        except requests.Timeout:
            pass
        except requests.HTTPError as exc:
            if getattr(exc.response, "status_code", None) not in net.RETRY_STATUSES:
                raise
        _arxiv_refusing = True
        print("  arXiv's API refused; its searches go through OpenAlex for the rest of this run")
    return arxiv_via_openalex(query)


def openalex_terms(query: str) -> str:
    """The abs: terms of an arXiv query as an OpenAlex search ('"a b" OR c'). Category
    clauses have no OpenAlex equivalent and are dropped; the note's topic terms still apply."""
    return " OR ".join(re.findall(r'abs:("[^"]+"|[^\s()"]+)', query))


def arxiv_via_openalex(query: str, today: Optional[date] = None) -> List[ItemSpec]:
    terms = openalex_terms(query)
    if not terms:
        raise FetchError(f"no abs: terms in {query!r} to search OpenAlex with")
    since = (today or date.today()) - timedelta(days=ARXIV_FALLBACK_DAYS)
    params = {
        "filter": f"primary_location.source.id:{ARXIV_IN_OPENALEX},from_publication_date:{since.isoformat()},"
                  f"title_and_abstract.search:{terms}",
        "sort": "publication_date:desc",
        "per-page": "30",
    }
    works = net.get(OPENALEX_WORKS, params=params).json().get("results", [])
    return [_key_on_arxiv_id(_work_item(w), (w.get("primary_location") or {}).get("landing_page_url")) for w in works]


def arxiv_paper(arxiv_id: str) -> Optional[ItemSpec]:
    items = items_from_feed(net.get(ARXIV_API, params={"id_list": arxiv_id}).content)
    if not items or not items[0].title or items[0].title.lower() == "error":
        return None
    item = items[0]
    item.key = f"arxiv:{arxiv_id}"
    item.url = f"https://arxiv.org/abs/{arxiv_id}"
    return item


def _abstract(inverted: Optional[dict]) -> str:
    if not inverted:
        return ""
    positions = [(i, word) for word, places in inverted.items() for i in places]
    return " ".join(word for _, word in sorted(positions))


def fetch_openalex(openalex_id: str) -> List[ItemSpec]:
    """An author's works (an A... id), the works citing a paper (a W... id), or the works
    that acknowledge a funder (an F... id) and match the [funded_work] search in
    seeds.toml; newest first."""
    kind = openalex_id[:1].upper()
    if kind == "F":
        from src.watch.topics import load_seeds

        search = load_seeds().get("funded_work", {}).get("search")
        if not search:
            raise FetchError("seeds.toml has no [funded_work] search for a funder's papers")
        flt = f"funders.id:{openalex_id},title_and_abstract.search:{search}"
    else:
        flt = f"{'cites' if kind == 'W' else 'author.id'}:{openalex_id}"
    params = {
        "filter": flt,
        "sort": "publication_date:desc",
        "per-page": "25",
    }
    works = net.get(OPENALEX_WORKS, params=params).json().get("results", [])
    return [_work_item(work) for work in works]


def _work_item(work: dict) -> ItemSpec:
    location = work.get("primary_location") or {}
    published = work.get("publication_date")
    return ItemSpec(
        key=work.get("id"),
        url=location.get("landing_page_url") or work.get("doi") or work.get("id"),
        title=" ".join((work.get("title") or "untitled").split()),
        summary=_abstract(work.get("abstract_inverted_index"))[:SUMMARY_CHARS],
        authors=[(a.get("author") or {}).get("display_name", "") for a in work.get("authorships", [])],
        published_at=datetime.fromisoformat(published) if published else None,
    )


def page_links(base: str, html: str, match_prefix: Optional[str]) -> List[ItemSpec]:
    """Article-like links on a page: same site under `match_prefix` when one is
    set, otherwise any link that is not navigation, social media or the page itself."""
    site = urlparse(base).netloc.removeprefix("www.")
    seen: Dict[str, ItemSpec] = {}
    for href, text in page.read(html, base).content_links:  # not the site's menus and footers
        parsed = urlparse(href)
        if parsed.scheme in _SKIP_SCHEMES or not parsed.scheme.startswith("http"):
            continue
        host = parsed.netloc.removeprefix("www.")
        if any(host == h or host.endswith("." + h) for h in _SKIP_HOSTS):
            continue
        clean = parsed._replace(fragment="", query=parsed.query).geturl().rstrip("/")
        if clean == base.rstrip("/"):
            continue
        if match_prefix:
            if host != site or not parsed.path.startswith(match_prefix):
                continue
            if parsed.path.rstrip("/") == match_prefix.rstrip("/"):
                continue
        elif host == site and parsed.path.count("/") <= 1 and len(parsed.path) < 2:
            continue  # the site root
        if clean in seen:
            if len(text) > len(seen[clean].title):
                seen[clean].title = text
            continue
        title = text or parsed.path.rstrip("/").rsplit("/", 1)[-1].replace("-", " ")
        seen[clean] = ItemSpec(key=clean, url=clean, title=title[:300])
    return list(seen.values())


def page_paths(base: str, html: str, match_prefix: str) -> List[ItemSpec]:
    """Paths under `match_prefix` mentioned anywhere in the page, links or not.

    For sites that build their links in the browser from data embedded in the page:
    the article paths are in the HTML even though no <a> tag holds them."""
    parsed = urlparse(base)
    host = re.escape(parsed.netloc.removeprefix("www."))
    pattern = re.compile(
        r"(?:https?://(?:www\.)?" + host + r")?(" + re.escape(match_prefix) + r"[a-z0-9][a-z0-9\-_/]*)",
        re.I,
    )
    seen: Dict[str, ItemSpec] = {}
    for path in pattern.findall(html):
        path = path.rstrip("/")
        url = f"{parsed.scheme}://{parsed.netloc}{path}"
        if url not in seen:
            title = path.rsplit("/", 1)[-1].replace("-", " ").strip().capitalize()
            seen[url] = ItemSpec(key=url, url=url, title=title)
    return list(seen.values())


def describe(url: str) -> Tuple[Optional[str], Optional[str], Optional[datetime]]:
    """(title, description, published) from an article's own page."""
    found = page.read(net.get(url).text, url)
    when = found.meta.get("article:published_time") or found.meta.get("citation_publication_date")
    published = None
    if when:
        try:
            published = datetime.fromisoformat(when.replace("Z", "+00:00").replace("/", "-"))
            if published.tzinfo:
                published = published.astimezone(timezone.utc).replace(tzinfo=None)
        except ValueError:
            published = None
    return (found.best_title or None, found.description[:SUMMARY_CHARS] or None, published)


def page_fingerprint(base: str, html: str, name: str) -> List[ItemSpec]:
    text = page.read(html, base).text
    digest = hashlib.sha1(text.encode()).hexdigest()
    return [
        ItemSpec(
            key=f"hash:{digest}",
            url=base,
            title=f"{name}: the page changed",
            summary="This page has no feed and builds its links in the browser, so Scout only "
            "knows its text changed. Open it to see what is new.",
        )
    ]


def fetch_page(url: str, mode: Optional[str], match_prefix: Optional[str], name: str) -> List[ItemSpec]:
    html = net.get(url).text
    if mode == "hash":
        return page_fingerprint(url, html, name)
    if mode == "paths":
        return page_paths(url, html, match_prefix or "/")
    return page_links(url, html, match_prefix)


def fetch(kind: str, fetch_url: str, mode: Optional[str], match_prefix: Optional[str], name: str) -> List[ItemSpec]:
    if kind == FEED:
        return fetch_feed(fetch_url)
    if kind == ARXIV:
        return fetch_arxiv(fetch_url)
    if kind == OPENALEX:
        return fetch_openalex(fetch_url)
    if kind == PAGE:
        return fetch_page(fetch_url, mode, match_prefix, name)
    raise FetchError(f"kind {kind!r} is not fetched")
