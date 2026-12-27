"""From who funds what to the hiring watch: organisations on the watch's topics that the
company list does not have yet, written into companies/ so Scout finds and follows their
job boards (scripts/check_companies.py, then `scout sync` and `scout snapshot`).

Universities are left out: their jobs are not on the boards Scout reads. Each file says
how the organisation was found: its funders, the amounts and rounds the funders publish,
its topics, and its place on the AI safety field map. Grant descriptions are not copied,
since some name the people paid.
"""

from __future__ import annotations

from datetime import date
from typing import Dict, Iterable, List, Tuple

from src.companies import COMPANIES_DIR, CompanyFile, load_companies, render, slug
from src.funding.names import norm_name, site_domain

ORIGIN = "funding"
SECTION = "## Found through funding"


# NSF's awards are also federal awards, so the two US government sources often hold the
# same grant twice; for "two or more funders" they count as one.
SAME_GRANTS = {"us-federal-contracts-and-grants": "us-national-science-foundation"}


def strong_signal(org: dict) -> bool:
    """Backed by two or more funders, by an AI safety fund, or on the AI safety field map."""
    funders = {SAME_GRANTS.get(f, f) for f in org["funders"]}
    return len(funders) >= 2 or bool(org["focus_from"]) or org["on_map"]


def candidates(data: dict, everything: bool = False, followed: Iterable[Tuple[str, str]] = ()) -> List[dict]:
    """Organisations on the watch's topics, not universities, that the hiring watch does not
    follow yet: not in companies/, and not among `followed` ((name, link) pairs of the
    companies Scout already reads, the 80,000 Hours board's included)."""
    known = [(c.name, c.link) for c in load_companies(COMPANIES_DIR)] + list(followed)
    names = {norm_name(name) for name, _ in known}
    sites = {site_domain(link) for _, link in known if link}
    out = []
    for org in data["orgs"]:
        if not org["topics"] or org["kind"] == "university":
            continue
        if norm_name(org["name"]) in names or (org["site"] and org["site"] in sites):
            continue
        if everything or strong_signal(org):
            names.add(norm_name(org["name"]))         # two organisations by one name: the first only
            out.append(org)
    return out


def _money(n: float) -> str:
    return f"${n / 1e6:.1f}M" if n >= 1e6 else f"${round(n / 1e3)}k" if n >= 1e3 else f"${round(n)}"


def section(org: dict, data: dict, today: date) -> str:
    funders = {f["id"]: f for f in data["funders"]}
    labels = {t["key"]: t["label"] for t in data["topics"]}
    lines = [SECTION, "",
             f"Added {today.day} {today:%B %Y}: funders Scout reads back it, and it works on the research "
             f"watch's topics.", ""]
    for fid in org["funders"]:
        grants = [g for g in org["grants"] if g["funder"] == fid]
        bits = []
        for g in grants[:4]:
            detail = ", ".join(x for x in (g["round"], _money(g["amount_usd"]) if g["amount_usd"] else None) if x)
            if detail:
                bits.append(detail)
        more = f" and {len(grants) - 4} more" if len(grants) > 4 else ""
        lines.append(f"- **{funders[fid]['name']}**" + (f": {'; '.join(bits)}{more}" if bits else ""))
    lines.append(f"- **Topics:** {', '.join(labels[t] for t in org['topics'] if t in labels)}")
    if org["focus_from"]:
        lines.append(f"- **Counted as AI safety:** funded by "
                     f"{' and '.join(funders[f]['name'] for f in org['focus_from'])}")
    if org["map_categories"]:
        lines.append(f"- **On AISafety.com's field map:** {org['map_categories']}")
    return "\n".join(lines) + "\n"


def write(orgs: List[dict], data: dict, today: date) -> List[CompanyFile]:
    written = []
    taken = {p.stem for p in COMPANIES_DIR.glob("*.md")}
    for org in orgs:
        name = slug(org["name"])
        stem, n = name, 2
        while stem in taken:
            stem, n = f"{name}-{n}", n + 1
        taken.add(stem)
        company = CompanyFile(name=org["name"], type="employer", link=org["url"] or "", origin=ORIGIN,
                              body=section(org, data, today), path=COMPANIES_DIR / f"{stem}.md")
        company.path.write_text(render(company), encoding="utf-8")
        written.append(company)
    return written
