"""Who funds what, as the watch page shows it: each funded organisation once, with every
funder behind it, what it works on, and whether Scout sees it hiring.

Funders name organisations differently ("Goodfire", "Goodfire AI", goodfire.ai), so rows
are joined here, at read time, from what is stored: by the organisation's site when it is
known, otherwise by a distinctive name when exactly one organisation with a known site has
that name. Two organisations with different sites are never joined because their names match.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import timedelta
from typing import Callable, Dict, List, Optional
from urllib.parse import urlparse

from src.db.init import get_con
from src.funding.names import clean, name_from_domain, norm_name, not_an_organisation, site_domain
from src.funding.store import weak_terms
from src.watch.topics import folded, load_topics, score, stem

_AI_WORDS = re.compile(r"\b(AI|A\.I\.|AGI|ML|LLMs?|GPTs?|NLP)\b")
_AI_PHRASES = re.compile(
    r"\b(artificial intelligence|machine learning|deep learning|neural net\w*|language models?|"
    r"foundation models?|generative models?|frontier models?|transformer models?|intelligent systems?|"
    r"AI agents?|autonomous agents?|computer vision|reinforcement learning)\b", re.I)
_GOVERNANCE = re.compile(r"governance|advocacy|policy|strategy", re.I)
_MAP_TOPIC = "safety"          # an organisation on the AI safety field map is on this topic
# A name is enough to join a mention to an organisation whose site is known only when it is
# distinctive: "Goodfire" is, "Arch" may be two companies. A funder's page, once read, gives
# the site and settles it.
SHORTEST_NAME_TO_JOIN = 5
FIRM_WIDE = 3
VENTURE_MIN_POINTS = 2


def _topic_points(name: str, text: str, topics) -> Dict[str, tuple]:
    """Per topic: (points, terms). A term in the name scores 3, elsewhere 1; each term once."""
    out = {}
    plain = folded(f"{name}\n{text}")
    for topic in topics:
        points, found = 0, []
        for term, pattern in topic.terms:
            if stem(term) not in plain:
                continue
            if pattern.search(name):
                points, found = points + 3, found + [term]
            elif pattern.search(text):
                points, found = points + 1, found + [term]
        if points:
            out[topic.key] = (points, found)
    return out


def is_ai(text: str) -> bool:
    return bool(_AI_WORDS.search(text) or _AI_PHRASES.search(text))


# An award search matches any word anywhere, so an AI institute for crop science is found by
# one mention of "transparency". An award counts when a topic word is in its title, or three
# different ones are in its description (a title word scores 3, a description word 1).
AWARD_MIN_SCORE = 3


def relevance() -> Callable[[str, str], bool]:
    """For award searches: about AI, and on the watch's topics in its title or throughout."""
    topics = load_topics()

    def relevant(title: str, description: str) -> bool:
        return is_ai(f"{title} {description}") and score(title, description, topics)[0] >= AWARD_MIN_SCORE

    return relevant


def _short_name(name: str) -> str:
    """'Timaeus (Fiscally Sponsored by Ashgro, Inc.)' -> 'Timaeus'; '(AIAF)' and other
    short acronyms stay."""
    name = clean(name)
    return clean(re.sub(r"\s*\((?![A-Z0-9&:\- ]{2,12}\))[^)]*\)", "", name)) or name


def funder_rows(con=None) -> List[dict]:
    con = con or get_con()
    return [
        {"id": fid, "name": name, "kind": kind, "url": url, "reader": reader, "note": note, "focus": focus,
         "last_fetched_at": at.isoformat(timespec="minutes") if at else None, "last_status": status,
         "last_error": error, "left_out": left_out or 0, "organisations": n or 0}
        for fid, name, kind, url, reader, note, focus, at, status, error, left_out, n in con.execute(
            """SELECT d.funder_id, d.name, d.kind, d.url, d.reader, d.note, d.focus, d.last_fetched_at,
                      d.last_status, d.last_error, d.last_left_out, count(f.grant_id)
               FROM funders d LEFT JOIN fundings f USING (funder_id)
               WHERE d.active
               GROUP BY d.funder_id, d.name, d.kind, d.url, d.reader, d.note, d.focus, d.last_fetched_at,
                        d.last_status, d.last_error, d.last_left_out
               ORDER BY CASE d.kind WHEN 'philanthropy' THEN 0 WHEN 'government' THEN 1 ELSE 2 END, d.name"""
        ).fetchall()
    ]


