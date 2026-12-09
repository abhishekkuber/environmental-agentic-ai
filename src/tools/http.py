"""One careful way for tools to call other services over HTTP (design standard T12).

WHAT: `call_json()` sends a request with a timeout, retries a little when a service is busy, and turns
      every kind of failure into a typed ToolFailure the agent can act on.
WHY:  a tool must never hang or crash with a stack trace (A8: "no partial decision"). Busy services
      (429 "slow down", 503 "unavailable") are normal on free tiers, so a short, bounded retry hides
      small hiccups; anything longer is reported so the supervisor can retry later or hand the case
      to a person.
TESTS (tests/tools/test_contracts.py, with a fake session):
  - busy (429/503) → waits and retries, then succeeds;
  - gives up after three tries with a retryable error;
  - "not allowed" (403) is not retried.
Exercise content: fictional data.
"""
from __future__ import annotations

import time
from typing import Callable

import requests

from src.tools.contracts import ToolFailure

TRIES = 3            # 1 call + at most 2 retries
TIMEOUT_S = 10       # per attempt; the whole call stays well under the 90 s completeness budget (§3.11)
MAX_WAIT_S = 8       # never wait longer than this between attempts, whatever Retry-After says


def call_json(method: str, url: str, *, headers: dict | None = None, json: dict | None = None,
              params: dict | None = None, tries: int = TRIES, timeout_s: float = TIMEOUT_S,
              sleep: Callable[[float], None] = time.sleep, session: requests.Session | None = None) -> dict:
    """Send one request and return the JSON body.
    `sleep` and `session` can be replaced in tests, so retries are tested without waiting or network."""
    http = session or requests
    for attempt in range(1, tries + 1):
        try:
            r = http.request(method, url, headers=headers, json=json, params=params, timeout=timeout_s)
        except (requests.Timeout, requests.ConnectionError):
            if attempt == tries:
                raise ToolFailure.unavailable("A service didn't answer in time; try again shortly.") from None
            sleep(_backoff(attempt))
            continue
        if r.status_code in (429, 503):   # busy: wait (as told, within limits) and try again
            if attempt == tries:
                code = "rate_limited" if r.status_code == 429 else "upstream_unavailable"
                raise ToolFailure(code, "A service is busy; try again shortly.")
            sleep(min(_retry_after(r) or _backoff(attempt), MAX_WAIT_S))
            continue
        if r.status_code in (401, 403):   # our identity lacks a role: a setup problem, retrying won't help
            raise ToolFailure("forbidden", "The tool's identity isn't allowed to use a service it needs.")
        if r.status_code == 404:
            raise ToolFailure.not_found("A resource the tool needs was not found.")
        if r.status_code >= 400:          # anything else: report without echoing the service's message
            raise ToolFailure.unavailable(f"A service returned an error ({r.status_code}).")
        return r.json() if r.content else {}
    raise AssertionError("unreachable")


def _backoff(attempt: int) -> float:
    """1 s, then 2 s, then 4 s ... (exponential backoff)."""
    return float(2 ** (attempt - 1))


def _retry_after(r: requests.Response) -> float | None:
    """Seconds the service asked us to wait, if it said so in a number we can read."""
    try:
        return float(r.headers.get("Retry-After", ""))
    except ValueError:
        return None
