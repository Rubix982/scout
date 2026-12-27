"""Reading each funder's own list of what it funds.

Every reader turns a page or an API answer into `Grant` rows: an organisation, and
what the funder says about the money (amount, round, year, purpose). The parsing
functions take text and return rows, so they are tested without the network; the
`fetch_*` functions around them do the reading.

Only organisations are kept. A grant to a person is dropped by the reader, before
anything is stored, and counted so the funder's line can say how many were left out.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from html.parser import HTMLParser
from typing import Callable, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

from src.funding.names import (
    clean,
    display_name,
    looks_like_org,
    looks_like_person,
    name_from_domain,
    norm_name,
    not_an_organisation,
    site_domain,
)


@dataclass
class Grant:
    recipient: str
    domain: Optional[str] = None       # the organisation's own site, when the funder links it
    detail_url: Optional[str] = None   # the funder's page about this grant or company
    amount_usd: Optional[float] = None
    amount_text: Optional[str] = None
    round: Optional[str] = None        # "SFF-2026", "2026 Q2", "Growth", an NSF programme
    year: Optional[int] = None
    award_date: Optional[str] = None   # YYYY-MM-DD
    purpose: Optional[str] = None      # what the money is for, or what the company does, in the funder's words
    about: Optional[str] = None        # a longer text (an award abstract), read for topics
    kind: Optional[str] = None         # company / nonprofit / university / organisation
    ref: Optional[str] = None          # the funder's own id for the grant

    def grant_id(self, funder_id: str) -> str:
        basis = self.ref or "|".join([norm_name(self.recipient) or (self.domain or ""), self.round or "",
                                      (self.purpose or "")[:80]])
        return hashlib.sha256(f"{funder_id}|{basis}".encode()).hexdigest()[:16]


@dataclass
class Reading:
    grants: List[Grant]
    left_out: int = 0                  # grants to people, dropped


def _university_or(name: str, otherwise: str) -> str:
    if re.search(r"universit|college|institute of technology|polytechnic|school of|regents of|trustees of|"
                 r"research foundation|georgia tech|\bsuny\b|\bcuny\b", name, re.I):
        return "university"
    return otherwise


def parse_amount(text: Optional[str]) -> Optional[float]:
    """'$4,000 and $26,000' -> 30000; '$338,000 +$16,000‡' -> 354000; '$1.2M' -> 1200000."""
    total, found = 0.0, False
    for number, unit in re.findall(r"\$\s?([\d,]+(?:\.\d+)?)\s*(k|m|mm|million|thousand)?\b", text or "", re.I):
        value = float(number.replace(",", ""))
        unit = unit.lower()
        value *= 1_000 if unit in ("k", "thousand") else 1_000_000 if unit in ("m", "mm", "million") else 1
        total, found = total + value, True
    return total if found else None


def _year(text: Optional[str]) -> Optional[int]:
    m = re.search(r"\b(19|20)\d{2}\b", text or "")
    return int(m.group(0)) if m else None


# --- tables ---------------------------------------------------------------------------


def _table_rows(page: str) -> List[List[str]]:
    rows = []
    for row in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", page):
        cells = re.findall(r"(?is)<t[dh][^>]*>(.*?)</t[dh]>", row)
        rows.append([clean(re.sub(r"<[^>]+>", " ", c)) for c in cells])
    return rows


def read_sff(page: str) -> Reading:
    """The Survival and Flourishing Fund's table of every recommendation, by round.
    'Organization' is the recipient; 'Receiving Charity' is often a fiscal sponsor, so
    it is not. A bracketed track ('[Technical Research]') is part of the purpose. A few
    recipients are people, named; they are left out (names.looks_like_person)."""
    rows = _table_rows(page)
    header = next((r for r in rows if "Organization" in r and "Amount" in r), None)
    if not header:
        raise ValueError("the recommendations table was not found on the page")
    col = {name: i for i, name in enumerate(header)}
    grants, left_out = [], 0
    for r in rows:
        if r is header or len(r) < len(header):
            continue
        org = r[col["Organization"]]
        track = re.findall(r"\[([^\]]+)\]", org)
        name = clean(re.sub(r"\[[^\]]*\]", "", org))
        if not name:
            continue
        if looks_like_person(name):                          # a few grants go to people by name
            left_out += 1
            continue
        rnd = r[col["Round"]]
        purpose = r[col.get("Purpose", -1)] if "Purpose" in col else ""
        if track and track[0] not in purpose:
            purpose = f"{purpose} ({track[0]})".strip()
        amount = r[col["Amount"]]
        grants.append(Grant(
            recipient=name, amount_usd=parse_amount(amount), amount_text=amount, round=rnd, year=_year(rnd),
            purpose=purpose or None, kind=_university_or(name, "nonprofit"),
        ))
    return Reading(grants, left_out)


def _next_data(page: str) -> dict:
    m = re.search(r'(?s)<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page)
    if not m:
        raise ValueError("the page carries no __NEXT_DATA__ block")
    return json.loads(m.group(1))


def read_eafunds(page: str, fund: str) -> Reading:
    """EA Funds' public grants list. Most of its grantees are people; those are left out."""
    grants, left_out = [], 0
    for g in _next_data(page)["props"]["pageProps"]["grantsList"]:
        if g.get("fund") != fund:
            continue
        name = clean(g.get("grantee"))
        if not looks_like_org(name):
            left_out += 1
            continue
        grants.append(Grant(
            recipient=name, amount_usd=g.get("amount"), round=g.get("round"), year=g.get("year"),
            purpose=clean(g.get("description")) or None, kind=_university_or(name, "nonprofit"), ref=g.get("id"),
        ))
    return Reading(grants, left_out)


