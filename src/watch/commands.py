"""`scout watch ...` commands."""

from __future__ import annotations

import argparse
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional, Tuple

from src.watch import fetch, note, notify, ready, resolve, store
from src.watch.models import OPENALEX, PAGE, SourceSpec
from src.watch.topics import seed_sources

INBOX_HEADER = """\
# Scout inbox. Paste one link per line; `scout watch inbox` (or the daily run) reads it.
#
#   https://example.org/some-post
#   https://example.org/some-post | why it caught me
#   https://lnkd.in/abc123 | why | the post I found it in
#   author: Jane Doe | why
#
# A blog post adds the blog to the watch and saves the post for the next note.
# A paper (arXiv, Hugging Face papers) is saved for the next note.
# Lines that work are moved to inbox-done.txt; lines that fail stay here with the reason.
"""


def inbox_path() -> Path:
    return store.data_dir() / "inbox.txt"


def _split(line: str) -> Tuple[str, Optional[str], Optional[str]]:
    parts = [p.strip() for p in line.split("|")]
    head = parts[0]
    why = parts[1] if len(parts) > 1 and parts[1] else None
    via = parts[2] if len(parts) > 2 and parts[2] else None
    return head, why, via


def add_url(url: str, why: Optional[str] = None, via: Optional[str] = None) -> str:
    result = resolve.resolve(url, why=why, via=via)
    said = []
    if result.source:
        is_new = store.upsert_source(result.source, origin="user")
        said.append(("now following" if is_new else "already following") + f" {result.source.name}")
    if result.item:
        saved = store.save_pasted_item(result.item, why, via)
        said.append(("saved" if saved else "already saved") + f" “{result.item.title[:70]}”")
    if not said:
        raise ValueError(result.message)
    return "; ".join(said) + (f" ({result.message})" if result.message else "")


def add_author(name: str, pick: Optional[int], why: Optional[str], via: Optional[str]) -> str:
    found = resolve.search_authors(name)
    if not found:
        raise ValueError(f"OpenAlex has no author matching {name!r}")
    if pick is None:
        lines = [f"Authors matching {name!r} (add one with --pick N):"]
        for i, a in enumerate(found, 1):
            topics = ", ".join(a["topics"][:2])
            lines.append(f"  {i}. {a['name']} · {a['institution'] or 'no institution'} · {a['works']} works · {topics}")
        return "\n".join(lines)
    a = found[pick - 1]
    spec = SourceSpec(
        OPENALEX,
        a["name"],
        f"https://openalex.org/{a['id']}",
        fetch_url=a["id"],
        why=why,
        via=via,
    )
    is_new = store.upsert_source(spec, origin="user")
    where = f", {a['institution']}" if a["institution"] else ""
    return ("now following" if is_new else "already following") + f" {a['name']}{where} ({a['works']} works)"


# --- handlers -------------------------------------------------------------------


def cmd_seed(_args) -> int:
    store.ensure()
    seeds = seed_sources()
    added = sum(store.upsert_source(s, origin="seed") for s in seeds)
    print(f"seed sources: {added} added, {len(seeds) - added} already there")
    retired = store.retire_seeds(seeds)
    if retired:
        print(f"  no longer in seeds.toml, so no longer followed: {', '.join(retired)}")
    return 0


def cmd_add(args) -> int:
    store.ensure()
    try:
        print(add_url(args.url, args.why, args.via))
    except Exception as exc:
        print(f"could not add {args.url}: {exc}")
        return 1
    return 0


def cmd_add_author(args) -> int:
    store.ensure()
    try:
        print(add_author(" ".join(args.name), args.pick, args.why, args.via))
    except Exception as exc:
        print(f"could not add author: {exc}")
        return 1
    return 0


def run_inbox() -> Tuple[int, int]:
    path = inbox_path()
    if not path.exists():
        path.write_text(INBOX_HEADER, encoding="utf-8")
        return 0, 0
    kept: List[str] = []
    done: List[str] = []
    ok = failed = 0
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        head, why, via = _split(line)
        try:
            if head.lower().startswith("author:"):
                message = add_author(head.split(":", 1)[1].strip(), 1, why, via)
                message += " (first OpenAlex match; check it with `scout watch sources`)"
            else:
                message = add_url(head, why, via)
            done.append(f"{datetime.now():%Y-%m-%d %H:%M}  {line}\n    -> {message}")
            print(f"  ok   {head}\n       {message}")
            ok += 1
        except Exception as exc:
            kept.append(f"{line}\n# ^ failed {datetime.now():%Y-%m-%d}: {exc}")
            print(f"  fail {head}\n       {exc}")
            failed += 1
    path.write_text(INBOX_HEADER + ("\n" + "\n".join(kept) + "\n" if kept else ""), encoding="utf-8")
    if done:
        with open(store.data_dir() / "inbox-done.txt", "a", encoding="utf-8") as fh:
            fh.write("\n".join(done) + "\n")
    return ok, failed


