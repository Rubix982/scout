"""The public Scout page: the watch page, read-only, built from data/snapshot/.

`make page` restores the snapshot into a temporary database, writes what the watch
page's server would answer as JSON files, and copies the built page (web/dist) beside
them, for GitHub Pages. Nothing private is in it: the snapshot already leaves out the
reasons given for saving or picking an item, this drops what is left of a pick (its
folder) and the local paths the watch page uses, and `_check_public` stops the build
if any of it is there after all.

`hiring()` is also what the local watch page's Hiring tab reads.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Dict, Iterator, List, Optional

import duckdb

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web" / "dist"
SNAPSHOT_DIR = ROOT / "data" / "snapshot"
FEED_PLATFORM = "80000hours"
REPO = "https://github.com/Rubix982/scout"


# --- the hiring view -------------------------------------------------------------------


# The boards Scout follows now. Roles on a board that was unfollowed are never closed
# (no fetch, so nothing to close), so they are left out by checking against this.
FOLLOWED_BOARDS = "(SELECT platform, token FROM company_ats WHERE status = 'resolved' AND token IS NOT NULL)"


# --- what a role is, read from its title (then department, then 80,000 Hours' tags) -----
# Rules, not judgement: a title that names nothing below falls to "Other". The page says
# these are read from the title.

KINDS = [  # (label, pattern on the title), first match wins
    ("Security", r"\bsecurity\b|infosec|threat|red team|pen ?test"),
    ("Policy and governance", r"\bpolic(y|ies)\b|governance|regulat|government|public affairs|legislat|congression"),
    ("Data and analytics", r"data scien|data engineer|data analy|analytics|\bdata\b"),
    ("Research", r"research|scientist"),
    ("Clinical and care", r"physician|\brn\b|nurse|clinic|care (navigator|coordinator)|medic|cardiolog|neurolog|endocrinolog|rheumatolog|otolaryngolog|therapist|patient"),
    ("Sales and partnerships", r"sales|solutions (engineer|architect|consultant)|accounts? (executive|manager|management)|success manager|implementation|business development|\b[bs]dr\b|partner|\bgtm\b|go[- ]to[- ]market|revenue|customer success|engagement manager|deal desk|licensing"),
    ("Engineering", r"engineer|developer|software|\bswe\b|\bsre\b|devops|technical staff|architect|programmer|firmware|hardware"),
    ("Product and design", r"\bproduct\b|design|\bux\b|\bui\b"),
    ("Communications and marketing", r"marketing|communicat|\bcomms\b|content|brand|growth|\bpress\b|correspondent|writer|editor|social media|community|video|creator"),
    ("Operations, finance and legal", r"operations|\bops\b|financ|account(ant|ing)|controller|legal|counsel|attorney|lawyer|paralegal|compliance|people|recruit|talent|\bhr\b|human resources|chief of staff|program manager|project manager|support|admin|office|procurement|\brisk\b|strategy|audit|treasur|internal control|compensation|capital markets"),
]
_TAG_KINDS = {
    "research": "Research", "software engineering": "Engineering", "engineering": "Engineering",
    "information security": "Security", "policy": "Policy and governance", "congressional staffer": "Policy and governance",
    "strategy": "Operations, finance and legal", "operations": "Operations, finance and legal", "management": "Operations, finance and legal",
    "finance": "Operations, finance and legal", "legal": "Operations, finance and legal",
    "communications": "Communications and marketing", "data": "Data and analytics",
}
LEVELS = [
    ("Intern or fellow", r"\bintern(ship)?\b|\bfellow(ship)?\b|apprentice|\bco-?op\b"),
    ("Head, director or above", r"director|\bhead\b|\bvp\b|vice president|\bchief\b|\bc[etfo]o\b|founder"),
    ("Senior, staff or lead", r"senior|\bsr\b|\bstaff\b|principal|distinguished|\blead\b"),
    ("Junior or entry", r"junior|\bjr\b|entry|early career|graduate|new grad|assistant"),
]
_PLACES = [  # (label, pattern on the location) for the places most roles name, in several spellings
    ("San Francisco Bay Area", r"san francisco|\bsf\b|bay area|palo alto|mountain view|berkeley|oakland|san jose|menlo park|redwood city"),
    ("New York", r"new york|\bnyc\b|brooklyn"),
    ("Washington, DC", r"washington,? ?d\.?c|\bdc\b"),
    ("London", r"london"),
    ("Boston", r"boston|cambridge, ma"),
    ("Seattle", r"seattle"),
    ("Stockholm", r"stockholm"),
    ("Berlin", r"berlin"),
    ("Toronto", r"toronto"),
]


def kind_of(title: str, department: str = "", tags: str = "") -> str:
    for text in (title, department):
        for label, pattern in KINDS:
            if text and re.search(pattern, text, re.I):
                return label
    for tag in (t.strip().lower() for t in (tags or "").split(",")):
        if tag in _TAG_KINDS:
            return _TAG_KINDS[tag]
    return "Other"


def level_of(title: str) -> str:
    for label, pattern in LEVELS:
        if re.search(pattern, title or "", re.I):
            return label
    if re.search(r"\bI\b(?=,|\s|$)", title or ""):  # "Software Engineer I"
        return "Junior or entry"
    return "Not stated"


def is_remote(location: str) -> bool:
    return bool(re.search(r"\bremote\b|anywhere", location or "", re.I))


def place_of(location: str) -> str:
    """One label per place, whatever the spelling; "Remote" for a remote role."""
    if is_remote(location):
        return "Remote"
    for label, pattern in _PLACES:
        if re.search(pattern, location or "", re.I):
            return label
    first = re.split(r"[,;/|(]| - ", re.sub(r"^\s*hybrid:?\s*|\bHQ\b", "", location or "", flags=re.I))[0].strip()
    return first or "Not stated"


def _day(value) -> Optional[str]:
    if not value:
        return None
    if isinstance(value, str):
        return value[:10]
    return (value.date() if hasattr(value, "date") else value).isoformat()[:10]


def _tags(tags) -> str:
    """80,000 Hours' skill tags are stored as a JSON list; show them as words."""
    if not tags:
        return ""
    try:
        value = json.loads(tags) if isinstance(tags, str) and tags.startswith("[") else tags
    except ValueError:
        return str(tags)
    return ", ".join(value) if isinstance(value, list) else str(value)


