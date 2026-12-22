"""The spend fences of the baseline runner, as small pure functions so each is a tested behaviour.

Fence 2 of docs/attribution/baseline-protocol.md (fence 1 is the provider-side spend limit on a dedicated key, set by
the owner; fence 3 is the default dry run). Every function here decides BEFORE a socket exists:
  * an upstream host that is not literally 127.0.0.1, localhost or ::1 is REFUSED unless `--confirm-spend` and
    `--cap-usd` are both present AND `--upstream` was given explicitly; no DNS lookup is ever made to decide;
  * a non-dry run needs `--confirm-spend --cap-usd N` whatever the upstream is;
  * the plan aborts at 80% of N, from provider-reported usage priced through `pricing.cost_of_model`.
`connection_for` is the only place a socket is opened, and it checks again (defence in depth).
"""
from __future__ import annotations

import http.client
from urllib.parse import urlsplit

LOOPBACK = ("127.0.0.1", "localhost", "::1")
ABORT_FRACTION = 0.8
EXIT_USAGE, EXIT_CAP, EXIT_CEILING = 2, 3, 4


class Refused(Exception):
    """A fence said no. The runner exits 2 and writes nothing."""


def host_of(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def is_loopback(url: str) -> bool:
    return host_of(url) in LOOPBACK


def check_exec_flags(confirm_spend: bool, cap_usd) -> None:
    if not confirm_spend:
        raise Refused("a non-dry run needs --confirm-spend (and --cap-usd N); nothing was written")
    if cap_usd is None or not isinstance(cap_usd, (int, float)) or isinstance(cap_usd, bool) or not cap_usd > 0:
        raise Refused("a non-dry run needs --cap-usd N with N greater than 0; nothing was written")


def check_upstream(url: str, *, confirm_spend: bool, cap_usd, explicit: bool) -> bool:
    """True when the upstream is a REAL (non-loopback) host the operator authorised; False for loopback."""
    if not url or urlsplit(url).scheme not in ("http", "https") or not host_of(url):
        raise Refused("the upstream is not a usable http(s) URL")
    if is_loopback(url):
        return False
    if not explicit:
        raise Refused("a non-loopback upstream is refused unless --upstream is given explicitly")
    check_exec_flags(confirm_spend, cap_usd)
    return True


def connection_for(url: str, allow_remote: bool, timeout: float = 120.0):
    """The one place a socket is created. Refuses a non-loopback host unless `allow_remote` was proven."""
    sp = urlsplit(url)
    host = host_of(url)
    if host not in LOOPBACK and not allow_remote:
        raise Refused("refused to open a connection to a non-loopback host")
    if sp.scheme == "https":
        if not allow_remote:
            raise Refused("https is only for an authorised real upstream")
        return http.client.HTTPSConnection(host, sp.port or 443, timeout=timeout)
    return http.client.HTTPConnection(host, sp.port or 80, timeout=timeout)


class CapGuard:
    """Accumulates provider-reported spend; `tripped` once it reaches 80% of the cap."""

    def __init__(self, cap_usd: float):
        self.cap, self.spent = float(cap_usd), 0.0

    def add(self, usd) -> None:
        self.spent += float(usd or 0.0)

    @property
    def tripped(self) -> bool:
        return self.spent >= ABORT_FRACTION * self.cap
