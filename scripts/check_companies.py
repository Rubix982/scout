"""Check each company in companies/ against its own website.

For every company it records, under a dated "Checked" heading:

- the website, and whether it loads (or redirects somewhere else)
- one line in the company's own words: its home page's description
- its job board: the hiring system and, where Scout can read it, how many roles
  are open; the board's address also goes into `board_url`, so `scout snapshot`
  follows it

What the file already said moves under "Notes from 2025", marked as not checked.
Nothing is summarised or rewritten: every statement under "Checked" is copied
from a page and names the page.

    python scripts/check_companies.py --only "Nous Research" --dry-run
    python scripts/check_companies.py                  # every company-research file
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import List, Optional, Tuple
from urllib.parse import urljoin, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from src.companies import COMPANIES_DIR, CompanyFile, load_companies, render  # noqa: E402
from src.sources.ats.platforms import SUPPORTED_PLATFORMS, board_url_for, parse_board_url  # noqa: E402
from src.sources.ats.resolve import validate  # noqa: E402
from src.watch import net, page  # noqa: E402

REVIEWED = "## Reviewed"
CHECKED = "## Checked"
NOTES = "## Notes from 2025"
NOTES_LINE = "Research notes kept in 2025. Not checked: some of it may be out of date or wrong."
# How a company found through funding came in (src/funding/companies.py); kept as written
FUNDING = "## Found through funding"

# Lines of a Reviewed section the check acts on; anything else in it is kept as written.
_REVIEW_LINE = re.compile(r"^- \*\*(Website|Not this company|Job board|Not its job board):\*\* (https?://\S+)", re.M)
# A page whose only content is a script sending the visitor to /lander: a parked domain.
_LANDER = re.compile(r"location\.href\s*=\s*[\"']/lander", re.I)

_NOT_COMPANY_SITES = (
    "linkedin.com", "crunchbase.com", "glassdoor.com", "wellfound.com", "angel.co", "indeed.com",
    "twitter.com", "x.com", "facebook.com", "instagram.com", "youtube.com", "github.com", "medium.com",
    "ycombinator.com", "pitchbook.com", "techcrunch.com", "builtin.com", "weworkremotely.com",
    "greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "google.com", "bloomberg.com",
    "forbes.com", "reuters.com", "wikipedia.org", "apple.com", "otta.com", "welcometothejungle.com",
)
# Domain marketplaces and parking pages: a name for sale is not a company.
_PARKED = ("brandbucket.com", "namepros.com", "sedo.com", "dan.com", "afternic.com", "hugedomains.com",
           "squadhelp.com", "atom.com", "godaddy.com", "bodis.com", "parkingcrew.net", "undeveloped.com",
           "domainmarket.com", "buydomains.com", "porkbun.com", "namecheap.com", "spaceship.com")

_DOMAIN = re.compile(r"\b((?:https?://)?(?:www\.)?[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*\.(?:com|ai|io|co|net|org|tech|app|dev|health|xyz|club|so|us|eu|bio|inc|money|security|labs)(?:/[^\s)\]\"',]*)?)", re.I)
_CAREERS_WORDS = re.compile(r"\b(careers?|jobs|join(?:\s+us|\s+the\s+team)?|work\s+with\s+us|hiring|open\s+roles|we'?re\s+hiring)\b", re.I)


@dataclass
class Check:
    website: str = ""
    website_note: str = ""  # how the address was found
    loads: bool = False
    final_url: str = ""
    error: str = ""
    own_words: str = ""
    own_words_from: str = ""
    own_words_kind: str = "description"
    careers_url: str = ""
    platform: str = ""
    board_problem: str = ""  # why a board found could not be read
    board_note: str = ""  # how the board was found, when it was a guess
    also: List[str] = field(default_factory=list)  # other sites answering to the name
    board_url: str = ""
    roles: Optional[int] = None
    notes: List[str] = field(default_factory=list)
    parked: bool = False  # the address answers with a parking page


@dataclass
class Review:
    """Decisions taken by hand, from the file's Reviewed section. A re-run follows them."""
    site: str = ""
    not_sites: List[str] = field(default_factory=list)
    board: str = ""
    not_boards: List[str] = field(default_factory=list)


def split_review(body: str) -> Tuple[str, str]:
    """(the Reviewed section, the rest of the body)."""
    if not body.startswith(REVIEWED):
        return "", body
    m = re.match(r"## Reviewed.*?(?=^## |\Z)", body, re.S | re.M)
    return m.group(0).strip() + "\n", body[m.end():].lstrip("\n")