# --- government award searches --------------------------------------------------------


def _us_date(text: Optional[str]) -> Optional[str]:
    try:
        return datetime.strptime(text or "", "%m/%d/%Y").date().isoformat()
    except ValueError:
        return None


def _company_or(name: str, otherwise: str) -> str:
    kind = _university_or(name, otherwise)               # "University Corporation for ..." is a university
    if kind == otherwise and re.search(r"\b(inc|llc|corp\w*|ltd|co|technologies|labs?|systems|solutions)\b\.?",
                                       name, re.I):
        return "company"
    return kind


def read_nsf(payload: dict, relevant: Callable[[str, str], bool]) -> Reading:
    """One page of NSF's award search. The search matches loosely (a phrase query finds
    astronomy grants), so an award is kept only when its own title and abstract are on
    the watch's topics (see view.relevance). The awardee is an institution; no
    investigator is read."""
    grants = []
    for a in payload.get("response", {}).get("award", []):
        title, abstract = clean(a.get("title")), clean(a.get("abstractText"))
        if not relevant(title, abstract):
            continue
        name = display_name(a.get("awardeeName") or "")
        start = _us_date(a.get("startDate")) or _us_date(a.get("date"))
        amount = a.get("fundsObligatedAmt") or a.get("estimatedTotalAmt")
        grants.append(Grant(
            recipient=name, detail_url=f"https://www.nsf.gov/awardsearch/showAward?AWD_ID={a.get('id')}",
            amount_usd=float(amount) if amount else None, round=clean(a.get("fundProgramName")) or None,
            year=int(start[:4]) if start else None, award_date=start, purpose=title, about=abstract[:2000] or None,
            kind=_company_or(name, "organisation"), ref=f"nsf:{a.get('id')}",
        ))
    return Reading(grants)


USASPENDING_FIELDS = ["Award ID", "Recipient Name", "Award Amount", "Awarding Agency", "Awarding Sub Agency",
                      "Description", "Start Date", "generated_internal_id"]


