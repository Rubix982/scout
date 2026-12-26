"""What the watch stores: sources it follows and the items they produce."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional

# kind: how a source is fetched.
FEED = "feed"  # RSS or Atom
ARXIV = "arxiv"  # an arXiv API search
OPENALEX = "openalex"  # through OpenAlex: an author's works (A... id) or the works citing a paper (W... id)
PAGE = "page"  # a page with no feed: new links (mode "links") or changed text ("hash")
PASTED = "pasted"  # links pasted by hand; never fetched

KINDS = (FEED, ARXIV, OPENALEX, PAGE, PASTED)


@dataclass
class SourceSpec:
    kind: str
    name: str
    url: str
    fetch_url: Optional[str] = None
    mode: Optional[str] = None
    match_prefix: Optional[str] = None
    focused: bool = False
    topic: Optional[str] = None  # the field an item falls under when no topic term matches
    priority: bool = False  # followed closely: always in the note, and a notification
    why: Optional[str] = None
    via: Optional[str] = None

    @property
    def source_id(self) -> str:
        return source_id_for(self.name, self.fetch_url or self.url)


@dataclass
class ItemSpec:
    key: str  # stable within its source: a feed entry id, a URL, an arXiv id
    url: Optional[str]
    title: str
    summary: str = ""
    authors: List[str] = field(default_factory=list)
    published_at: Optional[datetime] = None

    def item_id(self, source_id: str) -> str:
        return hashlib.sha1(f"{source_id}\n{self.key}".encode()).hexdigest()


def slug(text: str, limit: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:limit].rstrip("-") or "source"


def source_id_for(name: str, url: str) -> str:
    return f"{slug(name)}-{hashlib.sha1(url.encode()).hexdigest()[:6]}"