def review_of(company: CompanyFile) -> Review:
    section, _ = split_review(company.body)
    review = Review()
    for label, url in _REVIEW_LINE.findall(section):
        url = url.rstrip(".,;)")
        if label == "Website":
            review.site = url
        elif label == "Not this company":
            review.not_sites.append(url)
        elif label == "Job board":
            review.board = url
        else:
            review.not_boards.append(url)
    return review


def board_key(board) -> Tuple[str, str]:
    return (board.platform.value, (board.token or "").lower())


def rejected_boards(review: Review) -> set:
    return {board_key(b) for b in map(parse_board_url, review.not_boards) if b and b.token}


def host(url: str) -> str:
    return urlparse(url if "://" in url else "https://" + url).netloc.lower().removeprefix("www.")


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def name_core(name: str) -> str:
    core = re.sub(r"\(.*?\)|\b(inc|llc|ltd|co|company|corp|technologies|technology|labs?|ai|health|security|research)\b\.?", "", name, flags=re.I)
    return norm(core) or norm(name)


_PREFIXES = ("", "get", "try", "with", "use", "join", "go", "hey", "meet", "the")
_SUFFIXES = ("", "hq", "app", "ai", "labs", "health", "inc", "co", "tech", "io", "global", "data", "trials", "money")


def site_of(url: str) -> str:
    """The registered domain: bioagelabs.com for ir.bioagelabs.com."""
    parts = host(url).split(".")
    return ".".join(parts[-2:])


def label_of(h: str) -> str:
    """example for example.com and www.example.co.uk-style hosts alike."""
    return norm(h.split(".")[0] if h.count(".") <= 1 else h.rsplit(".", 2)[-2])


def host_matches(core: str, h: str) -> bool:
    """The host's name is the company's name, give or take a common prefix or suffix."""
    label = label_of(h)
    return any(label == f"{p}{core}{s}" for p in _PREFIXES for s in _SUFFIXES)


def notes_of(company: CompanyFile) -> str:
    """The 2025 notes only, without a section an earlier check wrote."""
    return company.body.split(NOTES, 1)[1] if NOTES in company.body else company.body


def candidate_sites(company: CompanyFile) -> List[Tuple[str, str]]:
    """(url, how it was found), best first. A site confirmed by hand is the only one."""
    from import_company_research import website

    review = review_of(company)
    if review.site:
        return [(review.site, "confirmed by hand")]
    out: List[Tuple[str, str]] = []
    notes = notes_of(company)
    given = website(notes) if NOTES in company.body else company.link
    if given:
        out.append((given, "from the 2025 notes"))
    core = name_core(company.name)
    for m in _DOMAIN.finditer(notes):
        d = m.group(1)
        h = host(d)
        if any(h == s or h.endswith("." + s) for s in _NOT_COMPANY_SITES):
            continue
        if core and host_matches(core, h):
            out.append(("https://" + h, "mentioned in the 2025 notes"))
    full = norm(re.sub(r"\(.*?\)|\b(inc|llc|ltd|corp)\b\.?", "", company.name, flags=re.I))
    for label in dict.fromkeys([full, core]):
        for tld in ("com", "ai", "io", "co", "dev"):
            out.append((f"https://{label}.{tld}", "guessed from the name"))
    seen, unique = {host(u) for u in review.not_sites}, []
    for url, how in out:
        if host(url) not in seen:
            seen.add(host(url))
            unique.append((url if "://" in url else "https://" + url, how))
    return unique


def looks_like(company: CompanyFile, found: page.Page, url: str) -> bool:
    core = name_core(company.name)
    signals = " ".join([found.best_title, found.site_name or "", found.title, host(url)])
    return bool(core) and core in norm(signals)


def find_board(base: str, html: str, skip: frozenset = frozenset()) -> Tuple[str, Optional[object]]:
    """(careers page, board) from a page's links and embedded addresses. When a page
    names several boards (an old one and a current one), the one with open roles wins.
    Boards in `skip` (rejected by hand) are passed over."""
    boards = []
    for href in [h for h, _ in page.read(html, base).links] + re.findall(r"https?://[^\s\"'<>]+", html):
        board = parse_board_url(href)
        if (board and board.token and board_key(board) not in skip
                and all(board_key(b) != board_key(board) for b in boards)):
            boards.append(board)
    if not boards:
        return "", None
    if len(boards) > 1:
        def roles(b) -> int:
            if b.platform not in SUPPORTED_PLATFORMS:
                return -1
            try:
                ok, count, _ = validate(b)
            except Exception:
                return -1
            return count if ok else 0
        boards.sort(key=roles, reverse=True)
    return base, boards[0]