def read_usaspending(payload: dict, relevant: Callable[[str, str], bool]) -> Reading:
    """One page of USAspending's award search (federal contracts and grants)."""
    grants = []
    for a in payload.get("results", []):
        text = clean(a.get("Description"))
        if not relevant(text[:150], text[150:]):           # a federal award's title is the start of its description
            continue
        name = display_name(a.get("Recipient Name") or "")
        if not name or not looks_like_org(name) and len(name.split()) <= 3:
            continue                                       # a grant to a person, by name
        start = (a.get("Start Date") or "")[:10] or None
        agency = " / ".join(x for x in (a.get("Awarding Agency"), a.get("Awarding Sub Agency")) if x)
        internal = a.get("generated_internal_id")
        grants.append(Grant(
            recipient=name, detail_url=f"https://www.usaspending.gov/award/{internal}" if internal else None,
            amount_usd=a.get("Award Amount"), round=agency or None, year=int(start[:4]) if start else None,
            award_date=start, purpose=text[:300] or None, about=text[:2000] or None,
            kind=_company_or(name, "organisation"), ref=f"usaspending:{a.get('Award ID')}",
        ))
    return Reading(grants)


# --- portfolio pages --------------------------------------------------------------------


class _Anchors(HTMLParser):
    """Every <a>: its address, its label, the alt text of images in it, headings in it,
    and its text in the pieces the markup puts it in."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: List[dict] = []
        self._open: Optional[dict] = None
        self._skip = 0
        self._heading = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "noscript", "svg"):
            self._skip += 1
        elif tag == "a":
            self._open = {"href": a.get("href") or "", "label": a.get("aria-label") or a.get("title") or "",
                          "alts": [], "heads": [], "texts": []}
        elif self._open is not None:
            if tag == "img" and a.get("alt"):
                self._open["alts"].append(a["alt"])
            elif re.fullmatch(r"h[1-6]", tag):
                self._heading += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg"):
            self._skip = max(0, self._skip - 1)
        elif tag == "a" and self._open is not None:
            self.found.append(self._open)
            self._open, self._heading = None, 0
        elif re.fullmatch(r"h[1-6]", tag):
            self._heading = max(0, self._heading - 1)

    def handle_data(self, data):
        if self._open is None or self._skip:
            return
        text = clean(data)
        if text:
            self._open["texts"].append(text)
            if self._heading:
                self._open["heads"].append(text)


def anchors(page: str) -> List[dict]:
    p = _Anchors()
    p.feed(page)
    return p.found


_GENERIC = re.compile(
    r"^(website|visit( the)? (web)?site|go to website|learn more|read more|view( more| company| details)?|more|"
    r"see all|see more|portfolio|companies|all companies|details|open|link|home|press|news|jobs|careers|apply|"
    r"load more|show more|read the story|the story|next|previous|back|\W*)$", re.I)
_LABEL = [re.compile(p, re.I) for p in (
    r"^view (.+?) company details$", r"^open (.+)$", r"^learn more about (.+)$", r"^visit (.+?)(?:'s)? website$",
    r"^go to (.+?)(?:'s)? website$", r"^(.+?) logo$",
)]
_BAD_ALT = re.compile(r"\b(logo|headshot|photo|image|icon|screenshot|arrow)\b|\.(png|jpe?g|svg|webp)$", re.I)


def _name_in(a: dict, *, single_text_only: bool = False) -> Optional[str]:
    label = clean(a["label"])
    for pattern in _LABEL:
        m = pattern.match(label)
        if m and not _GENERIC.match(m.group(1)):
            return clean(m.group(1))
    if label and len(label) <= 60 and not _GENERIC.match(label):
        return label
    for alt in a["alts"]:
        alt = clean(re.sub(r"\s+logo$", "", clean(alt), flags=re.I))
        if alt and len(alt) <= 60 and not _BAD_ALT.search(alt) and not _GENERIC.match(alt):
            return alt
    if a["heads"]:
        head = clean(" ".join(a["heads"]))
        if len(head) <= 60 and not _GENERIC.match(head):
            return head
    texts = [t for t in a["texts"] if not _GENERIC.match(t)]
    if texts and len(texts[0]) <= 60 and (len(texts) == 1 or not single_text_only):
        return texts[0]
    return None


def _description_in(a: dict, name: str) -> Optional[str]:
    pieces = [t for t in a["texts"] if t != name and not _GENERIC.match(t)]
    longest = max(pieces, key=len, default="")
    return longest if len(longest) >= 25 else None


def read_portfolio_paths(page: str, base_url: str, item_path: str) -> Reading:
    """A portfolio whose companies each have a page on the funder's own site, at
    item_path + slug (menlovc.com/portfolio/goodfire/). The company's own site is
    found later, from that page."""
    own = site_domain(base_url)
    prefix = "/" + item_path.strip("/") + "/"
    seen: Dict[str, Grant] = {}
    named: Dict[str, bool] = {}
    for a in anchors(page):
        href = urljoin(base_url, a["href"])
        u = urlparse(href)
        if site_domain(u.netloc) != own or not u.path.startswith(prefix):
            continue
        slug = u.path[len(prefix):].strip("/")
        if not slug or "/" in slug:
            continue
        detail = f"{u.scheme}://{u.netloc}{prefix}{slug}/"
        found = _name_in(a)
        name = found or slug.replace("-", " ").title()
        grant = seen.get(detail)
        if grant is None:
            grant = seen[detail] = Grant(recipient=name, detail_url=detail, kind="company", ref=detail)
            named[detail] = bool(found)
        elif found and not named[detail]:
            grant.recipient, named[detail] = found, True   # a later link to the same page names it
        grant.purpose = grant.purpose or _description_in(a, grant.recipient)
    return Reading(list(seen.values()))


def read_portfolio_links(page: str, base_url: str, link_text: Optional[str] = None) -> Reading:
    """A portfolio that links each company's own site. With link_text, only links whose
    words match it count (a 'Website' button), which keeps out links to articles."""
    own = site_domain(base_url)
    wanted = re.compile(link_text, re.I) if link_text else None
    seen: Dict[str, Grant] = {}
    for a in anchors(page):
        u = urlparse(urljoin(base_url, a["href"]))
        if u.scheme not in ("http", "https"):
            continue
        domain = site_domain(u.netloc)
        if not domain or domain == own or not_an_organisation(domain):
            continue
        words = " ".join([a["label"], *a["alts"], *a["texts"]])
        if wanted and not wanted.search(words):
            continue
        name = _name_in(a, single_text_only=True) or name_from_domain(domain)
        about = clean(" ".join(a["texts"]))
        purpose = about if len(about) >= 25 and about != name else None
        if domain not in seen:
            seen[domain] = Grant(recipient=name, domain=domain, purpose=purpose, kind="company", ref=domain)
    return Reading(list(seen.values()))


def read_portfolio_jsonld(page: str) -> Reading:
    """A portfolio listed as schema.org ItemList data (name and page of each company)."""
    seen: Dict[str, Grant] = {}
    for block in re.findall(r'(?s)<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for node in data if isinstance(data, list) else [data]:
            if not isinstance(node, dict) or node.get("@type") != "ItemList":
                continue
            for item in node.get("itemListElement", []):
                name, url = clean(item.get("name")), item.get("url")
                if name and url and url not in seen:
                    seen[url] = Grant(recipient=name, detail_url=url, kind="company", ref=url)
    return Reading(list(seen.values()))


def read_a16z(page: str) -> Reading:
    """a16z's portfolio page carries its companies as data: name, site, a line about each, stage."""
    grants: Dict[str, Grant] = {}
    decoder = json.JSONDecoder()
    for m in re.finditer(r'\{"id":"\d+","logo_width":', page):
        try:
            company, _ = decoder.raw_decode(page, m.start())
        except ValueError:
            continue
        name = clean(company.get("title"))
        if not name or name.startswith("["):
            continue
        name = clean(re.sub(r"\s*\([^)]*\)$", "", name)) or name     # "Espresso (Translucence Research Inc)"
        web = company.get("web") or ""
        domain = site_domain(web) if web and not not_an_organisation(site_domain(web)) else None
        stage = ", ".join(company.get("stages") or []) or None
        key = domain or norm_name(name)
        grants.setdefault(key, Grant(
            recipient=name, domain=domain, purpose=clean(company.get("overview")) or None, round=stage,
            kind="company", ref=f"a16z:{company.get('id')}",
        ))
    return Reading(list(grants.values()))


