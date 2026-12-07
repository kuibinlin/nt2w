"""Print the API's OpenAPI schema, from which the frontend's types are generated.

Run by `make api-types`; `make check` fails when the committed types are out of
date. The API serves no schema route of its own (see main.py).
"""

import json

from pydantic import SecretStr

from n2watch.core.settings import Settings
from n2watch.main import create_app

# Building the schema needs the routes, not a database; the engine is never used.
_SCHEMA_ONLY_SETTINGS = Settings(
    database_url=SecretStr("postgresql+psycopg://unused@localhost/unused")
)


def main() -> None:
    print(json.dumps(create_app(_SCHEMA_ONLY_SETTINGS).openapi(), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
