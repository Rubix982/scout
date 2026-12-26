"""HTTP for the watch.

One generic User-Agent (no name or address), a timeout, and a pause between calls
to the same host. arXiv asks API clients to leave three seconds between requests.
"""

from __future__ import annotations

import time
from typing import Dict, Optional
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


def get(url: str, params: Optional[dict] = None, timeout: float = TIMEOUT_SECONDS) -> requests.Response:
    """GET with the pause, the timeout and raise_for_status."""
    host = urlparse(url).netloc
    gap = _MIN_GAP_SECONDS.get(host, _DEFAULT_GAP_SECONDS)
    wait = _last_call.get(host, 0.0) + gap - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    try:
        response = _get_session().get(url, params=params, timeout=timeout)
    finally:
        _last_call[host] = time.monotonic()
    response.raise_for_status()
    return response
