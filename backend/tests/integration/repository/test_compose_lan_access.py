"""ADR-0029: the frontend's port is on this machine unless `make up` says otherwise.

`compose.yaml` publishes it on `NT2W_LISTEN_ADDRESS`, which `make up` sets from
the switch `NT2W_LAN_ACCESS` (`scripts/listen-address.sh`). A stack started
any other way, by hand or by the tests, stays on 127.0.0.1. Docker Compose
resolves the file as it would when the stack starts.
"""

from tests.integration.compose_support import EVERY_PROFILE, resolved_services


def published(environment: dict[str, str] | None = None) -> dict[str, list[tuple[str, str]]]:
    services = resolved_services(profiles=EVERY_PROFILE, environment=environment)
    return {
        name: [(port["host_ip"], port["published"]) for port in service["ports"]]
        for name, service in services.items()
        if service.get("ports")
    }


def test_unless_make_up_says_otherwise_the_frontend_is_on_this_machine_only() -> None:
    assert published() == {"frontend": [("127.0.0.1", "3000")]}


def test_the_address_make_up_gives_opens_the_frontend_and_nothing_else() -> None:
    every_interface = "0.0.0.0"

    ports = published({"NT2W_LISTEN_ADDRESS": every_interface, "NT2W_PORT": "3080"})

    assert ports == {"frontend": [(every_interface, "3080")]}
