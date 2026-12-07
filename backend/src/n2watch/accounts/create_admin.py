"""Create the installation's first administrator (spec section 17.2).

    docker compose exec api python -m n2watch.accounts.create_admin --username NAME --email ADDRESS

There is no default account and no default password. The password is typed
twice at a prompt, or read from standard input with --password-stdin; never
taken as an argument, which other users of the machine could read.
"""

import argparse
import asyncio
import getpass
import sys
from collections.abc import Sequence
from typing import TextIO

from sqlalchemy.ext.asyncio import AsyncSession

from n2watch.accounts.passwords import PasswordHasher
from n2watch.accounts.service import (
    AccountDetailsInvalid,
    AccountTaken,
    AdministratorExists,
    create_first_administrator,
)
from n2watch.core.database import create_database_engine
from n2watch.core.settings import Settings, SettingsError, load_settings


def main(argv: Sequence[str] | None = None, stdin: TextIO = sys.stdin) -> int:
    parser = argparse.ArgumentParser(
        prog="create_admin", description="Create the first administrator."
    )
    parser.add_argument("--username", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument(
        "--password-stdin", action="store_true", help="read the password from standard input"
    )
    arguments = parser.parse_args(argv)

    try:
        settings = load_settings()
        password = stdin.readline().rstrip("\n") if arguments.password_stdin else _ask_password()
        username = asyncio.run(_create(settings, arguments.username, arguments.email, password))
    except SettingsError as error:
        return _refuse(str(error))
    except AdministratorExists:
        return _refuse("an administrator already exists. Add accounts from the Admin page.")
    except AccountDetailsInvalid as error:
        return _refuse(f"the {error.field} {error.problem}.")
    except AccountTaken as error:
        return _refuse(f"another account already has that {error.field}.")
    print(f"Created the administrator {username}.")
    return 0


async def _create(settings: Settings, username: str, email: str, password: str) -> str:
    engine = create_database_engine(settings)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            user = await create_first_administrator(
                session, PasswordHasher(settings), username, email, password
            )
            return user.username
    finally:
        await engine.dispose()


def _ask_password() -> str:
    password = getpass.getpass("Password: ")
    if getpass.getpass("Password again: ") != password:
        raise SystemExit("Not created: the two passwords differ.")
    return password


def _refuse(reason: str) -> int:
    print(f"Not created: {reason}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
