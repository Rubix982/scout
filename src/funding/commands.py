"""`scout funding ...`: read who funds what, learn what the funded organisations do,
and list the ones on the watch's topics."""

from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from typing import Callable, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

from src.db.init import close_con, get_con
from src.funding import readers, store, view
from src.funding.names import not_an_organisation, site_domain
from src.funding.readers import Reading
from src.funding.store import Funder
from src.watch import net

NSF_API = "https://api.nsf.gov/services/v1/awards.json"
NSF_FIELDS = "id,title,awardeeName,fundsObligatedAmt,estimatedTotalAmt,startDate,date,fundProgramName,abstractText"
NSF_PAGE = 25
USASPENDING_API = "https://api.usaspending.gov/api/v2/search/spending_by_award/"
USASPENDING_GROUPS = {"contracts": ["A", "B", "C", "D"], "grants": ["02", "03", "04", "05"]}
MAX_PAGES = 8                      # per query, so one broad query cannot run away
REFRESH_EVERY = timedelta(days=7)
# Readers whose answer is the whole list: what it no longer holds is removed (a search
# whose topic words changed, a grantee now known to be a person). A portfolio page
# keeps what it once listed, marked as no longer listed.
SEARCHES = {"nsf", "usaspending", "sff", "eafunds"}
DESCRIBE_PER_RUN = 150
DESCRIBE_WORKERS = 8


def _nsf(f: Funder, relevant: Callable[[str, str], bool]) -> Reading:
    since = datetime.fromisoformat(str(f.options.get("since", "2024-01-01"))).strftime("%m/%d/%Y")
    grants = {}
    for query in f.options.get("queries", []):
        for page in range(MAX_PAGES):
            payload = net.get(NSF_API, params={
                "keyword": query, "dateStart": since, "printFields": NSF_FIELDS,
                "rpp": NSF_PAGE, "offset": page * NSF_PAGE + 1,
            }).json()
            for g in readers.read_nsf(payload, relevant).grants:
                grants[g.ref] = g
            if len(payload.get("response", {}).get("award", [])) < NSF_PAGE:
                break
    return Reading(list(grants.values()))


def _usaspending(f: Funder, relevant: Callable[[str, str], bool]) -> Reading:
    since = str(f.options.get("since", "2024-01-01"))
    grants = {}
    for query in f.options.get("queries", []):
        for codes in USASPENDING_GROUPS.values():
            for page in range(1, MAX_PAGES + 1):
                payload = net.post_json(USASPENDING_API, {
                    "filters": {"keywords": [query], "award_type_codes": codes,
                                "time_period": [{"start_date": since, "end_date": date.today().isoformat()}]},
                    "fields": readers.USASPENDING_FIELDS, "limit": 100, "page": page,
                    "sort": "Award Amount", "order": "desc",
                }).json()
                for g in readers.read_usaspending(payload, relevant).grants:
                    grants[g.ref] = g
                if not payload.get("page_metadata", {}).get("hasNext"):
                    break
    return Reading(list(grants.values()))


def read_funder(f: Funder, relevant: Callable[[str, str], bool]) -> Reading:
    """Read one funder's list from the network."""
    url = f.fetch_url or f.url
    if f.reader == "nsf":
        return _nsf(f, relevant)
    if f.reader == "usaspending":
        return _usaspending(f, relevant)
    page = net.get(url).text
    if f.reader == "sff":
        return readers.read_sff(page)
    if f.reader == "eafunds":
        return readers.read_eafunds(page, str(f.options["fund"]))
    if f.reader == "a16z":
        return readers.read_a16z(page)
    if f.reader == "paths":
        return readers.read_portfolio_paths(page, url, str(f.options["item_path"]))
    if f.reader == "links":
        link_text = f.options.get("link_text")
        return readers.read_portfolio_links(page, url, str(link_text) if link_text else None)
    raise ValueError(f"unknown reader {f.reader!r}")