def hiring(con: duckdb.DuckDBPyConnection) -> dict:
    """Companies with their open roles, and what changed in the last run."""
    live = f"(r.platform = '{FEED_PLATFORM}' OR (r.platform, r.token) IN {FOLLOWED_BOARDS})"
    roles: Dict[str, List[dict]] = {}
    for company, platform, title, location, department, url, first_seen, tags, published in con.execute(
        f"""SELECT r.company_name, r.platform, r.title, r.location, r.department, r.url, r.first_seen, r.tags,
                   r.first_published
            FROM roles r
            WHERE r.closed_at IS NULL AND NOT COALESCE(r.is_evergreen, FALSE) AND {live}
            ORDER BY r.first_seen DESC, r.title"""
    ).fetchall():
        tag_words = _tags(tags)
        roles.setdefault(company, []).append({
            "title": title, "location": location or "", "department": department or "",
            "url": url, "first_seen": first_seen.date().isoformat() if first_seen else None,
            # when the board says it was posted; when Scout first saw it if the board doesn't say
            "posted": _day(published) or (first_seen.date().isoformat() if first_seen else None),
            "tags": tag_words, "feed": platform == FEED_PLATFORM,
            "kind": kind_of(title, department or "", tag_words), "level": level_of(title),
            "place": place_of(location or ""),
        })
    companies = []
    for name, kind, link, board_url, source, platform, status, reason in con.execute(
        """SELECT c.company_name, c.entity_type, c.link, c.board_url, c.source, a.platform, a.status, a.reason
           FROM companies c LEFT JOIN company_ats a USING (company_name)
           ORDER BY lower(c.company_name)"""
    ).fetchall():
        from_feed = source == FEED_PLATFORM
        open_roles = roles.get(name, [])
        if from_feed and not open_roles:
            continue  # an organisation the feed once listed, with nothing open now
        companies.append({
            "name": name, "type": kind or "unknown", "link": link or "", "source": "feed" if from_feed else "list",
            "board_url": board_url or "", "platform": platform or ("80,000 Hours" if from_feed else ""),
            "status": "feed" if from_feed else (status or ("not tracked" if kind != "employer" else "unresolved")),
            "reason": reason or "", "roles": open_roles,
        })
    run = con.execute(
        "SELECT run_id, started_at, companies_attempted, companies_fetched, companies_failed FROM runs "
        "WHERE finished_at IS NOT NULL ORDER BY run_id DESC LIMIT 1"
    ).fetchone()
    changes: List[dict] = []
    if run:
        changes = [
            {"change": change, "company": company, "title": title, "feed": platform == FEED_PLATFORM}
            for change, company, title, platform in con.execute(
                f"""SELECT r.change_type, r.company_name, r.title, r.platform FROM role_changes r
                    WHERE r.run_id = ? AND r.change_type IN ('appeared', 'closed', 'reopened') AND {live}
                    ORDER BY r.change_type, lower(r.company_name), r.title""",
                [run[0]],
            ).fetchall()
        ]
    return {
        "run": {"id": run[0], "at": run[1].isoformat(timespec="minutes"), "attempted": run[2],
                "fetched": run[3], "failed": run[4]} if run else None,
        "companies": companies,
        "changes": changes,
        "open": {"list": sum(len(c["roles"]) for c in companies if c["source"] == "list"),
                 "feed": sum(len(c["roles"]) for c in companies if c["source"] == "feed")},
    }


