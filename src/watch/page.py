"""Read what the watch needs from an HTML page, with the standard library.

Feed links (<link rel="alternate">), anchors with their text, the title and
description, and the visible text (for pages watched by a change in their text).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin

_FEED_TYPES = ("application/rss+xml", "application/atom+xml")
_META_KEYS = (
    "og:title",
    "og:description",
    "og:site_name",
    "og:type",
    "description",
    "citation_title",
    "article:published_time",
    "citation_publication_date",
)


@dataclass
class Page:
    feeds: List[str] = field(default_factory=list)
    links: List[Tuple[str, str]] = field(default_factory=list)
    title: str = ""
    meta: Dict[str, str] = field(default_factory=dict)
    text: str = ""

    @property
    def best_title(self) -> str:
        return (
            self.meta.get("citation_title")
            or self.meta.get("og:title")
            or " ".join(self.title.split())
        )

    @property
    def description(self) -> str:
        return self.meta.get("og:description") or self.meta.get("description") or ""

    @property
    def site_name(self) -> Optional[str]:
        return self.meta.get("og:site_name")


class _Reader(HTMLParser):
    def __init__(self, base: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base = base
        self.page = Page()
        self._href: Optional[str] = None
        self._anchor_text: List[str] = []
        self._in_title = False
        self._skip_depth = 0
        self._text: List[str] = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag in ("script", "style", "noscript"):
            self._skip_depth += 1
        elif tag == "link":
            rel = a.get("rel", "").lower()
            if "alternate" in rel and a.get("type", "").lower() in _FEED_TYPES and a.get("href"):
                self.page.feeds.append(urljoin(self.base, a["href"]))
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key in _META_KEYS and a.get("content"):
                self.page.meta.setdefault(key, a["content"].strip())
        elif tag == "a" and a.get("href"):
            self._href = urljoin(self.base, a["href"])
            self._anchor_text = []
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip_depth:
            self._skip_depth -= 1
        elif tag == "a" and self._href is not None:
            text = " ".join("".join(self._anchor_text).split())
            self.page.links.append((self._href, text))
            self._href = None
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._skip_depth:
            return
        if self._href is not None:
            self._anchor_text.append(data)
        if self._in_title:
            self.page.title += data
        self._text.append(data)

    def close(self):
        super().close()
        self.page.text = " ".join(" ".join(self._text).split())


def read(html: str, base: str) -> Page:
    reader = _Reader(base)
    reader.feed(html)
    reader.close()
    return reader.page


_TAG = re.compile(r"<[^>]+>")


def strip_html(text: str) -> str:
    """Plain text from a feed summary that may hold HTML."""
    if not text:
        return ""
    reader = _Reader("")
    reader.feed(text)
    reader.close()
    plain = reader.page.text or _TAG.sub(" ", text)
    return " ".join(plain.split())