_ROLES_CACHE: dict = {}


def board_roles(board) -> int:
    """Open roles on a board Scout can read; -1 when it cannot read the system."""
    key = (board.platform, (board.token or "").lower())
    if key not in _ROLES_CACHE:
        if board.platform not in SUPPORTED_PLATFORMS:
            _ROLES_CACHE[key] = -1
        else:
            try:
                ok, count, _ = validate(board)
                _ROLES_CACHE[key] = count if ok else 0
            except Exception:
                _ROLES_CACHE[key] = 0
    return _ROLES_CACHE[key]


def careers_links(base: str, html: str) -> List[str]:
    links = []
    for href, text in page.read(html, base).links:
        if host(href) and host(href) != host(base) and not parse_board_url(href):
            continue
        if _CAREERS_WORDS.search(text or "") or re.search(r"/(careers?|jobs|join|hiring)(/|$)", urlparse(href).path, re.I):
            links.append(href.split("#")[0])
    for path in ("/careers", "/jobs", "/company/careers", "/about/careers"):
        links.append(urljoin(base, path))
    return list(dict.fromkeys(links))[:6]


def other_sites(company: CompanyFile, chosen: str) -> List[str]:
    """Sites at the company's name (.com, .ai) that also look like it, besides the one chosen."""
    out = []
    full = norm(re.sub(r"\(.*?\)", "", company.name))
    for tld in ("com", "ai"):
        url = f"https://{full}.{tld}"
        if host(url) == host(chosen):
            continue
        try:
            r = net.get(url)
        except Exception:
            continue
        if host(r.url) != host(chosen) and looks_like(company, page.read(r.text, r.url), r.url):
            out.append(r.url)
    return out


def board_from_name(company: CompanyFile, skip: frozenset = frozenset()):
    """A board at the company's name on Ashby, Greenhouse or Lever, with open roles,
    other than those rejected by hand."""
    from src.sources.ats.platforms import ParsedBoard, Platform

    core = name_core(company.name)
    full = norm(re.sub(r"\(.*?\)|\b(inc|llc|ltd|corp)\b\.?", "", company.name, flags=re.I))
    for token in dict.fromkeys([full, core]):
        if len(token) < 4:
            continue
        for platform in (Platform.ASHBY, Platform.GREENHOUSE, Platform.LEVER):
            board = ParsedBoard(platform=platform, token=token)
            if board_key(board) in skip:
                continue
            try:
                ok, count, _ = validate(board)
            except Exception:
                continue
            if ok and count:
                return board
    return None


MIN_GUESS_OVERLAP = 0.08
OVERRIDE_MARGIN = 0.15
DEBUG = False

_STOP = set("""about their there these those which where while would could should company companies based
founded offers offer provides provide platform solutions solution services service products product focus focused
using users customers team teams build builds building world leading global helps their through across within other
including include includes known website contact information headquarters office located""".split())


def keywords(text: str, company: CompanyFile) -> set:
    name_words = set(norm_words(company.name))
    return {w for w in norm_words(text) if len(w) >= 5 and w not in _STOP and w not in name_words}


def norm_words(text: str) -> List[str]:
    return re.findall(r"[a-z]+", (text or "").lower())


def strip_port(url: str) -> str:
    p = urlparse(url)
    if p.port in (80, 443):
        p = p._replace(netloc=p.hostname)
    return p.geturl()


