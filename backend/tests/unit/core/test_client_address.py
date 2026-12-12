"""WI-029 C9: the client a request is counted against, trusting `X-Forwarded-For` only as far as the operator says."""

import pytest

from nt2w.core.client_address import client_address

FRONTEND = "172.18.0.5"  # the direct peer: the Next.js frontend on the stack's network


def test_c9_with_no_trusted_proxy_the_header_is_ignored_and_the_peer_counts() -> None:
    assert client_address(FRONTEND, ["198.51.100.7"], trusted_proxy_hops=0) == FRONTEND


def test_c9_behind_one_proxy_the_address_it_appended_counts() -> None:
    assert client_address(FRONTEND, ["198.51.100.7"], trusted_proxy_hops=1) == "198.51.100.7"


def test_c9_entries_a_client_wrote_before_the_proxys_are_ignored() -> None:
    forged = ["203.0.113.1, 203.0.113.2, 198.51.100.7"]

    assert client_address(FRONTEND, forged, trusted_proxy_hops=1) == "198.51.100.7"


def test_c9_behind_two_proxies_the_address_the_outer_one_saw_counts() -> None:
    # The outer proxy appended the client; the inner one appended the outer one.
    header = ["203.0.113.1, 198.51.100.7, 10.0.0.2"]

    assert client_address(FRONTEND, header, trusted_proxy_hops=2) == "198.51.100.7"


def test_c9_several_headers_are_read_as_one_list() -> None:
    headers = ["203.0.113.1", "198.51.100.7"]

    assert client_address(FRONTEND, headers, trusted_proxy_hops=1) == "198.51.100.7"


@pytest.mark.parametrize(
    "headers",
    [[], [""], ["not an address"], ["198.51.100.7:1234"], ["198.51.100.7,"]],
    ids=["missing", "empty", "not an address", "with a port", "empty entry"],
)
def test_c9_a_header_too_short_or_not_an_address_counts_the_peer(headers: list[str]) -> None:
    assert client_address(FRONTEND, headers, trusted_proxy_hops=1) == FRONTEND


def test_c9_ipv6_addresses_count_by_their_64_bit_network() -> None:
    one = client_address(FRONTEND, ["2001:db8:1:2::1"], trusted_proxy_hops=1)
    same_network = client_address(FRONTEND, ["2001:db8:1:2:ffff::9"], trusted_proxy_hops=1)
    other_network = client_address(FRONTEND, ["2001:db8:1:3::1"], trusted_proxy_hops=1)

    assert one == same_network == "2001:db8:1:2::/64"
    assert other_network != one


def test_c9_an_ipv4_address_written_as_ipv6_counts_as_ipv4() -> None:
    assert client_address(FRONTEND, ["::ffff:198.51.100.7"], trusted_proxy_hops=1) == (
        "198.51.100.7"
    )


def test_c9_no_peer_at_all_counts_as_one_unknown_client() -> None:
    assert client_address(None, [], trusted_proxy_hops=0) == "unknown"
