"""The watch page: `scout watch ui` serves it on this machine only.

Everything the watch collected, with filters, and a list of items picked for a
writeup. The database is opened for each request and closed straight after, so
the scheduled daily run is never locked out for longer than a request takes.
Requests that use the database take turns; the page's own files never wait for them.
Write requests must carry the page's own header, which other websites cannot add.
"""

from __future__ import annotations

import json
import mimetypes
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import duckdb

from src.db import close_con, db_path, get_con
from src.watch import browse, store

# the page, built from web/ by `make web`; the public copy (src/public_page.py) uses the same one
WEB = Path(__file__).resolve().parents[2] / "web" / "dist"
HEADER = "X-Scout-Page"
# Scout has one database connection, opened and closed by each request that needs it
TURN = threading.RLock()
# built files carry a hash of their content in their name, so a kept one is never out of date
KEEP = "public, max-age=31536000, immutable"
BUSY = "The daily run has Scout's database open. Try again in a minute."


class Handler(BaseHTTPRequestHandler):
    server_version = "scout-watch-ui"

    def log_message(self, fmt, *args):  # keep the terminal quiet
        pass

    # --- plumbing -------------------------------------------------------------------

    def _local_host(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _send(self, status: int, body: bytes, kind: str, cache: str = "no-store") -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data) -> None:
        self._send(status, json.dumps(data).encode(), "application/json")

    def _web(self, name: str) -> None:
        """A file of the built page; nothing outside its folder."""
        root = WEB.resolve()
        file = (root / unquote(name)).resolve()
        if not file.is_relative_to(root) or not file.is_file():
            return self._send(404, b"not found", "text/plain")
        kind = {".js": "text/javascript", ".woff2": "font/woff2"}.get(file.suffix) or mimetypes.guess_type(file.name)[0]
        cache = KEEP if name.startswith("assets/") else "no-store"
        return self._send(200, file.read_bytes(), kind or "application/octet-stream", cache)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def _run(self, fn) -> None:
        with TURN:
            try:
                status, data = 200, fn()
            except duckdb.IOException:
                status, data = 503, {"error": BUSY}
            except KeyError:
                status, data = 404, {"error": "no such item or pick"}
            except (ValueError, FileExistsError) as exc:
                status, data = 400, {"error": str(exc)}
            finally:
                close_con()
        self._json(status, data)

    # --- routes ---------------------------------------------------------------------

    def do_GET(self):
        if not self._local_host():
            return self._send(403, b"forbidden", "text/plain")
        url = urlparse(self.path)
        q = {k: v[-1] for k, v in parse_qs(url.query).items()}
        if url.path == "/":
            if not (WEB / "index.html").is_file():
                return self._send(503, b"Scout's page is not built yet. Run: make web", "text/plain")
            return self._web("index.html")
        if url.path.startswith("/assets/"):
            return self._web(url.path[1:])
        if url.path in ("/next", "/next/"):  # where the Hiring tab was first rebuilt
            self.send_response(302)
            self.send_header("Location", "/?tab=hiring" + (f"&{url.query}" if url.query else ""))
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if url.path == "/api/everything":
            return self._run(browse.everything)
        if url.path == "/api/meta":
            return self._run(browse.meta)
        if url.path == "/api/items":
            return self._run(lambda: browse.items(
                tab=q.get("tab", "new"), field=q.get("field", ""), source=q.get("source", ""),
                status=q.get("status", ""), closely=q.get("closely") == "1", q=q.get("q", ""),
                limit=min(int(q.get("limit", 60)), 200), offset=int(q.get("offset", 0)),
            ))
        if url.path == "/api/hiring":
            from src.public_page import hiring

            return self._run(lambda: hiring(get_con()))
        if url.path == "/api/funding":
            return self._run(_funding)
        if url.path == "/api/backers":
            from src.funding.view import backers
            from src.public_page import hiring

            return self._run(lambda: backers(_funding(), hiring(get_con())["companies"]))
        if url.path == "/api/suggest-folder":
            return self._json(200, {"folder": browse.suggest_folder(q.get("title", ""))})
        return self._send(404, b"not found", "text/plain")

    def do_POST(self):
        if not self._local_host() or self.headers.get(HEADER) != "1":
            return self._send(403, b"forbidden", "text/plain")
        body = self._body()
        with TURN:
            fresh = _funding_kept.get("stamp") == _stamp()
            self._write(body)
            if fresh:  # a pick changes the database, but nothing about funding
                _funding_kept["stamp"] = _stamp()

    def _write(self, body: dict):
        path = urlparse(self.path).path
        item_id = body.get("item_id", "")
        if path == "/api/pick":
            return self._run(lambda: browse.pick(item_id, body.get("why", "")) or {"ok": True})
        if path == "/api/unpick":
            return self._run(lambda: browse.unpick(item_id) or {"ok": True})
        if path == "/api/status":
            return self._run(lambda: browse.set_status(item_id, body.get("status", "")) or {"ok": True})
        if path == "/api/start":
            return self._run(lambda: {"folder": str(browse.start(item_id, body.get("folder", "")))})
        if path == "/api/open-folder":
            return self._run(lambda: _open_folder(item_id))
        return self._send(404, b"not found", "text/plain")


_funding_kept: dict = {}


def _stamp() -> tuple:
    path = db_path()
    return str(path), path.stat().st_mtime_ns if path.exists() else 0


def _funding() -> dict:
    """Who funds what takes seconds to work out, so it is kept until the database changes."""
    from src.funding.view import funding

    con = get_con()
    stamp = _stamp()
    if _funding_kept.get("stamp") != stamp:
        _funding_kept.update(data=funding(con), stamp=stamp)
    return _funding_kept["data"]


def _open_folder(item_id: str) -> dict:
    """Show a started writeup's folder in Finder; only folders Scout made can be opened."""
    item = next((i for i in browse.all_items() if i.item_id == item_id), None)
    folder = item.pick.get("folder") if item and item.pick else None
    if not folder or not Path(folder).is_dir():
        raise KeyError(item_id)
    if sys.platform == "darwin":
        subprocess.run(["open", folder], check=False)
    return {"folder": folder}


def serve(port: int = 8765, open_browser: bool = True) -> int:
    store.ensure()  # apply migrations once, then let go of the database
    close_con()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"the watch page is at {url} (Control-C to stop)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
