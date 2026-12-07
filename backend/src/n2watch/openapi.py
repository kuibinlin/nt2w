"""Print the API's OpenAPI schema, from which the frontend's types are generated.

Run by `make api-types`; `make check` fails when the committed types are out of
date. The API serves no schema route of its own (see main.py).
"""

import json
from typing import Any

from pydantic import SecretStr

from n2watch.core.problems import PROBLEM_MEDIA_TYPE
from n2watch.core.settings import Settings
from n2watch.main import create_app

# Building the schema needs the routes, not a database; the engine is never used.
_SCHEMA_ONLY_SETTINGS = Settings(
    database_url=SecretStr("postgresql+psycopg://unused@localhost/unused")
)


def with_problem_media_type(schema: dict[str, Any]) -> dict[str, Any]:
    """File each error response under the media type the API sends it with.

    FastAPI puts an additional response's model under application/json, but a
    problem is sent as application/problem+json (core/problems.py).
    """
    for operations in schema["paths"].values():
        for operation in operations.values():
            error = operation["responses"]["default"]
            error["content"] = {PROBLEM_MEDIA_TYPE: error["content"].pop("application/json")}
    return schema


def main() -> None:
    schema = with_problem_media_type(create_app(_SCHEMA_ONLY_SETTINGS).openapi())
    print(json.dumps(schema, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