def fetch(only: Optional[str] = None, quiet: bool = False) -> Tuple[int, int]:
    """Read every funder (or those whose name contains `only`), then store it all at once,
    so the database is held only for the writing. Returns (funders read, failures)."""
    say = (lambda *a: None) if quiet else print
    funders, map_spec = store.load_config()
    relevant = view.relevance()
    store.ensure()
    store.with_db(lambda: store.sync_funders(funders))
    close_con()

    results: List[Tuple[Funder, Optional[Reading], Optional[str]]] = []
    for f in funders:
        if only and only.lower() not in f.name.lower():
            continue
        if f.reader == "none":
            say(f"  {f.name}: not read ({f.note})")
            continue
        try:
            reading = read_funder(f, relevant)
            if not reading.grants:
                raise ValueError("the page was read but no organisations were found on it")
            results.append((f, reading, None))
            extra = f", {reading.left_out} grants to people left out" if reading.left_out else ""
            say(f"  {f.name}: {len(reading.grants)} grants or listings{extra}")
        except Exception as exc:  # one funder's failure must not stop the others
            results.append((f, None, f"{type(exc).__name__}: {exc}"))
            say(f"  {f.name}: failed ({type(exc).__name__}: {exc})")
    field_map = None
    if not only and map_spec.get("url"):
        try:
            field_map = readers.read_field_map(net.get(map_spec["url"]).text)
            say(f"  {map_spec.get('name', 'field map')}: {len(field_map)} organisations")
        except Exception as exc:
            say(f"  {map_spec.get('name', 'field map')}: failed ({type(exc).__name__}: {exc})")

    at = datetime.now()

    def save():
        for f, reading, error in results:
            if reading is not None:
                store.save_reading(f.funder_id, reading.grants, reading.left_out, at,
                                   replace=f.reader in SEARCHES)
            else:
                store.save_failure(f.funder_id, error or "failed", at)
        if field_map:
            store.save_map(field_map, at)

    try:
        store.with_db(save)
    finally:
        close_con()
    return len(results), sum(1 for _, r, _ in results if r is None)


MAX_REDIRECTS = 5


class NotAnOrganisationsSite(Exception):
    """A redirect to LinkedIn, X, Google or another site Scout never reads."""


def fetch_site(url: str):
    """Fetch a company's page, following redirects one at a time and refusing any that
    leads to a site that is not an organisation's own (a company domain that now sends
    visitors to a person's LinkedIn profile, say): Scout never reads those."""
    for _ in range(MAX_REDIRECTS + 1):
        if not_an_organisation(site_domain(url)):
            raise NotAnOrganisationsSite(site_domain(url) or url)
        response = net.get(url, timeout=20, waits=(), allow_redirects=False)
        if response.status_code in (301, 302, 303, 307, 308) and response.headers.get("Location"):
            url = urljoin(url, response.headers["Location"])
            continue
        return response
    raise NotAnOrganisationsSite("too many redirects")


def _read_one(site_key: str, url: str, why: str) -> tuple:
    at = datetime.now()
    try:
        response = fetch_site(url)
        facts = readers.read_site(response.text, response.url, funder_page=(why == "funder page"))
        return site_key, facts, "ok", at
    except NotAnOrganisationsSite as exc:
        return site_key, None, f"refused: {exc}"[:60], at
    except Exception as exc:
        return site_key, None, type(exc).__name__[:60], at


def describe(limit: int = DESCRIBE_PER_RUN, quiet: bool = False, workers: int = DESCRIBE_WORKERS) -> int:
    """Learn what funded companies do: read the company's own site when a funder links it,
    otherwise the funder's page about it (which also gives the company's site). Each is
    read once. Several sites are read at a time, but one website's pages only one after
    another (a firm's pages about its companies all live on its own site). Results are
    stored in batches, so the database is held only for the writing."""
    say = (lambda *a: None) if quiet else print
    store.ensure()
    todo = store.with_db(lambda: store.sites_to_check(limit))
    close_con()
    by_host: Dict[str, list] = defaultdict(list)
    for item in todo:
        by_host[urlparse(item[1]).netloc].append(item)

    def host_queue(items: list) -> list:
        return [_read_one(*item) for item in items]

    done, batch = 0, []

    def flush():
        try:
            store.with_db(lambda: [store.save_site(*item) for item in batch])
        finally:
            close_con()
        batch.clear()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        # one host per task, so a host never sees two requests at once; the busiest first
        futures = [pool.submit(host_queue, items) for items in sorted(by_host.values(), key=len, reverse=True)]
        for future in as_completed(futures):
            for result in future.result():
                batch.append(result)
                done += 1
                if len(batch) >= 50:
                    flush()
                    say(f"  {done}/{len(todo)} read")
    flush()
    return done


def cmd_fetch(args) -> int:
    print(f"scout funding fetch, {datetime.now():%Y-%m-%d %H:%M}")
    n, failed = fetch(only=args.only)
    print(f"read {n} funders, {failed} failed")
    if not args.only and args.describe:
        print(f"reading what up to {args.describe} funded companies do")
        print(f"  {describe(args.describe)} read")
    return 1 if n and failed == n else 0


