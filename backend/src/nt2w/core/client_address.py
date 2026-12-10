"""Which client a request came from, for per-client limits (ADR-0020).

Every request reaches the API through the Next.js frontend: the API publishes
no port (compose.yaml). The frontend forwards `/api` requests with the headers
the browser sent and adds no `X-Forwarded-For` of its own, so whatever that
header holds was written by the browser or by a reverse proxy in front of
NT2W. Only the proxies are trusted, and only as many as the operator declares
(`NT2W_TRUSTED_PROXY_HOPS`): each appends the address it saw, so the client is
the entry that many places from the right. Entries further left are the
client's own and may be anything.

With no proxy declared, or a header too short to hold what the proxies
appended, the client is the direct peer: the frontend, the same for everyone.
"""

import ipaddress

# One home or host is given a whole IPv6 /64 network; counting each of its
# addresses apart would let one client count as many.
IPV6_CLIENT_PREFIX = 64


def client_address(peer: str | None, forwarded_for: list[str], trusted_proxy_hops: int) -> str:
    """The address the outermost trusted proxy saw, or else the direct peer.

    An IPv6 address is given as its /64 network, and an IPv4-mapped one as IPv4.

    Args:
        peer: the address of the connection's other end, if known.
        forwarded_for: every `X-Forwarded-For` header of the request, in order.
        trusted_proxy_hops: how many proxies in front of NT2W append to the header.
    """
    fallback = peer or "unknown"
    if trusted_proxy_hops == 0:
        return fallback
    entries = [entry.strip() for header in forwarded_for for entry in header.split(",")]
    if len(entries) < trusted_proxy_hops:
        return fallback
    try:
        address = ipaddress.ip_address(entries[-trusted_proxy_hops])
    except ValueError:
        return fallback
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network(f"{address}/{IPV6_CLIENT_PREFIX}", strict=False))
    return str(address)
