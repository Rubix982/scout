"""Organisation names and web addresses: making two mentions of one organisation meet.

A funder writes "Goodfire", another "Goodfire AI", a third links goodfire.ai, and
the organisation's own site lives at goodfire.com. `norm_name` and `site_domain`
reduce those to keys that compare equal; `looks_like_org` keeps grants to people
out of Scout altogether.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

_SECOND_LEVEL = {"co", "com", "org", "ac", "gov", "edu", "net", "or", "ne"}

# Links that are never a funded organisation's own site.
NOT_AN_ORGANISATION = {
    "twitter.com", "x.com", "linkedin.com", "facebook.com", "instagram.com", "youtube.com",
    "youtu.be", "medium.com", "github.com", "apple.com", "google.com", "substack.com",
    "tiktok.com", "threads.net", "spotify.com", "vimeo.com", "bsky.app", "crunchbase.com",
    "wikipedia.org", "bloomberg.com", "techcrunch.com", "forbes.com", "wsj.com", "nytimes.com",
    "cnbc.com", "fortune.com", "reuters.com", "businessinsider.com", "barrons.com",
    "theinformation.com", "axios.com", "venturebeat.com", "calendly.com", "greenhouse.io",
    "lever.co", "ashbyhq.com", "workable.com", "typeform.com", "hubspot.com", "gstatic.com",
    "googleapis.com", "cloudflare.com", "jsdelivr.net", "wp.com", "wordpress.org", "w3.org",
    "schema.org", "sanity.io", "webflow.com", "framer.com", "squarespace.com", "vercel.app",
    "imgix.net", "cloudinary.com", "cloudfront.net", "amazonaws.com", "mailchimp.com",
    "eepurl.com", "list-manage.com", "goo.gl", "bit.ly", "lnkd.in", "t.co", "notion.site",
    "docs.google.com", "airtable.com", "zoom.us", "eventbrite.com", "luma.com", "lu.ma",
}


def clean(text: Optional[str]) -> str:
    return " ".join(html.unescape(text or "").split())


def site_domain(url_or_host: Optional[str]) -> Optional[str]:
    """The registrable part of an address: https://www.goodfire.ai/x -> goodfire.ai,
    team.example.co.uk -> example.co.uk."""
    if not url_or_host:
        return None
    host = urlparse(url_or_host).netloc if "//" in url_or_host else url_or_host.split("/")[0]
    host = host.lower().split("@")[-1].split(":")[0].strip(".")
    if not host or "." not in host:
        return None
    parts = host.split(".")
    if len(parts) > 2 and parts[-2] in _SECOND_LEVEL and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def not_an_organisation(domain: Optional[str]) -> bool:
    return not domain or any(domain == d or domain.endswith("." + d) for d in NOT_AN_ORGANISATION)


_LEGAL = re.compile(
    r"\b(inc|incorporated|llc|ltd|limited|corp|corporation|co|gmbh|pbc|plc|sas|ag|bv|the)\b\.?", re.I
)
_TRAILING = re.compile(r"(\s+(ai|labs?|hq|technologies|technology|inc))+$", re.I)


def norm_name(name: Optional[str]) -> str:
    """'Goodfire AI', 'Goodfire, Inc.' and 'goodfire.ai' -> 'goodfire'."""
    s = clean(name).lower()
    s = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", s)          # "(AFFINE)", "[Technical Research]"
    s = re.sub(r"\.(ai|com|io|org|xyz|co|dev|tech|net)\b", " ", s)
    s = s.replace("&", " and ")
    s = _LEGAL.sub(" ", s)
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = _TRAILING.sub("", " ".join(s.split()))
    return s.replace(" ", "")


def name_from_domain(domain: str) -> str:
    """anthropic.com -> Anthropic: a stand-in until the organisation's own site names it."""
    label = domain.split(".")[0]
    return label[:1].upper() + label[1:]


