"""Import the Company Research tab of a spreadsheet into companies/*.md.

Reads ONLY the "Company Research" tab (Company, Company Info, Contact Info) of an
.xlsx file. Other tabs, such as outreach trackers or contact lists, are never
opened. Before anything is written, details about people come out:

- email addresses, except shared inboxes (careers@, info@, hello@, ...)
- phone numbers
- links to personal LinkedIn profiles (/in/); company pages (/company/) stay
- people's names listed in ~/.scout/private-names.txt (one per line). That list
  is personal data itself, so it lives in ~/.scout and never in this repository.

    python scripts/import_company_research.py FILE.xlsx            # write companies/
    python scripts/import_company_research.py FILE.xlsx --names    # list name-like words to review

Standard library only.
"""

from __future__ import annotations

import argparse
import re
import sys
import zipfile
from pathlib import Path
from typing import Dict, List
from urllib.parse import urlparse
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.companies import COMPANIES_DIR, CompanyFile, slug, write_company  # noqa: E402

TAB = "Company Research"
PRIVATE_NAMES = Path.home() / ".scout" / "private-names.txt"

_M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

SHARED_INBOXES = {
    "info", "contact", "contactus", "hello", "hi", "careers", "career", "jobs", "job", "recruiting",
    "recruitment", "talent", "hiring", "apply", "hr", "people", "team", "support", "help", "press",
    "media", "pr", "news", "sales", "partners", "partnerships", "business", "bd", "legal", "privacy",
    "security", "admin", "office", "general", "inquiries", "enquiries", "feedback", "marketing",
    "investors", "ir", "community", "founders", "founder", "hq", "ops", "operations",
}

_EMAIL = re.compile(r"\b([A-Za-z0-9._%+-]+)@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_PHONE = re.compile(r"(?<![\w/])\+?\(?\d[\d\s().-]{7,}\d(?![\w/])")
_PERSON_PROFILE = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/in/[^\s)\]>,]+", re.I)
_PHONE_LINE = re.compile(r"^\s*[-*•]?\s*(?:phone|mobile|tel|telephone|fax|whatsapp)\b[^\n]*$", re.I | re.M)


def read_tab(path: Path, tab: str = TAB) -> List[Dict[str, str]]:
    """Rows of one tab as {column letter: text}. No other tab is read."""
    z = zipfile.ZipFile(path)
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(f"{{{_M}}}si"):
            shared.append("".join(t.text or "" for t in si.iter(f"{{{_M}}}t")))
    workbook = ET.fromstring(z.read("xl/workbook.xml"))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    for sheet in workbook.find(f"{{{_M}}}sheets"):
        if sheet.get("name") != tab:
            continue
        target = rels[sheet.get(f"{{{_R}}}id")].removeprefix("/xl/").removeprefix("xl/")
        data = ET.fromstring(z.read("xl/" + target))
        rows = []
        for r in data.find(f"{{{_M}}}sheetData"):
            row = {}
            for c in r:
                col = re.match(r"[A-Z]+", c.get("r")).group(0)
                v = c.find(f"{{{_M}}}v")
                if c.get("t") == "s" and v is not None:
                    value = shared[int(v.text)]
                elif c.get("t") == "inlineStr":
                    value = "".join(t.text or "" for t in c.iter(f"{{{_M}}}t"))
                else:
                    value = v.text if v is not None else ""
                row[col] = (value or "").strip()
            if any(row.values()):
                rows.append(row)
        return rows
    raise SystemExit(f"no tab named {tab!r} in {path}")


def load_private_names(path: Path = PRIVATE_NAMES) -> List[str]:
    if not path.exists():
        return []
    names = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    return sorted({n for n in names if n and not n.startswith("#")}, key=len, reverse=True)


_PEOPLE_HEADING = re.compile(
    r"^\W*(key people|leadership team|leadership|key personnel|team members|executive team|management team|"
    r"founders and leadership|founding team|notable people)\b",
    re.I,
)
_OTHER_HEADINGS = {
    "contact information", "contact info", "contact", "contact details", "additional notes", "additional information",
    "additional details", "additional context", "benefits and culture", "benefits", "culture", "company details",
    "company description", "company overview", "summary", "how to apply", "application process",
    "office locations", "locations", "headquarters", "headquarters address", "careers", "hiring",
    "open roles", "open positions", "current openings", "job openings", "social media", "socials", "website",
    "funding", "investors", "mission", "products", "product", "work environment", "core focus",
    "target market", "key features", "global presence", "recent news", "news",
}


def drop_people_sections(text: str) -> str:
    """Remove whole sections about people (Key People, Leadership, ...): from the
    heading to the next ordinary heading, or to the end of the text."""
    out: List[str] = []
    skipping = False
    for line in text.splitlines():
        bare = re.sub(r"[^a-z &]", "", line.lower()).strip()
        if _PEOPLE_HEADING.match(line.strip()) and len(line.strip()) < 120:
            skipping = True
            continue
        if skipping and bare.rstrip(":") in _OTHER_HEADINGS:
            skipping = False
        if not skipping:
            out.append(line)
    return "\n".join(out)


