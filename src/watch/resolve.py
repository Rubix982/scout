"""Turn a pasted link into something Scout can follow.

A link can give a source to follow (a blog's feed, an author, a page to watch),
an item to save for the next note (a paper or a post), both, or neither. Neither
happens for sites Scout must not read automatically: LinkedIn, X and Google
Scholar. For those it says what to add instead.

`classify` decides from the URL alone, with no network, so it can be tested.
`resolve` then does the fetching the plan needs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse

import feedparser

from src.watch import fetch, net, page
from src.watch.models import FEED, OPENALEX, PAGE, ItemSpec, SourceSpec

_ARXIV_ID = re.compile(r"(\d{4}\.\d{4,5})")
_OPENALEX_AUTHOR = re.compile(r"\b(A\d{6,})\b", re.I)
_COMMON_FEED_PATHS = ("/feed", "/feed.xml", "/rss.xml", "/atom.xml", "/index.xml", "/rss", "/feed/")
_TRACKING_PREFIXES = ("utm_", "mc_")
_TRACKING_NAMES = {"trk", "trackingid", "lipi", "ref", "ref_src", "fbclid", "gclid", "si"}

LINKEDIN_HINT = (
    "LinkedIn can't be followed: its terms forbid reading it automatically. "
    "If this is a person, add their public work instead: "
    "`scout watch add-author \"Their Name\"`, their own site, or their GitHub."
)
X_HINT = "X needs a login to read. Add the person's site, GitHub or papers instead."
SCHOLAR_HINT = (
    "Google Scholar doesn't allow automated reading. "
    "Use `scout watch add-author \"Their Name\"`, which follows their papers through OpenAlex."
)


@dataclass
class Plan:
    """What a URL looks like before any fetching."""

    action: str  # untracked | lnkd | arxiv_paper | arxiv_author | openalex | github_repo
    #             github_user | substack | medium | youtube_channel | generic
    url: str
    value: Optional[str] = None  # an id or handle the action needs
    hint: str = ""


@dataclass
class Resolved:
    source: Optional[SourceSpec] = None
    item: Optional[ItemSpec] = None
    message: str = ""


def normalise(url: str) -> str:
    url = url.strip().strip("<>").strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    parsed = urlparse(url)
    query = [
        (k, v)
        for k, v in parse_qsl(parsed.query)
        if not k.lower().startswith(_TRACKING_PREFIXES) and k.lower() not in _TRACKING_NAMES
    ]
    return parsed._replace(query=urlencode(query), fragment="").geturl()


def classify(url: str) -> Plan:
    url = normalise(url)
    parsed = urlparse(url)
    host = parsed.netloc.lower().removeprefix("www.").removeprefix("m.")
    parts = [p for p in parsed.path.split("/") if p]

    if host == "lnkd.in":
        return Plan("lnkd", url)
    if host.endswith("linkedin.com"):
        return Plan("untracked", url, hint=LINKEDIN_HINT)
    if host in ("x.com", "twitter.com", "mobile.twitter.com"):
        return Plan("untracked", url, hint=X_HINT)
    if host.startswith("scholar.google."):
        return Plan("untracked", url, hint=SCHOLAR_HINT)

    if host in ("arxiv.org", "export.arxiv.org", "alphaxiv.org"):
        if parts and parts[0] == "a" and len(parts) > 1:
            return Plan("arxiv_author", url, value=parts[1].removesuffix(".atom"))
        match = _ARXIV_ID.search(parsed.path)
        if match:
            return Plan("arxiv_paper", url, value=match.group(1))
    if host == "huggingface.co" and parts[:1] == ["papers"] and len(parts) > 1:
        match = _ARXIV_ID.search(parts[1])
        if match:
            return Plan("arxiv_paper", url, value=match.group(1))

    if host in ("openalex.org", "api.openalex.org"):
        match = _OPENALEX_AUTHOR.search(parsed.path)
        if match:
            return Plan("openalex", url, value=match.group(1).upper())

    if host == "github.com" and parts:
        if len(parts) >= 2:
            return Plan("github_repo", url, value=f"{parts[0]}/{parts[1]}")
        return Plan("github_user", url, value=parts[0])

    if host.endswith(".substack.com"):
        return Plan("substack", url, value=host)
    if host == "medium.com" and parts and parts[0].startswith("@"):
        return Plan("medium", url, value=parts[0])
    if host == "youtube.com":
        if parts[:1] == ["channel"] and len(parts) > 1:
            return Plan("youtube_channel", url, value=parts[1])
        return Plan(
            "untracked",
            url,
            hint="For YouTube, paste the channel's /channel/UC... address (shown under the "
            "channel's About, Share channel, Copy channel ID).",
        )

    return Plan("generic", url)


def _feed_entries(url: str) -> Tuple[int, str]:
    """(entry count, feed title) for a URL, or (0, '') when it is not a feed."""
    try:
        content = net.get(url).content
    except Exception:
        return 0, ""
    parsed = feedparser.parse(content)
    return len(parsed.entries), parsed.feed.get("title", "") if parsed.entries else ""


def _follow_lnkd(url: str) -> str:
    """Where a LinkedIn short link points. One request, the same as a click."""
    response = net.get(url)
    if "linkedin.com" not in urlparse(response.url).netloc and "lnkd.in" not in response.url:
        return response.url
    for href, _text in page.read(response.text, response.url).links:
        host = urlparse(href).netloc
        if href.startswith("http") and "linkedin.com" not in host and "lnkd.in" not in host:
            return href
    raise ValueError("could not find where this lnkd.in link goes; open it and paste the address")


def _looks_like_article(url: str, found: page.Page) -> bool:
    parts = [p for p in urlparse(url).path.split("/") if p]
    if found.meta.get("og:type", "").lower() == "article":
        return True
    if len(parts) >= 2:
        return True
    return bool(parts) and parts[-1].count("-") >= 3


def _page_item(url: str, found: page.Page) -> ItemSpec:
    return ItemSpec(
        key=url,
        url=url,
        title=found.best_title or url,
        summary=found.description[:fetch.SUMMARY_CHARS],
    )


def _resolve_generic(url: str, why: Optional[str], via: Optional[str]) -> Resolved:
    response = net.get(url)
    url = response.url
    content_type = response.headers.get("content-type", "")
    if "xml" in content_type or "rss" in content_type or "atom" in content_type:
        parsed = feedparser.parse(response.content)
        if parsed.entries:
            name = parsed.feed.get("title") or urlparse(url).netloc
            return Resolved(
                source=SourceSpec(FEED, name, url, fetch_url=url, why=why, via=via),
                message=f"feed with {len(parsed.entries)} entries",
            )

    found = page.read(response.text, url)
    is_article = _looks_like_article(url, found)
    item = _page_item(url, found) if is_article else None
    site_root = f"{urlparse(url).scheme}://{urlparse(url).netloc}/"
    name = found.site_name or urlparse(url).netloc.removeprefix("www.")

    candidates: List[str] = list(found.feeds)
    if not candidates and is_article:
        try:
            candidates = page.read(net.get(site_root).text, site_root).feeds
        except Exception:
            candidates = []
    candidates += [urljoin(site_root, p) for p in _COMMON_FEED_PATHS]
    for candidate in dict.fromkeys(candidates):
        count, title = _feed_entries(candidate)
        if count:
            return Resolved(
                source=SourceSpec(FEED, title or name, url, fetch_url=candidate, why=why, via=via),
                item=item,
                message=f"followed through its feed ({count} entries)",
            )

    # No feed. Watch a listing page for new links: the article's parent, or the page itself.
    watch_url = url
    prefix: Optional[str] = None
    if is_article:
        parent = urlparse(url).path.rstrip("/").rsplit("/", 1)[0] + "/"
        watch_url = urljoin(site_root, parent)
        prefix = parent if parent != "/" else None
    try:
        html = net.get(watch_url).text
    except Exception:
        watch_url, prefix, html = url, None, response.text
    links = fetch.page_links(watch_url, html, prefix)
    mode = "links" if len(links) >= 3 else "hash"
    how = f"watched for new links ({len(links)} now)" if mode == "links" else "watched for changes to its text"
    return Resolved(
        source=SourceSpec(PAGE, name, watch_url, fetch_url=watch_url, mode=mode, match_prefix=prefix, why=why, via=via),
        item=item,
        message=f"no feed found; {how}",
    )


def resolve(url: str, why: Optional[str] = None, via: Optional[str] = None) -> Resolved:
    plan = classify(url)

    if plan.action == "lnkd":
        target = _follow_lnkd(plan.url)
        resolved = resolve(target, why=why, via=via or plan.url)
        resolved.message = f"{target}: {resolved.message}"
        return resolved

    if plan.action == "untracked":
        return Resolved(message=plan.hint)

    if plan.action == "arxiv_paper":
        item = fetch.arxiv_paper(plan.value)
        if item is None:
            return Resolved(message=f"arXiv has no paper {plan.value}")
        return Resolved(item=item, message="paper saved for the next note")

    if plan.action == "arxiv_author":
        feed_url = f"https://arxiv.org/a/{plan.value}.atom"
        count, title = _feed_entries(feed_url)
        if not count:
            return Resolved(message=f"arXiv author page {plan.value} has no feed")
        return Resolved(
            source=SourceSpec(FEED, title or f"arXiv: {plan.value}", plan.url, fetch_url=feed_url, why=why, via=via),
            message=f"arXiv author feed ({count} papers)",
        )

    if plan.action == "openalex":
        author = net.get(f"https://api.openalex.org/authors/{plan.value}").json()
        return Resolved(
            source=SourceSpec(OPENALEX, author.get("display_name", plan.value), plan.url, fetch_url=plan.value, why=why, via=via),
            message=f"author with {author.get('works_count', '?')} works in OpenAlex",
        )

    if plan.action == "github_repo":
        for suffix in ("releases.atom", "commits.atom"):
            feed_url = f"https://github.com/{plan.value}/{suffix}"
            count, _title = _feed_entries(feed_url)
            if count:
                what = "releases" if suffix.startswith("releases") else "commits"
                return Resolved(
                    source=SourceSpec(FEED, f"GitHub: {plan.value}", plan.url, fetch_url=feed_url, why=why, via=via),
                    message=f"followed through its {what}",
                )
        return Resolved(message=f"GitHub repository {plan.value} has no public releases or commits feed")

    if plan.action == "github_user":
        feed_url = f"https://github.com/{plan.value}.atom"
        return Resolved(
            source=SourceSpec(FEED, f"GitHub: {plan.value}", plan.url, fetch_url=feed_url, why=why, via=via),
            message="followed through their public GitHub activity",
        )

    if plan.action in ("substack", "medium", "youtube_channel"):
        feed_url = {
            "substack": f"https://{plan.value}/feed",
            "medium": f"https://medium.com/feed/{plan.value}",
            "youtube_channel": f"https://www.youtube.com/feeds/videos.xml?channel_id={plan.value}",
        }[plan.action]
        count, title = _feed_entries(feed_url)
        if not count:
            return Resolved(message=f"no feed at {feed_url}")
        item = None
        if plan.action != "youtube_channel" and len([p for p in urlparse(plan.url).path.split("/") if p]) >= 2:
            found = page.read(net.get(plan.url).text, plan.url)
            item = _page_item(plan.url, found)
        return Resolved(
            source=SourceSpec(FEED, title or plan.value, plan.url, fetch_url=feed_url, why=why, via=via),
            item=item,
            message=f"followed through its feed ({count} entries)",
        )

    return _resolve_generic(plan.url, why, via)


def search_authors(name: str, limit: int = 5) -> List[dict]:
    """Candidate authors for a name, from OpenAlex, most relevant first."""
    results = net.get(
        "https://api.openalex.org/authors", params={"search": name, "per-page": str(limit)}
    ).json().get("results", [])
    out = []
    for a in results:
        institutions = [i.get("display_name") for i in (a.get("last_known_institutions") or [])]
        topics = [t.get("display_name") for t in (a.get("topics") or [])[:3]]
        out.append(
            {
                "id": a["id"].rsplit("/", 1)[-1],
                "name": a.get("display_name"),
                "works": a.get("works_count", 0),
                "institution": institutions[0] if institutions else "",
                "topics": topics,
            }
        )
    return out