# --- the AI safety field map (not a funder: what organisations work on) -----------------


@dataclass
class MapEntry:
    map_id: str
    name: str
    domain: Optional[str]
    description: Optional[str]
    categories: Optional[str]


def read_field_map(page: str) -> List[MapEntry]:
    """AISafety.com's field map: each organisation working on AI safety, with its site,
    a line about what it does, and its categories."""
    out = []
    for map_id, card in re.findall(r'(?s)<li id="(rec\w+)"[^>]*class="card[^"]*"[^>]*>(.*?)</li>', page):
        link = re.search(r'(?s)<h3>\s*<a href="([^"]+)"[^>]*>(.*?)</a>', card)
        if not link:
            continue
        name = clean(re.sub(r"<[^>]+>", " ", re.sub(r'(?s)<span class="visually-hidden">.*?</span>', "", link.group(2))))
        desc = re.search(r'(?s)<p class="paragraph-small[^"]*">(.*?)</p>', card)
        cats = re.search(r'(?s)Category<!-- -->: </span>(.*?)</p>', card)
        domain = site_domain(link.group(1).replace("&amp;", "&"))
        out.append(MapEntry(
            map_id=map_id, name=name, domain=None if not_an_organisation(domain) else domain,
            description=clean(re.sub(r"<[^>]+>", " ", desc.group(1))) if desc else None,
            categories=clean(re.sub(r"<[^>]+>", " ", cats.group(1))) if cats else None,
        ))
    return out


