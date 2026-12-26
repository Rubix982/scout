"""The public Scout page: the watch page, read-only, built from data/snapshot/.

`make page` restores the snapshot into a temporary database, writes what the watch
page shows (items, sources, counts) and the hiring view as JSON, and copies the page
beside it, for GitHub Pages. Nothing private is in it: the snapshot already leaves
out the reasons given for saving or picking an item, and the page drops what is left
of a pick (its folder) and the local paths the watch page uses.

`hiring()` is also what the local watch page's Hiring tab reads.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Dict, List, Optional

import duckdb

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "src" / "watch" / "static" / "index.html"
SNAPSHOT_DIR = ROOT / "data" / "snapshot"
FEED_PLATFORM = "80000hours"
REPO = "https://github.com/Rubix982/scout"


# --- the hiring view -------------------------------------------------------------------


# The boards Scout follows now. Roles on a board that was unfollowed are never closed
# (no fetch, so nothing to close), so they are left out by checking against this.
FOLLOWED_BOARDS = "(SELECT platform, token FROM company_ats WHERE status = 'resolved' AND token IS NOT NULL)"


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
    for company, platform, title, location, department, url, first_seen, tags in con.execute(
        f"""SELECT r.company_name, r.platform, r.title, r.location, r.department, r.url, r.first_seen, r.tags
            FROM roles r
            WHERE r.closed_at IS NULL AND NOT COALESCE(r.is_evergreen, FALSE) AND {live}
            ORDER BY r.first_seen DESC, r.title"""
    ).fetchall():
        roles.setdefault(company, []).append({
            "title": title, "location": location or "", "department": department or "",
            "url": url, "first_seen": first_seen.date().isoformat() if first_seen else None,
            "tags": _tags(tags), "feed": platform == FEED_PLATFORM,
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


def build(out: Path, snapshot: Path = SNAPSHOT_DIR) -> dict:
    """Write the public page and its data into `out`. Returns a short summary."""
    from src import config
    from src.db import backup
    from src.db.init import close_con, get_con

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

    if out.exists():
        shutil.rmtree(out)
    (out / "data").mkdir(parents=True)
    meta["repo"] = REPO
    for name, data in (("meta", meta), ("items", items), ("hiring", jobs)):
        (out / "data" / f"{name}.json").write_text(json.dumps(data, separators=(",", ":"), default=str), encoding="utf-8")
    page = PAGE.read_text(encoding="utf-8").replace(
        "<script>\nconst $ =", '<script>window.SCOUT_STATIC = "data/";</script>\n<script>\nconst $ =', 1)
    if "window.SCOUT_STATIC" not in page:
        raise RuntimeError("could not mark the page as static; has index.html's script changed?")
    (out / "index.html").write_text(page, encoding="utf-8")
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