def _label(domain: str) -> str:
    """goodfire.ai and goodfire.com -> goodfire."""
    return domain.split(".")[0]


def _hiring_index(con) -> Dict[str, dict]:
    """Companies Scout follows for jobs, by site and by name, with their open roles."""
    from src.public_page import hiring

    index: Dict[str, dict] = {}
    for c in hiring(con)["companies"]:
        entry = {"company": c["name"], "open": len(c["roles"]), "status": c["status"]}
        if c["link"] and site_domain(c["link"]):
            index.setdefault("d:" + site_domain(c["link"]), entry)
            index.setdefault("l:" + _label(site_domain(c["link"])), entry)
        index.setdefault("n:" + norm_name(c["name"]), entry)
    return index


def funding(con=None) -> dict:
    con = con or get_con()
    topics = load_topics()
    funders = {f["id"]: f for f in funder_rows(con)}
    sites = {key: {"name": name, "domain": domain, "website": website, "description": desc, "text": text}
             for key, name, domain, website, desc, text in con.execute(
                 "SELECT site_key, name, domain, website, description, page_text FROM funding_sites "
                 "WHERE status = 'ok'"
             ).fetchall()}
    rows = con.execute(
        """SELECT f.funder_id, f.recipient, f.domain, f.detail_url, f.amount_usd, f.amount_text, f.round,
                  f.year, f.award_date, f.purpose, f.about, f.kind, f.last_seen_at
           FROM fundings f JOIN funders d USING (funder_id) WHERE d.active"""
    ).fetchall()

    # 1. the organisation's site, as well as Scout knows it. A firm's page about a company
    # names the company's site, but also links the firm's own family of sites on every page
    # (Lightspeed's lsip.com); a website or a name that three or more of one firm's pages
    # share belongs to the firm, and is not used.
    shared_websites: Counter = Counter()
    shared_names: Counter = Counter()
    for key, facts in sites.items():
        if "://" in key:
            host = urlparse(key).netloc
            shared_websites[(host, facts["website"])] += 1
            shared_names[(host, facts["name"])] += 1

    def firm_wide(key: str, field: str) -> bool:
        value = (sites.get(key) or {}).get(field)
        counter = shared_websites if field == "website" else shared_names
        return bool(value) and "://" in key and counter[(urlparse(key).netloc, value)] >= FIRM_WIDE

    def own_site(domain: Optional[str], detail_url: Optional[str]) -> Optional[str]:
        if not domain and detail_url and not firm_wide(detail_url, "website"):
            domain = (sites.get(detail_url) or {}).get("website")
        if not domain:
            return None
        final = (sites.get(domain) or {}).get("domain")
        # follow a redirect only to the same name (goodfire.ai -> goodfire.com), never
        # to a buyer's site (an acquired company that now points at its owner)
        if final and final != domain and final.split(".")[0] == domain.split(".")[0]:
            return final
        return domain

    records = []
    for funder_id, recipient, domain, detail_url, amount, amount_text, rnd, year, award_date, purpose, about, \
            kind, last_seen in rows:
        f = funders[funder_id]
        site_key = domain or detail_url or ""
        site = sites.get(site_key) or {}
        name = _short_name(recipient)
        # only a portfolio that links sites can name a company after its address
        from_domain = f["reader"] == "links" and bool(domain) and name == name_from_domain(domain)
        records.append({
            "funder": funder_id, "funder_kind": f["kind"], "name": name, "from_domain": from_domain,
            "site": own_site(domain, detail_url),
            "site_name": None if firm_wide(site_key, "name") else site.get("name"),
            "site_description": site.get("description"), "site_text": site.get("text"), "kind": kind,
            "grant": {
                "funder": funder_id, "amount_usd": amount, "amount_text": amount_text, "round": rnd, "year": year,
                "date": award_date.isoformat() if award_date else None, "purpose": purpose,
                "url": detail_url,
                # a portfolio company the funder no longer lists
                "listed": not (f["kind"] == "venture" and f["last_fetched_at"] and last_seen
                               and last_seen.isoformat(timespec="minutes") < f["last_fetched_at"]),
            },
            "about": about,
        })

    # 2. join rows that are the same organisation
    by_site: Dict[str, List[dict]] = defaultdict(list)
    loose: List[dict] = []
    for r in records:
        (by_site[r["site"]] if r["site"] else loose).append(r)
    names_to_sites: Dict[str, set] = defaultdict(set)
    for site, rs in by_site.items():
        for r in rs:
            if not r["from_domain"]:
                names_to_sites[norm_name(r["name"])].add(site)
        names_to_sites[norm_name(site.split(".")[0])].add(site)
    by_name: Dict[str, List[dict]] = defaultdict(list)
    for r in loose:
        key = norm_name(r["name"])
        matches = names_to_sites.get(key, set())
        if len(matches) == 1 and len(key) >= SHORTEST_NAME_TO_JOIN:
            by_site[next(iter(matches))].append(r)
        elif key:
            # a plain short name ("Oak") from two funders may be two organisations: keep them apart
            by_name[key if len(key) >= SHORTEST_NAME_TO_JOIN else f"{key}|{r['funder']}"].append(r)
    groups = [("d:" + s, s, rs) for s, rs in by_site.items()] + [("n:" + k, None, rs) for k, rs in by_name.items()]

    # 3. the field map. Its entries link where each organisation lives, and some live on a
    # platform (an AI safety Slack, a Discord server), so a shared site counts only when the
    # names agree too; otherwise a distinctive name that the map gives to one entry only.
    map_rows = con.execute("SELECT name, domain, description, categories FROM funding_map").fetchall()
    map_by_site: Dict[str, list] = defaultdict(list)
    map_by_name: Dict[str, list] = defaultdict(list)
    for n, d, desc, cats in map_rows:
        entry = (n, desc, cats, d)
        if d:
            map_by_site[d].append(entry)
        map_by_name[norm_name(_short_name(n))].append(entry)

    def on_the_map(site: Optional[str], names: List[str], venture_only: bool):
        keys = {norm_name(n) for n in names} | ({norm_name(_label(site))} if site else set())
        keys.discard("")
        for entry in map_by_site.get(site, []) if site else []:
            if norm_name(_short_name(entry[0])) in keys:
                return entry
        for k in keys:
            if len(k) < SHORTEST_NAME_TO_JOIN or len(map_by_name.get(k, [])) != 1:
                continue
            entry = map_by_name[k][0]
            # Portfolio companies share plain names with AI safety groups ("Kairos", "Atlas"):
            # for them the sites must agree too, at least in name (goodfire.ai, goodfire.com).
            if not venture_only or (site and entry[3] and _label(entry[3]) == _label(site)):
                return entry
        return None

    hiring = _hiring_index(con)
    weak = set(weak_terms())
    orgs = []
    for key, site, rs in groups:
        names = Counter(r["name"] for r in rs if not r["from_domain"])
        venture_only = all(r["funder_kind"] == "venture" for r in rs)
        on_map = on_the_map(site, list(names), venture_only)
        if not site and on_map and on_map[3] and len(map_by_site.get(on_map[3], [])) == 1 \
                and not not_an_organisation(on_map[3]):
            site = on_map[3]                              # the field map knows where it lives
        site_name = next((r["site_name"] for r in rs if r["site_name"]), None)
        # a site's own name only stands in for one made from its address, and only when it
        # is a name rather than a headline ("Anthropic acquires Stainless")
        if site_name and len(site_name.split()) > 4:
            site_name = None
        name = (names.most_common(1)[0][0] if names else None) or site_name or name_from_domain(site)
        venture_lines = [r["grant"]["purpose"] for r in rs if r["funder_kind"] == "venture" and r["grant"]["purpose"]]
        site_description = next((r["site_description"] for r in rs if r["site_description"]), None)
        description = (on_map[1] if on_map else None) or (max(venture_lines, key=len) if venture_lines else None) \
            or site_description
        text = " ".join(filter(None, [
            description, site_description, on_map[2] if on_map else None, *venture_lines,
            *(r["grant"]["purpose"] for r in rs), *(r["about"] for r in rs), *(r["site_text"] for r in rs),
        ]))
        ai = bool(on_map) or is_ai(f"{name} {text}") or any(r["funder_kind"] == "government" for r in rs)
        # A company known only from portfolio pages and its own site needs a specific topic word
        # and a second word beside it (a word in its name counts as three): "accountability and
        # transparency" in a finance tool's pitch is not a topic, "red teaming and jailbreak
        # testing" is. Words on the weak list (funders.toml) never decide a topic alone.
        per_topic = _topic_points(name, text, topics) if ai else {}
        if venture_only:
            strong = {t: v for t, v in per_topic.items() if any(term not in weak for term in v[1])}
            total = sum(points for points, _ in per_topic.values())
            per_topic = strong if strong and total >= VENTURE_MIN_POINTS else {}
        org_topics = [t.key for t in topics if t.key in per_topic]
        terms = sorted({term for t in org_topics for term in per_topic[t][1]})
        # An AI safety fund's companies count as AI safety, when they are about AI at all
        focus_from = sorted(f for f in {r["funder"] for r in rs}
                            if funders[f].get("focus") and is_ai(f"{name} {text}"))
        for f in focus_from:
            if funders[f]["focus"] not in org_topics:
                org_topics.append(funders[f]["focus"])
        order = [t.key for t in topics]
        org_topics.sort(key=lambda t: order.index(t) if t in order else len(order))
        if on_map:
            org_topics = sorted(set(org_topics) | {_MAP_TOPIC} |
                                ({"ethics"} if _GOVERNANCE.search(on_map[2] or "") else set()),
                                key=[t.key for t in topics].index)
        kinds = {r["kind"] for r in rs}
        kind = ("company" if "company" in kinds or any(r["funder_kind"] == "venture" for r in rs)
                else "university" if "university" in kinds else "nonprofit" if "nonprofit" in kinds
                else "organisation")
        grants = sorted((r["grant"] for r in rs), key=lambda g: (g["year"] or 0, g["date"] or ""), reverse=True)
        found = (hiring.get("d:" + site) or hiring.get("l:" + _label(site))) if site else None
        if not found and (not venture_only or on_map):   # same caution as the map: plain names collide
            found = next((hiring["n:" + norm_name(n)] for n in [name, *names] if "n:" + norm_name(n) in hiring), None)
        orgs.append({
            "key": key, "name": name, "site": site, "url": f"https://{site}/" if site else None,
            "kind": kind, "description": description,
            # the two descriptions the public copy may show: the organisation's own words,
            # and a funder's line about it (the field map's lines can name people)
            "own_words": site_description,
            "funder_line": max(venture_lines, key=len) if venture_lines else None,
            "described_by": "field map" if on_map and on_map[1] else ("funder" if venture_lines else
                                                                       "own site" if site_description else None),
            "on_map": bool(on_map), "map_categories": on_map[2] if on_map else None,
            "ai": ai, "topics": org_topics, "terms": terms, "focus_from": focus_from,
            "funders": sorted({g["funder"] for g in grants},
                              key=lambda f: (["philanthropy", "government", "venture"].index(funders[f]["kind"]),
                                             funders[f]["name"])),
            "grants": grants,
            "total_usd": sum(g["amount_usd"] for g in grants if g["amount_usd"]) or None,
            "latest_year": max((g["year"] for g in grants if g["year"]), default=None),
            "hiring": {"company": found["company"], "open": found["open"]} if found and found["open"] else None,
        })
    orgs.sort(key=lambda o: (-len(o["funders"]), -(o["latest_year"] or 0), o["name"].lower()))
    return {
        "funders": list(funders.values()),
        "funder_names": {fid: f["name"] for fid, f in funders.items()},
        "topics": [{"key": t.key, "label": t.label} for t in topics],
        "orgs": orgs,
        "map_size": len(map_rows),
    }


def backers(data: dict, companies: List[dict]) -> dict:
    """What `funding()` knows about the companies on the Hiring page, by company name.

    `funding()` also joins on a name alone or on the first part of a site. That is loose
    when both sites are known: Alloy at alloy.com is not alloy.ai. Those are left out here.
    """
    links = {c["name"]: site_domain(c["link"]) if c["link"] else None for c in companies}
    found: Dict[str, dict] = {}
    for o in data["orgs"]:
        name = o["hiring"]["company"] if o["hiring"] else None
        if name not in links or name in found:
            continue
        if links[name] and o["site"] and links[name] != o["site"]:
            continue
        found[name] = {k: o[k] for k in ("site", "description", "topics", "funders", "grants")}
    funders = [{k: f[k] for k in ("id", "name", "kind", "url")} for f in data["funders"]]
    return {"topics": data["topics"], "funders": funders, "companies": found,
            "on_topic": sum(1 for o in data["orgs"] if o["topics"])}