def cmd_inbox(_args) -> int:
    store.ensure()
    ok, failed = run_inbox()
    print(f"inbox: {ok} added, {failed} failed ({inbox_path()})")
    return 0


def run_fetch(only: Optional[str] = None) -> Tuple[int, int, int]:
    rows = store.sources(active_only=True, fetchable_only=True)
    if only:
        rows = [r for r in rows if only.lower() in r.name.lower() or only == r.source_id]
    total_new = errors = 0
    closely: List[Tuple[str, str]] = []
    for row in rows:
        try:
            items = fetch.fetch(row.kind, row.fetch_url, row.mode, row.match_prefix, row.name)
            new_ids = store.store_items(row, items)
            if row.kind == PAGE and row.mode != "hash":
                _describe_new(new_ids)
            store.record_fetch(row.source_id, "ok", None, len(new_ids))
            total_new += len(new_ids)
            first = " (first fetch: older items kept as background)" if row.last_fetched_at is None else ""
            print(f"  {len(new_ids):>3} new  {row.name}{first}")
            if row.priority:
                closely += [
                    (row.name, store.item(iid)[2]) for iid in new_ids if not store.seen_elsewhere(iid)
                ]
        except Exception as exc:
            errors += 1
            message = f"{type(exc).__name__}: {exc}"[:300]
            store.record_fetch(row.source_id, "error", message, 0)
            print(f"  err       {row.name}: {message}")
    if closely and notify.notify(closely):
        print(f"notified: {len(closely)} new from sources you follow closely")
    return len(rows), total_new, errors


def _describe_new(item_ids: List[str]) -> None:
    """Give new items from watched pages their real title and summary."""
    for iid in item_ids:
        row = store.item(iid)
        if not row or not row[1]:
            continue
        try:
            title, summary, published = fetch.describe(row[1])
            store.update_item(iid, title, summary, published)
        except Exception:
            pass  # the link text stands in


def cmd_fetch(args) -> int:
    store.ensure()
    n, new, errors = run_fetch(args.only)
    print(f"fetched {n} sources: {new} new items, {errors} errors")
    return 0


def _parse_day(value: Optional[str]) -> date:
    return date.fromisoformat(value) if value else date.today()


def cmd_note(args) -> int:
    result = note.draft(_parse_day(args.date), force=args.force, keep=args.keep)
    if not result.created:
        print(f"a note for that day already exists: {result.path}\n(--force drafts it again)")
        return 0
    print(
        f"note drafted: {result.path}\n"
        f"  {result.considered} new items considered, {result.kept} kept, {result.set_aside} set aside"
    )
    return 0


def cmd_sources(args) -> int:
    store.ensure()
    rows = store.sources(active_only=not args.all)
    for r in rows:
        if r.kind == "pasted":
            continue
        when = f"{r.last_fetched_at:%d %b %H:%M}" if r.last_fetched_at else "never"
        status = r.last_status or "-"
        line = f"  {r.name[:38]:<38} {r.kind:<8} {r.origin:<5} {status:<5} {when:<13} last new {r.last_new if r.last_new is not None else '-'}"
        if r.priority:
            line += "  (followed closely)"
        if not r.active:
            line += "  (removed)"
        print(line)
        if args.verbose:
            print(f"      id {r.source_id}  {r.fetch_url}")
            if r.why:
                print(f"      why: {r.why}")
            if r.via:
                print(f"      via: {r.via}")
            if r.last_error:
                print(f"      error: {r.last_error}")
    c = store.counts()
    print(
        f"{len([r for r in rows if r.kind != 'pasted'])} sources · {c['items']} items stored "
        f"({c['baseline']} background, {c['waiting']} waiting for a note, {c['in_notes']} in notes)"
    )
    return 0


def cmd_remove(args) -> int:
    store.ensure()
    matches = [r for r in store.find_sources(args.source) if r.kind != "pasted"]
    if len(matches) != 1:
        names = ", ".join(f"{r.name} ({r.source_id})" for r in matches) or "nothing"
        print(f"{args.source!r} matches {names}; give a more exact name or the id")
        return 1
    store.set_active(matches[0].source_id, False)
    print(f"removed {matches[0].name}; its items stay stored")
    return 0


def _one_source(term: str):
    matches = [r for r in store.find_sources(term) if r.kind != "pasted"]
    if len(matches) != 1:
        names = ", ".join(f"{r.name} ({r.source_id})" for r in matches) or "nothing"
        print(f"{term!r} matches {names}; give a more exact name or the id")
        return None
    return matches[0]


