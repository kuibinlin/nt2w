"""Refuse state-changing requests that a browser makes on another site's behalf (CSRF).

Browsers label each request to a secure origin (HTTPS, or localhost) with
`Sec-Fetch-Site`, which a form or script on another site cannot hide. Over
plain HTTP elsewhere they send no label, so the request's `Origin` is compared
with the address the browser used instead: the frontend's proxy passes that on
as `X-Forwarded-Host`, replacing any value a client sent. A request with
neither header does not come from a browser (curl, tests) and cannot carry a
victim's cookie by accident. This is the approach of Go's net/http
CrossOriginProtection; the session cookie's SameSite=Lax is a second line.
"""

from http import HTTPStatus
from urllib.parse import urlsplit

from fastapi import Request

from n2watch.core.problems import ProblemCode, ProblemError

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# "none" is a request the user made directly: typed, bookmarked, or reloaded.
TRUSTED_FETCH_SITES = frozenset({"same-origin", "none"})


def refuse_cross_site_requests(request: Request) -> None:
    if request.method in SAFE_METHODS:
        return
    fetch_site = request.headers.get("sec-fetch-site")
    origin = request.headers.get("origin")
    if fetch_site is not None:
        is_untrusted = fetch_site not in TRUSTED_FETCH_SITES
    elif origin is not None:
        address_used = request.headers.get("x-forwarded-host") or request.headers.get("host")
        is_untrusted = urlsplit(origin).netloc != address_used
    else:
        is_untrusted = False
    if is_untrusted:
        raise ProblemError(
            HTTPStatus.FORBIDDEN,
            ProblemCode.CROSS_SITE_REQUEST,
            "Requests from other sites are not accepted.",
        )
