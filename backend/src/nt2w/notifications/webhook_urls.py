"""Checking a webhook URL a user pasted against one platform's host (spec §17.7, against SSRF).

The URL is parsed strictly and only its parts are kept; the platform's adapter
rebuilds the URL from those parts with its own host, so the text the user
typed is never what is requested.
"""

import re
from urllib.parse import SplitResult, urlsplit

from nt2w.notifications.notifier import InvalidDestination

MAX_URL_LENGTH = 500

# Printable ASCII and nothing else: no spaces, control characters or Unicode,
# so no look-alike letters, full-width stops or invisible characters.
PRINTABLE_ASCII = re.compile(r"[!-~]+")


def split_platform_url(
    text: str, host: str, platform_name: str, path_shown: str = "/"
) -> SplitResult:
    """The parts of an `https://<host>/…` URL, with no user, port or fragment.

    `path_shown` is how a refusal writes the start of the path, as the form's
    hint does ("/services/" for Slack); the adapter checks the path itself.

    Raises:
        InvalidDestination: on the `webhook_url` field, with a message that does
            not repeat the URL.
    """
    paste_exactly = f"Paste the webhook URL exactly as {platform_name} shows it."
    url = text.strip()
    if len(url) > MAX_URL_LENGTH or not PRINTABLE_ASCII.fullmatch(url):
        raise InvalidDestination({"webhook_url": paste_exactly})
    try:
        parts = urlsplit(url)
    except ValueError:
        raise InvalidDestination({"webhook_url": paste_exactly}) from None
    # The network location must be the host itself: this refuses other hosts,
    # look-alikes, IP addresses, a user or password before an "@", a port and
    # a trailing dot, all at once. Letter case does not matter in a host name.
    if parts.scheme != "https" or parts.netloc.lower() != host or parts.fragment:
        raise InvalidDestination(
            {
                "webhook_url": f"Only {platform_name} webhook URLs starting "
                f"https://{host}{path_shown} are accepted."
            }
        )
    return parts