def clean(text: str, names: List[str]) -> str:
    """Text with details about people taken out."""
    if not text:
        return ""
    text = drop_people_sections(text)

    def email(m: re.Match) -> str:
        local = re.split(r"[.+_-]", m.group(1).lower())[0]
        return m.group(0) if local in SHARED_INBOXES else "(personal email removed)"

    text = _PERSON_PROFILE.sub("(personal profile removed)", text)
    text = _EMAIL.sub(email, text)
    text = _PHONE_LINE.sub("", text)
    text = _PHONE.sub("(phone number removed)", text)
    present = [n for n in names if re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", text)]
    for name in present:
        text = re.sub(r"(?<!\w)" + re.escape(name) + r"(?!\w)", "(name removed)", text)
    # The same people by surname alone, later in the same text ("Example said ...").
    for name in present:
        surname = name.split()[-1]
        if len(surname) >= 3:
            text = re.sub(r"(?<![\w-])" + re.escape(surname) + r"(?![\w-])", "(name removed)", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# Words that start with a capital letter but are not names, for --names.
_NOT_NAMES = set(
    """The A An And Of In On At For To By With From As Or Inc Inc. LLC Ltd Ltd. Co Co. Corp Corporation Company
    AI ML API Labs Lab Research Health Technologies Technology Systems Security Money Street St Avenue Ave Road Rd
    Floor Suite Building Boulevard Blvd Drive Way Square Place Park Plaza Center Centre North South East West New
    York San Francisco Los Angeles Palo Alto Mountain View Bay Area Seattle Boston Austin Chicago Denver London
    Paris Berlin Stockholm Sweden Bulgaria Sofia United States Kingdom America USA US UK EU Europe Email Website
    Contact Information Headquarters Office Offices Address Phone LinkedIn Careers Career Recruitment General How
    Apply Role Roles Job Jobs Team Teams Remote Hiring Wellfound AngelList Glassdoor Indeed Twitter X GitHub
    Engineer Engineering Software Senior Staff Product Manager Data Science Scientist Machine Learning Founded
    Founder Founders CEO CTO COO CFO Chief Officer Head Director President Vice VP Executive Note Notes Summary
    Series Seed Funding Investors Investor Capital Ventures Partners Fund Google Microsoft Amazon Meta Apple OpenAI
    Anthropic Nvidia NVIDIA Y Combinator Sequoia Andreessen Horowitz Accel Kleiner Perkins Lightspeed Benchmark
    Monday Tuesday Wednesday Thursday Friday January February March April May June July August September October
    November December Pacific Time Eastern Central Standard Terms Use Privacy Policy Form Forms Page Portal""".split()
)
_NAME_SPAN = re.compile(r"\b([A-ZÀ-Þ][a-zà-ÿ'’-]+(?:\s+(?:[A-Z]\.\s*)?[A-ZÀ-Þ][a-zà-ÿ'’-]+){1,2})\b")


def name_candidates(rows: List[Dict[str, str]], names: List[str]) -> Dict[str, int]:
    """Two- and three-word capitalised spans that might be people, still in the text."""
    counts: Dict[str, int] = {}
    for row in rows:
        company_words = set(row.get("A", "").split())
        for col in ("B", "C"):
            text = clean(row.get(col, ""), names)
            for span in _NAME_SPAN.findall(text):
                words = span.split()
                if any(w.strip(".,") in _NOT_NAMES or w in company_words for w in words):
                    continue
                counts[span] = counts.get(span, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


_WEBSITE = re.compile(r"\bwebsite\W{0,3}\s*(?:\(|\[)?\s*((?:https?://)?(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/[^\s)\]]*)?)", re.I)


def website(text: str) -> str:
    """The company's own address, from the first "Website: ..." in its research."""
    m = _WEBSITE.search(text)
    if not m:
        return ""
    url = m.group(1).rstrip(".,;")
    if not url.startswith("http"):
        url = "https://" + url
    return url


def body_for(info: str, contact: str) -> str:
    parts = []
    if info:
        parts += ["## About", "", info]
    if contact:
        parts += ["", "## Contact", "", contact]
    return "\n".join(parts).strip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("xlsx", type=Path)
    parser.add_argument("--names", action="store_true", help="list name-like words still in the text, to review")
    parser.add_argument("--out", type=Path, default=COMPANIES_DIR)
    parser.add_argument("--overwrite", action="store_true", help="replace files this script wrote before")
    args = parser.parse_args()

    rows = read_tab(args.xlsx)
    header, rows = rows[0], rows[1:]
    if (header.get("A"), header.get("B"), header.get("C")) != ("Company", "Company Info", "Contact Info"):
        raise SystemExit(f"unexpected columns in {TAB!r}: {header}")
    names = load_private_names()

    if args.names:
        for span, n in name_candidates(rows, names).items():
            print(f"{n:3}  {span}")
        return 0

    args.out.mkdir(parents=True, exist_ok=True)
    written = 0
    counts: Dict[str, int] = {}
    for row in rows:
        counts[row.get("A", "").strip().lower()] = counts.get(row.get("A", "").strip().lower(), 0) + 1
    for row in rows:
        name = row.get("A", "").strip()
        if not name:
            continue
        info, contact = clean(row.get("B", ""), names), clean(row.get("C", ""), names)
        link = website(info + "\n" + contact)
        if counts[name.lower()] > 1:
            # different companies share a name in the sheet: tell them apart by website
            name = f"{name} ({urlparse(link).netloc.removeprefix('www.') or 'no website'})"
        company = CompanyFile(
            name=name, type="employer", link=link, body=body_for(info, contact), origin="company-research"
        )
        write_company(company, args.out, overwrite=args.overwrite)
        written += 1
    kept = "" if args.overwrite else " (files already there left alone; --overwrite replaces them)"
    print(f"{written} companies from {TAB!r} written to {args.out}{kept}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
