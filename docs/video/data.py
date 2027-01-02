"""Write docs/video/data.js, the numbers and names the video shows, from the public copy's data.

    python docs/video/data.py _site        # _site is what `make page` builds

Every count on screen comes from here. The video follows one company to its funder and on to that funder's other
companies, so this fails if the funder's list no longer fits the picture (five others, plus the company itself).
"""
import json
import sys
from pathlib import Path

COMPANY, FUNDER = "Goodfire", "menlo-ventures"
ROOM = 5   # other companies the picture has places for
SEEN = "2026-12-28"   # the day of the note in the video
SHORT = {   # names too long for a slip
    "Papers funded by Open Philanthropy": "Open Philanthropy papers", "Papers funded by NSF": "NSF-funded papers",
    "Papers funded by DARPA": "DARPA-funded papers", "Montreal AI Ethics Institute": "Montreal AI Ethics",
    "Papers funded by Schmidt Sciences": "Schmidt Sciences papers", "Papers funded by the European Research Council": "ERC-funded papers",
    "Papers funded by the Future of Life Institute": "Future of Life papers", "Papers funded by UK Research and Innovation": "UKRI-funded papers",
    "UK AI Security Institute": "UK AISI", "arXiv: knowledge editing and latent knowledge": "arXiv: knowledge editing",
}


def main(site: str) -> None:
    data = Path(site) / "data"
    meta, hiring, backers = (json.loads((data / f"{n}.json").read_text(encoding="utf-8")) for n in ("meta", "hiring", "backers"))
    known = backers["companies"]
    open_now = {c["name"]: len(c["roles"]) for c in hiring["companies"] if c["roles"]}
    funded = {n for n in open_now if known.get(n, {}).get("funders")}
    others = sorted((n for n in funded if FUNDER in known[n]["funders"] and n != COMPANY), key=lambda n: -open_now[n])
    if COMPANY not in open_now or FUNDER not in known[COMPANY]["funders"] or len(others) != ROOM:
        sys.exit(f"{COMPANY} or {FUNDER} changed ({len(others)} others: {others}): choose another example in {__file__}")
    # people's own pages are sources too; their names stay off the video
    sources = [s["name"] for s in meta["sources"] if s["name"] != "Saved by hand"]   # what Scout reads by itself
    people = ("David Bau", "Neel Nanda")
    out = {
        "asOf": hiring["run"]["at"][:10], "seen": SEEN, "sources": len(sources),
        "names": [SHORT.get(n, n) for n in sources if not n.startswith(people)],
        "roles": sum(open_now.values()), "companies": len(open_now), "funded": len(funded),
        "company": {"name": COMPANY, "roles": open_now[COMPANY],
                    "titles": [r["title"] for c in hiring["companies"] if c["name"] == COMPANY for r in c["roles"]]},
        "funder": next(f["name"] for f in backers["funders"] if f["id"] == FUNDER),
        "others": [{"name": n, "roles": open_now[n]} for n in others],
    }
    target = Path(__file__).with_name("data.js")
    target.write_text("// Written by data.py from the public copy's data.\nwindow.DATA = " + json.dumps(out, indent=1, ensure_ascii=False) + ";\n", encoding="utf-8")
    print(f"{target}: {out['sources']} sources, {out['roles']} roles at {out['companies']} companies, {out['funded']} with a known funder")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "_site")