def cmd_follow(args) -> int:
    store.ensure()
    row = _one_source(" ".join(args.source))
    if row is None:
        return 1
    store.set_priority(row.source_id, not args.off)
    if args.off:
        print(f"{row.name}: back to normal (ranked with everything else, no notification)")
    else:
        print(f"{row.name}: followed closely (every new item in the note, and a notification)")
    return 0


def cmd_check(args) -> int:
    path = Path(args.path).expanduser() if args.path else note.notes_dir() / f"{date.today().isoformat()}.md"
    items, no_depth, no_line = note.unfinished(path.read_text(encoding="utf-8"))
    print(f"{path}: {items} items, {no_depth} without a depth word, {no_line} without your line")
    return 0 if not (no_depth or no_line) else 1


def cmd_daily(args) -> int:
    if getattr(args, "when_ready", False) and ready.not_ready(args.after):
        return 0  # the schedule tries again in 15 minutes
    print(f"scout watch daily, {datetime.now():%Y-%m-%d %H:%M}")
    cmd_seed(args)
    ok, failed = run_inbox()
    print(f"inbox: {ok} added, {failed} failed")
    n, new, errors = run_fetch()
    print(f"fetched {n} sources: {new} new items, {errors} errors")
    if n and errors == n:
        print("every source failed, so no note was drafted; the next try runs again")
        return 1
    args.date, args.force, args.keep = None, False, None
    result = cmd_note(args)
    ready.mark_done()
    try:  # who funds what: read again once a week, and a few more company sites each day
        line = refresh_funding()
        if line:
            print(line)
    except Exception as exc:  # never let it cost the day's note
        print(f"funding: skipped ({type(exc).__name__}: {exc})")
    return result


def refresh_funding():
    from src.funding.commands import refresh_if_due

    return refresh_if_due()


def cmd_ui(args) -> int:
    from src.watch import ui

    return ui.serve(port=args.port, open_browser=not args.no_open)


def register(sub: argparse._SubParsersAction) -> dict:
    watch = sub.add_parser("watch", help="follow what researchers and labs publish")
    wsub = watch.add_subparsers(dest="watch_command", required=True)

    wsub.add_parser("seed", help="add the default sources from seeds.toml")

    p = wsub.add_parser("add", help="follow a blog, author, repo or page; save a paper or post")
    p.add_argument("url")
    p.add_argument("--why", help="why it caught you (kept locally)")
    p.add_argument("--via", help="the post or page you found it in (kept locally)")

    p = wsub.add_parser("add-author", help="follow an author's papers through OpenAlex")
    p.add_argument("name", nargs="+")
    p.add_argument("--pick", type=int, help="which of the listed matches to follow")
    p.add_argument("--why")
    p.add_argument("--via")

    wsub.add_parser("inbox", help="add everything pasted into ~/.scout/inbox.txt")

    p = wsub.add_parser("fetch", help="fetch every source")
    p.add_argument("--only", help="fetch only sources whose name contains this")

    p = wsub.add_parser("note", help="draft the day's note from new items")
    p.add_argument("--date", help="YYYY-MM-DD (default today)")
    p.add_argument("--force", action="store_true", help="draft that day's note again")
    p.add_argument("--keep", type=int, help="items to keep (default from seeds.toml)")

    p = wsub.add_parser("sources", help="list sources and their last fetch")
    p.add_argument("--all", action="store_true", help="include removed sources")
    p.add_argument("-v", "--verbose", action="store_true", help="show ids, why, via and errors")

    p = wsub.add_parser("remove", help="stop following a source")
    p.add_argument("source", help="its name or id")

    p = wsub.add_parser("follow", help="follow a source closely: every new item, and a notification")
    p.add_argument("source", nargs="+", help="its name or id")
    p.add_argument("--off", action="store_true", help="stop following it closely")

    p = wsub.add_parser("check", help="count items in a note still missing your depth word or line")
    p.add_argument("path", nargs="?")

    p = wsub.add_parser("ui", help="browse everything collected and pick items to write up (this machine only)")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-open", action="store_true", help="do not open the browser")

    p = wsub.add_parser("daily", help="seed, inbox, fetch, then draft the note (what the schedule runs)")
    p.add_argument("--when-ready", action="store_true",
                   help="only once a day, after --after, logged in with the screen unlocked, and online")
    p.add_argument("--after", type=int, default=7, metavar="HOUR", help="earliest hour for --when-ready (default 7)")

    return {
        "seed": cmd_seed,
        "add": cmd_add,
        "add-author": cmd_add_author,
        "inbox": cmd_inbox,
        "fetch": cmd_fetch,
        "note": cmd_note,
        "sources": cmd_sources,
        "remove": cmd_remove,
        "follow": cmd_follow,
        "check": cmd_check,
        "daily": cmd_daily,
        "ui": cmd_ui,
    }