# --- the public page -------------------------------------------------------------------


def _public_item(item) -> dict:
    out = dict(asdict(item), status=item.status, tab=_tab(item))
    out["why"] = None
    if out["pick"]:
        out["pick"] = {k: out["pick"][k] for k in ("picked_at", "status", "status_at")}
    return out


def _tab(item) -> Optional[str]:
    from src.watch import browse

    return browse._tab_of(item)


# What the public page may say about an item and a pick. A field added to either stays out,
# and stops the build, until it is added here on purpose.
_ITEM_FIELDS = {
    "item_id", "url", "title", "summary", "authors", "published", "first_seen", "baseline", "why", "noted_on",
    "in_note", "source_id", "source", "saved_by_hand", "followed_closely", "field", "matched", "pick",
    "source_active", "status", "tab",
}
_PICK_FIELDS = {"picked_at", "status", "status_at"}
_LOCAL_PATH = re.compile(r"(?<![\w.%-])/(?:Users|home)/\w+")   # not the path of a web address


def _texts(value) -> Iterator[str]:
    if isinstance(value, dict):
        value = [*value, *value.values()]
    if isinstance(value, (list, tuple)):
        for v in value:
            yield from _texts(v)
    elif value is not None:
        yield str(value)


def _check_public(data: Dict[str, object]) -> None:
    for item in data["everything"]:
        extra = (set(item) - _ITEM_FIELDS) | (set(item["pick"] or {}) - _PICK_FIELDS)
        if extra or item["why"]:
            raise RuntimeError(f"not public: {', '.join(sorted(extra)) or 'why'} on the item {item['item_id']}")
    for name, content in data.items():
        found = next(filter(None, map(_LOCAL_PATH.search, _texts(content))), None)
        if found:
            raise RuntimeError(f"not public: {name}.json holds a path on someone's machine ({found.group()})")


def build(out: Path, snapshot: Path = SNAPSHOT_DIR, web: Path = WEB) -> dict:
    """Write the public page and its data into `out`. Returns a short summary."""
    from src import config
    from src.db import backup
    from src.db.init import close_con, get_con
    from src.funding.view import backers

    if not (web / "index.html").is_file():
        raise RuntimeError("the page is not built yet. Run: make web")
    # who funds what, worked out from the full database by `make backup` (src/funding/public.py)
    funding_file = snapshot / "funding.json"
    if not funding_file.is_file():
        raise RuntimeError(f"{funding_file} is missing, and the Funding and Map tabs need it. Run: make backup")
    funding = json.loads(funding_file.read_text(encoding="utf-8"))

    work = Path(tempfile.mkdtemp(prefix="scout-site-"))
    old = os.environ.get("SCOUT_DB_PATH")
    try:
        backup.restore(work / "scout.db", snapshot=snapshot)
        os.environ["SCOUT_DB_PATH"] = str(work / "scout.db")
        config.load(force=True)
        close_con()
        from src.watch import browse

        meta = browse.meta()
        meta.pop("writeups_dir", None)
        meta["open_cards"] = []
        items = [_public_item(i) for i in browse.all_items() if _tab(i) or i.pick]
        jobs = hiring(get_con())
        close_con()
    finally:
        if old is None:
            os.environ.pop("SCOUT_DB_PATH", None)
        else:
            os.environ["SCOUT_DB_PATH"] = old
        config.load(force=True)
        close_con()
        shutil.rmtree(work, ignore_errors=True)

    meta["repo"] = REPO
    # one file for each question the page asks its server, under the same name
    data = {"meta": meta, "everything": items, "hiring": jobs, "funding": funding,
            "backers": backers(funding, jobs["companies"])}
    _check_public(data)

    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(web, out)
    (out / "data").mkdir()
    for name, content in data.items():
        (out / "data" / f"{name}.json").write_text(json.dumps(content, separators=(",", ":"), default=str), encoding="utf-8")
    # tells the page to read those files (web/src/lib/api.ts)
    page = (out / "index.html").read_text(encoding="utf-8")
    if page.count("<head>") != 1:
        raise RuntimeError("could not mark the page as the public copy; has web/index.html changed?")
    (out / "index.html").write_text(page.replace("<head>", '<head>\n    <meta name="scout-data" content="data/" />'), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return {"items": len(items), "companies": len(jobs["companies"]), "open roles": jobs["open"],
            "changes": len(jobs["changes"])}


def main(argv: Optional[List[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Build the public Scout page from data/snapshot/ (python -m src.public_page).")
    parser.add_argument("out", nargs="?", default=str(ROOT / "_site"))
    args = parser.parse_args(argv)
    summary = build(Path(args.out))
    print(f"site written to {args.out}: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