def check(company: CompanyFile) -> Check:
    result = Check()
    review = review_of(company)
    skip = frozenset(rejected_boards(review))
    not_hosts = {host(u) for u in review.not_sites}
    notes = keywords(notes_of(company)[:1500], company)
    loaded = []  # (score, order, url, how, response, found)
    for order, (url, how) in enumerate(candidate_sites(company)):
        if any(host(r[4].url) == host(url) or (r[3] == "from the 2025 notes" and site_of(r[4].url) == site_of(url)) for r in loaded):
            continue
        try:
            response = net.get(url, timeout=12 if how == "guessed from the name" else 25)
        except Exception as exc:  # unreachable: try the next candidate
            if how != "guessed from the name" and not result.error:
                result.website, result.website_note = url, how
                result.error = f"{type(exc).__name__}: {str(exc)[:80]}"
            continue
        if any(host(r[4].url) == host(response.url) for r in loaded) or host(response.url) in not_hosts:
            continue
        if any(site_of(response.url) == p for p in _PARKED) or _LANDER.search(response.text[:2000]):
            # the name is for sale or unused; nobody is home
            if how != "guessed from the name" and not result.error:
                result.website, result.website_note, result.parked = url, how, True
                result.error = "a parked domain"
            continue
        found = page.read(response.text, response.url)
        named = looks_like(company, found, response.url)
        if how == "guessed from the name" and not named:
            continue
        site = keywords(" ".join([found.description, found.best_title, found.text[:3000]]), company)
        overlap = len(notes & site) / max(len(notes), 1) if notes else 0.0
        if DEBUG:
            print(f"    {company.name}: {response.url} ({how}) overlap {overlap:.3f} named {named}")
        if how == "guessed from the name" and notes and overlap < MIN_GUESS_OVERLAP:
            continue  # same name, but nothing like what the notes describe
        full = norm(re.sub(r"\(.*?\)|\b(inc|llc|ltd|corp)\b\.?", "", company.name, flags=re.I))
        exact = any(label_of(host(u)) == full or host_matches(name_core(company.name), host(u)) for u in (url, response.url))
        score = overlap + (0.05 if named else 0.0) + (0.15 if exact else 0.0) + (0.10 if how != "guessed from the name" else 0.0)
        if DEBUG:
            print(f"      score {score:.3f} (exact name {exact})")
        loaded.append((score, -order, url, how, response, found, overlap))
    if loaded:
        full = norm(re.sub(r"\(.*?\)|\b(inc|llc|ltd|corp)\b\.?", "", company.name, flags=re.I))
        given = next((r for r in loaded if r[3] == "confirmed by hand"), None) or next(
            (r for r in loaded if r[3] == "from the 2025 notes" and looks_like(company, r[5], r[4].url)), None)
        if given is None:
            # No usable address in the notes: a site named exactly after the company comes first.
            exact = [r for r in loaded if label_of(host(r[4].url)) == full or label_of(host(r[2])) == full]
            given = max(exact, key=lambda r: (r[6], r[1]), default=None)
        chosen = given
        if given:
            # The default stands unless another site matches the notes clearly better:
            # twice as well, and by a real margin, which can be smaller when the
            # notes themselves mention that other address.
            def beats(r) -> bool:
                if r is given or r[6] < 2 * given[6]:
                    return False
                margin = r[6] - given[6]
                return margin >= OVERRIDE_MARGIN or (r[3] == "mentioned in the 2025 notes" and margin >= 0.05)

            challengers = [r for r in loaded if beats(r)]
            if challengers:
                chosen = max(challengers, key=lambda r: r[6])
        else:
            chosen = max(loaded, key=lambda r: (r[0], r[1]))
        _, _, url, how, response, found, overlap = chosen
        result = Check(website=url, website_note=how, loads=True, final_url=strip_port(response.url))
        result.also = [
            strip_port(r[4].url) for r in sorted(loaded, key=lambda r: -r[6])
            if r is not chosen and r[6] >= 0.1 and r[6] >= 0.8 * overlap and site_of(r[4].url) != site_of(response.url)
        ][:2]
        if given and chosen is not given and given[3] == "from the 2025 notes":
            result.notes.append(
                f"The address in the 2025 notes, {strip_port(given[4].url)}, describes a different "
                f"business (“{(given[5].description or given[5].best_title)[:90]}”); this one matches the notes better"
            )
        result.own_words = " ".join((found.description or "").split())
        if re.match(r"\s*(/\*|<|\{|@media|\.[\w-]+\s*\{)", result.own_words) or "{" in result.own_words[:200]:
            result.own_words = ""  # a site that put its stylesheet where its description goes
        if not result.own_words and found.best_title:
            result.own_words, result.own_words_kind = " ".join(found.best_title.split()), "title"
        result.own_words_from = strip_port(response.url)
        status = re.search(r"[^.]*\b(ceased operations|shut down|shutting down|winding down|acquired by|is now part of|has joined|have joined)\b[^.]*\.?", found.text[:4000], re.I)
        if status:
            result.notes.append(f"**Status:** the site says “{' '.join(status.group(0).split())[:160]}”")
        if host(response.url) != host(url):
            result.notes.append(f"{url} now redirects to {strip_port(response.url)}")
        # job board: confirmed by hand, else on the home page, else on a careers page;
        # an empty or dead board on the home page does not stop the search for a live one
        careers, board = "", parse_board_url(review.board) if review.board else None
        if board:
            result.board_note = "confirmed by hand"
        else:
            careers, board = find_board(response.url, response.text, skip)
        if not review.board and (not board or board_roles(board) <= 0):
            fallback = (careers, board) if board else None
            board = None
            for link in careers_links(response.url, response.text):
                try:
                    r = net.get(link)
                except Exception:
                    continue
                careers, board = find_board(r.url, r.text, skip)
                if board and board_roles(board) > 0:
                    break
                if board and (fallback is None or fallback[0] == response.url):
                    fallback = (careers, board)  # a careers page's board is the more current one
                board = None
                if not result.careers_url and r.status_code == 200 and _CAREERS_WORDS.search(page.read(r.text, r.url).best_title or ""):
                    result.careers_url = r.url
            if not board and fallback:
                careers, board = fallback
        if not board:
            board = board_from_name(company, skip)
            if board:
                result.board_note = "found by trying the company's name on the hiring system; confirm it is theirs"
        if board:
            result.careers_url = careers or result.careers_url
            attach_board(result, board)
        return result
    if not result.website:
        result.error = result.error or "no working website found"
    if review.board and parse_board_url(review.board):  # a site that blocks visits can still have a known board
        result.board_note = "confirmed by hand"
        attach_board(result, parse_board_url(review.board))
    return result


