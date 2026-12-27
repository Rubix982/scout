"""The watch page: `scout watch ui` serves it on this machine only.

Everything the watch collected, with filters, and a list of items picked for a
writeup. The database is opened for each request and closed straight after, so
the scheduled daily run is never locked out for longer than a request takes.
Write requests must carry the page's own header, which other websites cannot add.
"""

from __future__ import annotations

import json
import subprocess
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import duckdb

from src.db import close_con, get_con
from src.watch import browse, store

PAGE = Path(__file__).parent / "static" / "index.html"
HEADER = "X-Scout-Page"
BUSY = "The daily run has Scout's database open. Try again in a minute."


class Handler(BaseHTTPRequestHandler):
    server_version = "scout-watch-ui"

    def log_message(self, fmt, *args):  # keep the terminal quiet
        pass

    # --- plumbing -------------------------------------------------------------------

    def _local_host(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data) -> None:
        self._send(status, json.dumps(data).encode(), "application/json")

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def _run(self, fn) -> None:
        try:
            self._json(200, fn())
        except duckdb.IOException:
            self._json(503, {"error": BUSY})
        except KeyError:
            self._json(404, {"error": "no such item or pick"})
        except (ValueError, FileExistsError) as exc:
            self._json(400, {"error": str(exc)})
        finally:
            close_con()

    # --- routes ---------------------------------------------------------------------

    def do_GET(self):
        if not self._local_host():
            return self._send(403, b"forbidden", "text/plain")
        url = urlparse(self.path)
        q = {k: v[-1] for k, v in parse_qs(url.query).items()}
        if url.path == "/":
            return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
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
            from src.funding.view import funding

            return self._run(lambda: funding(get_con()))
        if url.path == "/api/suggest-folder":
            return self._json(200, {"folder": browse.suggest_folder(q.get("title", ""))})
        return self._send(404, b"not found", "text/plain")

    def do_POST(self):
        if not self._local_host() or self.headers.get(HEADER) != "1":
            return self._send(403, b"forbidden", "text/plain")
        path = urlparse(self.path).path
        body = self._body()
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
    server = HTTPServer(("127.0.0.1", port), Handler)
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
