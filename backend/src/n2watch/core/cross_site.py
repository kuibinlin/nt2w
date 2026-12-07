"""Refuse state-changing requests that a browser makes on another site's behalf (CSRF).

Every current browser labels each request with `Sec-Fetch-Site`; a form or
script on another site cannot hide that. Requests without the header and
without `Origin` do not come from a browser (curl, tests) and cannot carry a
victim's cookie by accident. A browser request with `Origin` but no
`Sec-Fetch-Site` is too old to judge, and is refused. This is the approach of
Go's net/http CrossOriginProtection; the session cookie's SameSite=Lax is a
second line.
"""

from http import HTTPStatus

from fastapi import Request

from n2watch.core.problems import ProblemCode, ProblemError

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# "none" is a request the user made directly: typed, bookmarked, or reloaded.
TRUSTED_FETCH_SITES = frozenset({"same-origin", "none"})


def refuse_cross_site_requests(request: Request) -> None:
    if request.method in SAFE_METHODS:
        return
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site is None:
        # Unlabelled: refused only when a browser sent it, which Origin shows.
        is_untrusted = "origin" in request.headers
    else:
        is_untrusted = fetch_site not in TRUSTED_FETCH_SITES
    if is_untrusted:
        raise ProblemError(
            HTTPStatus.FORBIDDEN,
            ProblemCode.CROSS_SITE_REQUEST,
            "Requests from other sites are not accepted.",
        )
