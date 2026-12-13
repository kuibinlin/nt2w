# ADR-0029: A new install is reachable on the local network, over plain HTTP, until a reverse proxy is put in front

- **Status:** Accepted, 2026-12-13
- **Date:** 2026-12-13
- **Decided by:** owner
- **Closes:** none
- **Spec sections affected:** §12 (security)

## Context

`compose.yaml` published the frontend on 127.0.0.1 only, so a new install could be opened only on its own machine. Reaching it from a phone or a laptop meant setting up a reverse proxy with HTTPS (setup guide, section 6), or editing `compose.yaml`. Setting NT2W up on a second machine, a server with a GPU on the owner's home network, showed that this is the first thing a person wants to try, and that editing `compose.yaml` leaves a change that blocks the next `git pull`. Spec §12 says that network access beyond localhost needs TLS and access controls.

## Options considered

| Option | For | Against |
|---|---|---|
| **A switch in `.env`, `NT2W_LAN_ACCESS`, that `make install` sets to true; `compose.yaml` keeps 127.0.0.1 when nothing says otherwise (chosen)** | A new install is reachable from the local network at once; `.env` says yes or no, never an address to get right; a stack started any other way (by hand, by the tests) stays on this machine; it follows how `make install` already writes `NT2W_SESSION_COOKIE_SECURE=false` for plain HTTP | Passwords and session cookies cross the local network unencrypted until a proxy is set up; behind a proxy the operator must turn it off; `make up`, not Compose, reads the switch |
| A setting holding the address, `0.0.0.0` or `127.0.0.1`, read by Compose directly | No translation step | An address in `.env` is easy to get wrong, and says less than yes or no |
| The address setting, with 0.0.0.0 as the default in `compose.yaml` | Reachable whatever wrote `.env` | Every stack is open unless `.env` says otherwise; an HTTPS install that forgets the line keeps a plain-HTTP door beside its proxy |
| Publish on every interface, with no setting | Simplest | An install behind a proxy cannot close the plain-HTTP port without editing `compose.yaml` |
| Keep 127.0.0.1 only | Meets §12 as written | Every first try from another device needs a proxy or an edit |

## Decision

`NT2W_LAN_ACCESS` (true or false, false when unset) says whether other devices on the network can open NT2W. `make up` turns it into the host address of the frontend's port (`scripts/listen-address.sh`): 0.0.0.0 when true, 127.0.0.1 otherwise; any other value stops `make up`, and so does true while `NT2W_TRUSTED_PROXY_HOPS` is above 0. `compose.yaml` reads that address as `NT2W_LISTEN_ADDRESS` and keeps 127.0.0.1 when nothing sets it. `make install` writes `NT2W_LAN_ACCESS=true` into a new `.env`, so a new install answers on every interface of its host, over plain HTTP. Behind a reverse proxy with HTTPS, the operator sets it to false, together with `NT2W_SESSION_COOKIE_SECURE=true` and `NT2W_TRUSTED_PROXY_HOPS=1`. Nothing else is published: PostgreSQL, Redis, the API and Ollama stay on Docker's private network.

## Consequences

- A person can try NT2W from a phone on the same network straight after `make up`, at `http://<host address>:3000`.
- Until a proxy is set up, anyone who can capture the local network's traffic can read passwords and take over sessions. This is accepted for a trusted home network, and only there; §12's TLS still applies to anything wider, and the setup guide says so.
- An existing `.env` is not changed: an install made before this decision stays on 127.0.0.1 until its operator adds `NT2W_LAN_ACCESS=true`.
- The stack must be started with `make up` for the switch to count; `docker compose up` by hand publishes on 127.0.0.1, which fails closed. The stack test turns it off, so its throwaway stack stays on the machine.
- Sign-in and registration are still not counted per client without a proxy (ADR-0024): the per-username and overall limits hold.
- Behind a proxy, a port left open would let a client on the network bypass HTTPS and send its own `X-Forwarded-For`, escaping the sign-in limits; the setup guide's proxy steps turn the switch off, and `make up` refuses the switch on while `NT2W_TRUSTED_PROXY_HOPS` is above 0.
- The switch belongs to the host, not to the network it is on: a server with a public address, or a laptop that joins another network, is open wherever it is. The setup guide says to turn it off before the first `make up` there, and `make up` says so each time it opens the port.
- Docker publishes the port through its own firewall rules, so a host firewall such as ufw does not close it; the switch is the control.

## How we will know it was wrong

An install is reached by people it was not meant for, or a person keeps the plain-HTTP setup on a network they do not trust: then `make install` stops turning the switch on and asks instead.