def attach_board(result: Check, board) -> None:
    """Record a board and, when Scout can read it, its open roles."""
    result.platform = board.platform.value
    if board.platform not in SUPPORTED_PLATFORMS:
        result.board_url = f"{board.platform.value}:{board.token}"
        return
    result.board_url = board_url_for(board.platform, board.token)
    try:
        ok, count, reason = validate(board)
        result.roles = count if ok else None
        if not ok and reason is not None:
            result.board_problem = {
                "board_empty": "it has no open roles",
                "board_unreachable": "it does not exist any more, or did not answer",
            }.get(getattr(reason, "value", str(reason)), str(getattr(reason, "value", reason)))
    except Exception:
        result.roles = None


PLATFORM_NAMES = {
    "greenhouse": "Greenhouse", "greenhouse_eu": "Greenhouse (EU)", "lever": "Lever", "ashby": "Ashby",
    "workable": "Workable", "smartrecruiters": "SmartRecruiters", "jazzhr": "JazzHR", "rippling": "Rippling",
    "workday": "Workday", "teamtailor": "Teamtailor", "personio": "Personio", "recruitee": "Recruitee",
}


def checked_section(c: Check, today: date) -> str:
    lines = [f"{CHECKED} ({today.day} {today:%B %Y})", ""]
    if c.loads:
        lines.append(f"- **Website:** {c.final_url or c.website} (loads; address {c.website_note})")
    elif c.website and c.parked:
        lines.append(f"- **Website:** {c.website} is a parked domain, with no company on it; address {c.website_note}")
    elif c.website:
        lines.append(f"- **Website:** {c.website} did not load ({c.error}); address {c.website_note}")
    else:
        lines.append("- **Website:** not found; add it to `link` above")
    for note in c.notes:
        lines.append(f"- {note}")
    for other in [o for o in c.also if site_of(o) != site_of(c.final_url or c.website)]:
        lines.append(f"- **Also at this name:** {other}. Check which site is this company")
    if c.own_words:
        label = "In its own words" if c.own_words_kind == "description" else "Its home page title"
        lines.append(f"- **{label}:** “{c.own_words}” ({c.own_words_from})")
    system = PLATFORM_NAMES.get(c.platform, c.platform.replace("_", " ").title())
    guess = f" ({c.board_note})" if c.board_note else ""
    if c.board_url and c.roles is not None:
        lines.append(f"- **Jobs:** {c.roles} open on its {system} board, {c.board_url}{guess}")
    elif c.board_url and "://" in c.board_url:
        why = c.board_problem or "Scout could not read it on this check"
        article = "an" if system[0].lower() in "aeiou" else "a"
        lines.append(f"- **Jobs:** the site links {article} {system} board ({c.board_url}){guess}, but {why}")
    elif c.board_url:
        lines.append(f"- **Jobs:** board on {system} ({c.board_url.split(':', 1)[1]}){guess}; Scout cannot read {system} boards yet")
    elif c.careers_url:
        lines.append(f"- **Jobs:** careers page at {c.careers_url}; no job board Scout recognises")
    elif c.loads:
        lines.append("- **Jobs:** no careers page or job board found from the home page")
    return "\n".join(lines) + "\n"