def display_name(name: str) -> str:
    """Federal records shout ('DUKE UNIVERSITY'); say it in ordinary case."""
    name = clean(name)
    if name.isupper() and len(name) > 4:
        small = {"of", "and", "the", "for", "at", "in", "on"}
        words = [w.capitalize() if w.lower() not in small or i == 0 else w.lower()
                 for i, w in enumerate(name.lower().split())]
        name = " ".join(w.upper() if w.rstrip(",.") in {"Llc", "Usa", "Ai", "Mit", "Ucla"} else w for w in words)
    return name


# A grantee is kept only when its name says it is an organisation. Grant lists that
# mix people and organisations (the Long-Term Future Fund's, for one) name the people;
# Scout keeps no one's name, so anything that reads like a person's name is left out.
_ORG_WORDS = re.compile(
    r"\b(institute|institution|lab|labs|laborator\w*|foundation|fund|funds|inc|llc|ltd|limited|gmbh|"
    r"corp\w*|company|universit\w*|college|school|cent(er|re)|society|association|network|project|"
    r"initiative|alliance|collective|group|council|organi[sz]ation|research|academy|program\w*|"
    r"conference|workshop|camp|club|forum|journal|press|media|studio|coalition|trust|partners|"
    r"ventures|fellowship|hub|commons|consortium|agency|summit|charity|campaign|podcast|newsletter|"
    r"magazine|platform|systems|technolog\w*|solutions|governance|safety|alignment|evals?|"
    r"futures?|impact|infrastructure|incubator|accelerator|course|bootcamp|retreat|hackathon|"
    r"community|union|league|observatory|exchange|museum|library|archive|database|software|"
    r"festival|series|prize|award|grants?|office|department|ministry|board)\b",
    re.I,
)


def looks_like_org(name: Optional[str]) -> bool:
    name = clean(name)
    if not name:
        return False
    if _ORG_WORDS.search(name):
        return True
    if re.search(r"\b[A-Z]{2,}\b", name):               # an acronym: MATS, CAIS, FAR AI
        return True
    return bool(re.search(r"\.(org|com|ai|io|net)\b|&|\d", name))


# Some grant lists put people among organisations under one heading ("Organization").
# A grantee is read as a person when its name has the shape of one (two or three
# capitalised words, no word an organisation would use) and either starts with a common
# first name or ends in a word that is not an English word. This keeps "Rethink
# Priorities" and "Longview Philanthropy" and drops "John Wentworth"; a few small
# organisations with name-like names are dropped too, which is the safer mistake.
DICTIONARY = Path("/usr/share/dict/words")
FIRST_NAMES = Path("/usr/share/dict/propernames")
_PERSON_SHAPE = re.compile(r"^[A-Z][a-z]+(?:[ -][A-Z][a-z]+){1,2}$")
_word_lists: Optional[tuple] = None


def _lists() -> tuple:
    global _word_lists
    if _word_lists is None:
        try:
            words = {w.strip() for w in DICTIONARY.read_text().split() if w.islower()}
            first = {w.strip() for w in FIRST_NAMES.read_text().split()}
        except OSError:          # no word lists on this machine: every name-shaped grantee is a person
            words, first = set(), set()
        _word_lists = (words, first)
    return _word_lists


def _is_word(w: str, words: set) -> bool:
    w = w.lower()
    forms = {w, w[:-1] if w.endswith("s") else w, w[:-3] + "y" if w.endswith("ies") else w,
             w[:-3] + "e" if w.endswith("ing") else w, w[:-3] if w.endswith("ing") else w,
             w[3:] if w.startswith("bio") else w}
    return bool(forms & words)


def looks_like_person(name: Optional[str]) -> bool:
    name = clean(name)
    if re.search(r"\bc/o\b", name, re.I):
        return True                                       # "Jane Doe c/o Some Org"
    if looks_like_org(name) or not _PERSON_SHAPE.match(name) or name.startswith("The "):
        return False
    words, first = _lists()
    parts = re.split(r"[ -]", name)
    return parts[0] in first or not _is_word(parts[-1], words)
