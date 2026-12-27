"""HTTP for the watch.

One generic User-Agent (no name or address), a timeout, and a pause between calls
to the same host. arXiv asks API clients to leave three seconds between requests.
A rate limit, a busy server or a timeout is tried twice more after a wait; the
server's Retry-After is honoured when it gives one.
"""

from __future__ import annotations

import time
from typing import Dict, Optional, Sequence
from urllib.parse import urlparse

import requests

USER_AGENT = "scout-watch/0.1"
TIMEOUT_SECONDS = 30

_MIN_GAP_SECONDS = {"export.arxiv.org": 3.0}
_DEFAULT_GAP_SECONDS = 1.0

_last_call: Dict[str, float] = {}
_session: Optional[requests.Session] = None


def _get_session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers["User-Agent"] = USER_AGENT
    return _session


# Answers worth waiting out: a rate limit, or a server that is busy or restarting.
RETRY_STATUSES = frozenset({429, 502, 503, 504})
RETRY_WAITS = (15.0, 45.0)  # seconds before the second and the third try
MAX_RETRY_AFTER = 300.0


def _retry_after(response: requests.Response) -> Optional[float]:
    value = (response.headers.get("Retry-After") or "").strip()
    return min(float(value), MAX_RETRY_AFTER) if value.isdigit() else None


def get(url: str, params: Optional[dict] = None, timeout: float = TIMEOUT_SECONDS,
        waits: Sequence[float] = RETRY_WAITS, allow_redirects: bool = True) -> requests.Response:
    """GET with the pause, the timeout, retries for rate limits and busy servers, and raise_for_status.
    allow_redirects=False returns a redirect itself, for a caller that checks where it leads."""
    if not allow_redirects:
        return _request("GET", url, timeout, waits, params=params, allow_redirects=False)
    return _request("GET", url, timeout, waits, params=params)


def post_json(url: str, payload: dict, timeout: float = TIMEOUT_SECONDS,
              waits: Sequence[float] = RETRY_WAITS) -> requests.Response:
    """POST a JSON body (a search API that takes its query that way), with the same care as `get`."""
    return _request("POST", url, timeout, waits, json=payload)


def _request(method: str, url: str, timeout: float, waits: Sequence[float], **kwargs) -> requests.Response:
    host = urlparse(url).netloc
    gap = _MIN_GAP_SECONDS.get(host, _DEFAULT_GAP_SECONDS)
    for attempt in range(len(waits) + 1):
        last_try = attempt == len(waits)
        pause = _last_call.get(host, 0.0) + gap - time.monotonic()
        if pause > 0:
            time.sleep(pause)
        try:
            session = _get_session()
            send = session.get if method == "GET" else session.post
            response = send(url, timeout=timeout, **kwargs)
        except requests.Timeout:
            _last_call[host] = time.monotonic()
            if last_try:
                raise
            time.sleep(waits[attempt])
            continue
        _last_call[host] = time.monotonic()
        if response.status_code in RETRY_STATUSES and not last_try:
            time.sleep(_retry_after(response) or waits[attempt])
            continue
        response.raise_for_status()
        _fix_encoding(response)
        return response
    raise AssertionError("unreachable")


def _fix_encoding(response: requests.Response) -> None:
    """A text page that names no charset is read by requests as Latin-1, which turns
    UTF-8 punctuation into "â€"-style debris; read it as what its bytes look like."""
    kind = (response.headers.get("Content-Type") or "").lower()
    if kind.startswith("text/") and "charset" not in kind:
        response.encoding = response.apparent_encoding or "utf-8"
