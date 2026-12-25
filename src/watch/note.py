"""Draft a dated note from what came in.

The draft keeps a handful of items (pasted ones first, then by topic score) and
sets the rest aside for good, so nothing piles up. It is written for the Open
Concept Lab blog (MDX with front matter) and starts as `draft: true`; each kept
item has a place for a depth word and a line in your own words.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.watch import store
from src.watch.models import PASTED
from src.watch.topics import Topic, load_seeds, load_topics, note_settings, score

FOCUSED_BONUS = 2
SUMMARY_CHARS = 320
OTHER = "other"

KEEP_ONE = "{/* keep one */}"
YOUR_LINE = "{/* Your line: what caught you, and why. */}"


@dataclass
class Ranked:
    candidate: store.Candidate
    total: int
    per_topic: Dict[str, int]
    matched: List[str]

    @property
    def rank_value(self) -> int:
        return self.total + (FOCUSED_BONUS if self.candidate.focused else 0)

    @property
    def topic(self) -> str:
        if self.per_topic:
            return max(self.per_topic.items(), key=lambda kv: kv[1])[0]
        return self.candidate.source_topic or OTHER


@dataclass
class Selection:
    saved: List[Ranked] = field(default_factory=list)
    followed: List[Ranked] = field(default_factory=list)
    kept: List[Ranked] = field(default_factory=list)
    set_aside: List[Ranked] = field(default_factory=list)


def select(cands: List[store.Candidate], topics: List[Topic], keep: int, per_source: int) -> Selection:
    sel = Selection()
    ranked = []
    for c in cands:
        total, per_topic, matched = score(c.title, c.summary, topics)
        r = Ranked(c, total, per_topic, matched)
        if c.kind == PASTED:
            sel.saved.append(r)
        elif c.priority:
            sel.followed.append(r)
        elif total > 0 or c.focused:
            ranked.append(r)
        else:
            sel.set_aside.append(r)
    ranked.sort(
        key=lambda r: (r.rank_value, r.candidate.published_at or r.candidate.first_seen_at),
        reverse=True,
    )
    # Each field takes a turn, best item first, so one busy field cannot fill the note.
    queues: Dict[str, List[Ranked]] = defaultdict(list)
    for r in ranked:
        queues[r.topic].append(r)
    fields = [t.key for t in topics]
    sel.followed.sort(key=lambda r: r.candidate.published_at or r.candidate.first_seen_at, reverse=True)
    seen = {norm_url(r.candidate.url) for r in sel.saved} | {norm_title(r.candidate.title) for r in sel.saved}
    followed = []
    for r in sel.followed:
        keys = {norm_url(r.candidate.url), norm_title(r.candidate.title)}
        if keys & seen:
            sel.set_aside.append(r)  # the same post from a second feed
        else:
            followed.append(r)
            seen.update(keys)
    sel.followed = followed
    per_source_count: Dict[str, int] = defaultdict(int)

    def take_from(queue: List[Ranked]) -> bool:
        while queue and len(sel.kept) < keep:
            r = queue.pop(0)
            keys = {norm_url(r.candidate.url), norm_title(r.candidate.title)}
            if keys & seen or per_source_count[r.candidate.source_id] >= per_source:
                sel.set_aside.append(r)
                continue
            sel.kept.append(r)
            seen.update(keys)
            per_source_count[r.candidate.source_id] += 1
            return True
        return False

    # Fields take turns; items that fit no field only fill places left over.
    while len(sel.kept) < keep and any(queues.get(k) for k in fields):
        for key in fields:
            take_from(queues.get(key, []))
    while len(sel.kept) < keep and take_from(queues.get(OTHER, [])):
        pass
    for key in fields + [OTHER]:
        sel.set_aside.extend(queues.get(key, []))
    return sel


def norm_title(title: str) -> str:
    """A title without bracketed asides, case or punctuation, to catch cross-posts."""
    t = re.sub(r"[\[(][^\])]*[\])]", " ", title or "")
    return "title:" + re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def norm_url(url: Optional[str]) -> str:
    return (url or "").lower().rstrip("/").replace("http://", "https://").replace("://www.", "://")


# --- rendering ------------------------------------------------------------------


def mdx_text(text: str) -> str:
    """Text that MDX will not read as JSX or an expression."""
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("{", "&#123;")
        .replace("}", "&#125;")
    )


def mdx_link_text(text: str) -> str:
    return mdx_text(text).replace("[", "\\[").replace("]", "\\]")


def mdx_url(url: str) -> str:
    return (url or "").replace(" ", "%20").replace("(", "%28").replace(")", "%29")


def join_names(names: List[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def long_date(d) -> str:
    return f"{d.day} {d:%B %Y}"


def trim(text: str, limit: int = SUMMARY_CHARS) -> str:
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "…"


def author_line(authors: str) -> str:
    names = [a.strip() for a in (authors or "").split(",") if a.strip()]
    if len(names) > 3:
        return ", ".join(names[:3]) + " et al."
    return ", ".join(names)


def render_item(r: Ranked) -> str:
    c = r.candidate
    title = mdx_link_text(c.title)
    heading = f"#### [{title}]({mdx_url(c.url)})" if c.url else f"#### {title}"
    when = c.published_at or c.first_seen_at
    meta = [mdx_text(c.source_name if c.kind != PASTED else "Saved by hand")]
    if when:
        meta.append(long_date(when))
    if c.authors:
        meta.append(mdx_text(author_line(c.authors)))
    lines = [heading, "", " · ".join(meta), ""]
    if c.summary:
        lines += [f"> {mdx_text(trim(c.summary))}", ""]
    lines += [f"Depth: read · ran · checked {KEEP_ONE}", ""]
    if c.why:
        lines += ["{/* You saved it because: " + c.why.replace("*/", "* /") + " */}"]
    lines += [YOUR_LINE, ""]
    return "\n".join(lines)


def render(day: date, sel: Selection, topics: List[Topic], settings: dict, considered: int, n_sources: int) -> str:
    labels = {t.key: t.label for t in topics}
    labels[OTHER] = "Other"
    kept_total = len(sel.saved) + len(sel.followed) + len(sel.kept)
    front = [
        "---",
        f"slug: field-notes-{day.isoformat()}",
        f'title: "Field notes, {long_date(day)}"',
    ]
    if settings.get("author"):
        front.append(f"authors: [{settings['author']}]")
    front += [
        f"tags: [{settings.get('tag', 'field-notes')}]",
        f"date: {day.isoformat()}",
        "draft: true",
        "---",
        "",
    ]
    body = [
        "{/* Drafted by Scout from "
        f"{considered} new items across {n_sources} sources: {kept_total} kept, "
        f"{len(sel.set_aside)} set aside.",
        "   To finish: under each item keep one depth word (read, ran or checked) and write",
        "   a line of your own, or delete the item. Remove `draft: true` once approved. */}",
        "",
        "## What I worked on",
        "",
        "{/* A line or two in your own words, or delete this section. */}",
        "",
        "## What came in",
        "",
    ]
    if sel.saved:
        body += ["### Saved by hand", ""]
        body += [render_item(r) for r in sel.saved]
    if sel.followed:
        names = list(dict.fromkeys(r.candidate.source_name for r in sel.followed))
        body += [f"### From {join_names(names)}", ""]
        body += [render_item(r) for r in sel.followed]
    groups: Dict[str, List[Ranked]] = defaultdict(list)
    for r in sel.kept:
        groups[r.topic].append(r)
    order = [t.key for t in topics] + [OTHER]
    for key in order:
        if groups.get(key):
            body += [f"### {labels[key]}", ""]
            body += [render_item(r) for r in groups[key]]
    if not sel.saved and not sel.followed and not sel.kept:
        body += ["Nothing new today.", ""]
    return "\n".join(front + body).rstrip() + "\n"


def notes_dir() -> Path:
    path = store.data_dir() / "notes"
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class DraftResult:
    path: Path
    created: bool
    considered: int = 0
    kept: int = 0
    set_aside: int = 0


def draft(day: Optional[date] = None, force: bool = False, keep: Optional[int] = None) -> DraftResult:
    store.ensure()
    day = day or date.today()
    path = notes_dir() / f"{day.isoformat()}.md"
    if path.exists() and not force:
        return DraftResult(path, created=False)
    if force:
        store.unmark_day(day)

    seeds = load_seeds()
    topics = load_topics(seeds)
    settings = note_settings(seeds)
    cands = store.candidates(up_to=datetime.now())
    sel = select(cands, topics, keep=keep or int(settings["keep"]), per_source=int(settings["per_source"]))
    n_sources = len({c.source_id for c in cands})
    path.write_text(render(day, sel, topics, settings, len(cands), n_sources), encoding="utf-8")

    kept = sel.saved + sel.followed + sel.kept
    store.mark_noted([r.candidate.item_id for r in kept], day, in_note=True)
    store.mark_noted([r.candidate.item_id for r in sel.set_aside], day, in_note=False)
    return DraftResult(path, True, len(cands), len(kept), len(sel.set_aside))


_ITEM_HEADING = re.compile(r"^#### ", re.M)


def unfinished(text: str) -> Tuple[int, int, int]:
    """(items, items still missing a depth word, items still missing your line)."""
    items = len(_ITEM_HEADING.findall(text))
    return items, text.count(KEEP_ONE), text.count(YOUR_LINE)
