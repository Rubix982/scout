"""The topics the watch ranks by, and the default sources, from seeds.toml."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.watch.models import SourceSpec

SEEDS_PATH = Path(__file__).with_name("seeds.toml")

TITLE_WEIGHT = 3
SUMMARY_WEIGHT = 1


@dataclass
class Topic:
    key: str
    label: str
    terms: List[Tuple[str, "re.Pattern[str]"]]


def _pattern(term: str) -> "re.Pattern[str]":
    if term.endswith("*"):
        return re.compile(r"\b" + re.escape(term[:-1]) + r"\w*", re.I)
    if term.isupper() or (term[:-1].isupper() and term.endswith("s")):
        return re.compile(r"\b" + re.escape(term) + r"\b")
    return re.compile(r"\b" + re.escape(term) + r"s?\b", re.I)


def folded(text: str) -> str:
    """Text with case removed at least as widely as re.I removes it."""
    return text.casefold().replace("i\u0307", "i").replace("\u0131", "i")


@lru_cache(maxsize=None)
def stem(term: str) -> str:
    """What any match of the term's pattern contains, folded. Looking for it first is many
    times faster than the pattern on a long page, and most terms are in no given page."""
    return folded(term.removesuffix("*"))


def load_seeds(path: Path = SEEDS_PATH) -> dict:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def load_topics(seeds: Optional[dict] = None) -> List[Topic]:
    seeds = seeds or load_seeds()
    return [
        Topic(key, spec["label"], [(t, _pattern(t)) for t in spec["terms"]])
        for key, spec in seeds.get("topics", {}).items()
    ]


def seed_sources(seeds: Optional[dict] = None) -> List[SourceSpec]:
    seeds = seeds or load_seeds()
    out = []
    for s in seeds.get("source", []):
        out.append(
            SourceSpec(
                kind=s["kind"],
                name=s["name"],
                url=s["url"],
                fetch_url=s.get("fetch_url") or s["url"],
                mode=s.get("mode"),
                match_prefix=s.get("match_prefix"),
                focused=bool(s.get("focused", False)),
                topic=s.get("topic"),
                priority=bool(s.get("priority", False)),
            )
        )
    return out


def note_settings(seeds: Optional[dict] = None) -> dict:
    seeds = seeds or load_seeds()
    settings = {"author": None, "tag": "field-notes", "keep": 10, "per_source": 3}
    settings.update(seeds.get("note", {}))
    return settings


def score(title: str, summary: str, topics: List[Topic]) -> Tuple[int, Dict[str, int], List[str]]:
    """(total, per-topic scores, matched terms) for one item."""
    title = title or ""
    summary = summary or ""
    per_topic: Dict[str, int] = {}
    matched: List[str] = []
    for topic in topics:
        points = 0
        for term, pattern in topic.terms:
            if pattern.search(title):
                points += TITLE_WEIGHT
                matched.append(term)
            elif pattern.search(summary):
                points += SUMMARY_WEIGHT
                matched.append(term)
        if points:
            per_topic[topic.key] = points
    return sum(per_topic.values()), per_topic, matched