# --- an organisation's own site, or the funder's page about it --------------------------


PAGE_TEXT_CHARS = 4000   # about the first screen or two of a page: what it says it does


@dataclass
class SiteFacts:
    name: Optional[str]
    description: Optional[str]
    domain: Optional[str]              # where the address ended up, after redirects
    website: Optional[str] = None      # on a funder's page about a company: the company's own site
    text: Optional[str] = None         # the opening of the page's visible text, read for topic words


def read_site(page: str, final_url: str, funder_page: bool = False) -> SiteFacts:
    from src.watch import page as html_page

    pg = html_page.read(page, final_url)
    description = clean(pg.description) or None
    title_first = re.split(r"\s+[|–—:-]\s+", clean(pg.best_title))[0] if pg.best_title else ""
    name = clean(pg.site_name) or (title_first if 0 < len(title_first) <= 40 else None)
    website = None
    if funder_page:
        own = site_domain(final_url)
        for a in anchors(page):
            u = urlparse(urljoin(final_url, a["href"]))
            domain = site_domain(u.netloc)
            if u.scheme not in ("http", "https") or not domain or domain == own or not_an_organisation(domain):
                continue
            # the company's own site: named like the company (the page's title names it),
            # or behind a button that says so; never a link to another of the firm's sites
            label = norm_name(domain.split(".")[0])
            company = norm_name(title_first)
            named_alike = bool(label and company) and (label.startswith(company[:6]) or company.startswith(label[:6]))
            words = " ".join([a["label"], *a["texts"]])
            if named_alike or (re.search(r"\b(visit|go to)\b.*\b(web)?site\b|^\s*website\s*$", words, re.I)):
                website = domain
                break
        # the page's title names the company ("SpaceX | Founders Fund"); its site name is the funder's
        name = title_first if title_first and norm_name(title_first) != norm_name(pg.site_name) \
            and len(title_first) <= 60 else None
    return SiteFacts(name=name, description=description, domain=site_domain(final_url), website=website,
                      text=clean(pg.text)[:PAGE_TEXT_CHARS] or None)