def previous_board(checked: str) -> str:
    """The board a previous check reported, from its Jobs line."""
    m = re.search(r"^- \*\*Jobs:\*\*[^\n]*?(https?://[^\s,()]+)", checked, re.M)
    return m.group(1) if m else ""


def same_url(a: str, b: str) -> bool:
    return bool(a) and a.rstrip("/").lower() == b.rstrip("/").lower()


def split_funding(body: str) -> Tuple[str, str]:
    """(the Found through funding section, the rest of the body)."""
    m = re.search(rf"(?ms)^{re.escape(FUNDING)}\n.*?(?=^## |\Z)", body)
    if not m:
        return "", body
    return m.group(0).strip() + "\n", (body[:m.start()] + body[m.end():]).strip()


def updated(company: CompanyFile, c: Check, today: date) -> CompanyFile:
    review_section, body = split_review(company.body)
    funding_section, body = split_funding(body)
    review = review_of(company)
    old_checked = ""
    if body.startswith(CHECKED):  # checked before: replace the old check
        rest = body.split("\n" + NOTES, 1)
        old_checked = rest[0]
        body = (NOTES + rest[1]) if len(rest) == 2 else ""
    if body and not body.startswith(NOTES):
        old = re.sub(r"^## About\n+", "", body)
        old = old.replace("\n## Contact\n", "\n### Contact\n")
        body = f"{NOTES}\n\n{NOTES_LINE}\n\n{old}"
    new = CompanyFile(**{k: getattr(company, k) for k in ("name", "type", "link", "board_url", "comments", "origin")})
    if c.loads:
        new.link = c.final_url or c.website
    else:
        new.link = c.website  # the address in the notes that did not load, or nothing
    # board_url: a board confirmed by hand wins; a rejected one goes; otherwise the
    # check fills an empty field, or replaces a board it chose itself last time,
    # and leaves a board someone typed in alone
    found = c.board_url if "://" in c.board_url else ""
    if review.board:
        new.board_url = review.board
    elif any(same_url(company.board_url, b) for b in review.not_boards):
        new.board_url = found
    elif found and (not company.board_url or same_url(company.board_url, previous_board(old_checked))):
        new.board_url = found
    section = checked_section(c, today)
    if company.origin == "funding":  # its address came from the funders' records, not from notes
        section = section.replace("from the 2025 notes", "from the funding records")
    new.body = (review_section + "\n" if review_section else "") + section \
        + ("\n" + funding_section if funding_section else "") + ("\n" + body if body else "")
    return new


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--only", action="append", help="company name (repeatable)")
    parser.add_argument("--all", action="store_true", help="also the companies that came from the sheet")
    parser.add_argument("--origin", help="only companies from this origin (company-research, sheet, funding)")
    parser.add_argument("--dry-run", action="store_true", help="print what would be written")
    parser.add_argument("--debug", action="store_true", help="show each site tried and how well it matched")
    args = parser.parse_args()
    global DEBUG
    DEBUG = args.debug

    today = date.today()
    companies = load_companies(COMPANIES_DIR)
    if args.only:
        wanted = {n.lower() for n in args.only}
        companies = [c for c in companies if c.name.lower() in wanted]
    elif args.origin:
        companies = [c for c in companies if c.origin == args.origin]
    elif not args.all:
        companies = [c for c in companies if c.origin == "company-research"]

    tally = {"loads": 0, "board": 0, "readable": 0, "missing": 0}
    for company in companies:
        result = check(company)
        tally["loads"] += result.loads
        tally["board"] += bool(result.board_url)
        tally["readable"] += result.roles is not None
        tally["missing"] += not result.loads
        new = updated(company, result, today)
        if args.dry_run:
            print(f"===== {company.name}\n" + checked_section(result, today))
        else:
            company.path.write_text(render(new), encoding="utf-8")
            jobs = f"{result.roles} roles" if result.roles is not None else (result.platform or "-")
            print(f"  {company.name[:34]:<34} {'ok ' if result.loads else 'no '} {host(new.link)[:30]:<30} {jobs}")
    print(
        f"{len(companies)} checked: {tally['loads']} websites load, {tally['missing']} not found or down, "
        f"{tally['board']} job boards found, {tally['readable']} of them readable by Scout"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