def cmd_describe(args) -> int:
    print(f"read {describe(args.limit)} sites")
    return 0


def refresh_if_due(describe_limit: int = DESCRIBE_PER_RUN) -> Optional[str]:
    """Part of the daily run: read the funders again once a week, and learn about a
    few more companies every day. Returns a line for the log, or None."""
    store.ensure()
    last = store.with_db(store.last_full_fetch)
    close_con()
    lines = []
    if last is None or datetime.now() - last >= REFRESH_EVERY:
        n, failed = fetch(quiet=True)
        lines.append(f"funding: read {n} funders, {failed} failed")
    read = describe(describe_limit, quiet=True)
    if read:
        lines.append(f"funding: read {read} company sites")
    return "; ".join(lines) or None


def cmd_funders(_args) -> int:
    store.ensure()
    for f in view.funder_rows():
        when = f["last_fetched_at"][:16].replace("T", " ") if f["last_fetched_at"] else "never"
        state = f["note"] if f["reader"] == "none" else (f["last_error"] if f["last_status"] == "error" else
                                                         f"{f['organisations']} organisations")
        print(f"{f['kind']:<12} {f['name']:<42} {when:<16}  {state}")
    close_con()
    return 0


def cmd_orgs(args) -> int:
    store.ensure()
    data = view.funding()
    close_con()
    shown = [o for o in data["orgs"] if (o["topics"] if not args.topic else args.topic in o["topics"])]
    shown = [o for o in shown if not args.hiring or o["hiring"]]
    for o in shown[: args.limit]:
        funders = ", ".join(data["funder_names"][f] for f in o["funders"])
        hiring = f"  hiring: {o['hiring']['open']} open" if o["hiring"] else ""
        print(f"{o['name']:<40} {','.join(o['topics']):<28} {funders}{hiring}")
    print(f"{len(shown)} organisations")
    return 0


def cmd_companies(args) -> int:
    """Organisations on the topics that the company list lacks; with --write, add them to companies/."""
    from src.funding import companies

    store.ensure()
    data = store.with_db(view.funding)
    followed = store.with_db(lambda: get_con().execute(
        "SELECT company_name, COALESCE(link, '') FROM companies").fetchall())
    close_con()
    found = companies.candidates(data, everything=args.all, followed=followed)
    for org in found:
        print(f"  {org['name'][:40]:<40} {org['kind']:<12} {org['site'] or '-':<28} "
              f"{', '.join(data['funder_names'][f] for f in org['funders'])[:70]}")
    print(f"{len(found)} organisations on your topics that the hiring watch does not follow yet"
          + ("" if args.all else " (two or more funders, an AI safety fund, or the field map)"))
    if args.write and found:
        written = companies.write(found, data, date.today())
        print(f"wrote {len(written)} files to companies/; next: "
              "python scripts/check_companies.py --origin funding, then make sync and make snapshot")
    return 0


def register(sub: argparse._SubParsersAction) -> dict:
    funding = sub.add_parser("funding", help="who funds what: grants and portfolios, narrowed to the watch's topics")
    fsub = funding.add_subparsers(dest="funding_command", required=True)

    p = fsub.add_parser("fetch", help="read every funder's list (see src/funding/funders.toml)")
    p.add_argument("--only", help="read only funders whose name contains this")
    p.add_argument("--describe", type=int, default=DESCRIBE_PER_RUN,
                   help=f"then read up to this many company sites (default {DESCRIBE_PER_RUN}; 0 for none)")

    p = fsub.add_parser("describe", help="read what funded companies do, from their sites")
    p.add_argument("--limit", type=int, default=DESCRIBE_PER_RUN)

    fsub.add_parser("funders", help="list funders and their last read")

    p = fsub.add_parser("companies", help="organisations on the topics that companies/ lacks; --write adds them")
    p.add_argument("--write", action="store_true", help="write a file in companies/ for each")
    p.add_argument("--all", action="store_true",
                   help="every one, not only those with two or more funders, an AI safety fund or the field map")

    p = fsub.add_parser("orgs", help="list funded organisations on the watch's topics")
    p.add_argument("--topic", help="one topic key from seeds.toml (interpretability, safety, ...)")
    p.add_argument("--hiring", action="store_true", help="only those with open roles Scout follows")
    p.add_argument("--limit", type=int, default=60)

    return {"fetch": cmd_fetch, "describe": cmd_describe, "funders": cmd_funders, "orgs": cmd_orgs,
            "companies": cmd_companies}
