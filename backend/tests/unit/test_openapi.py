"""WI-003: the schema the frontend's types come from describes errors as sent."""

from pydantic import SecretStr

from n2watch.core.problems import PROBLEM_MEDIA_TYPE
from n2watch.core.settings import Settings
from n2watch.main import create_app
from n2watch.openapi import with_problem_media_type
from tests.conftest import UNREACHABLE_DATABASE_URL


def test_every_operation_declares_its_errors_as_problem_json() -> None:
    schema = with_problem_media_type(
        create_app(Settings(database_url=SecretStr(UNREACHABLE_DATABASE_URL))).openapi()
    )

    operations = [operation for path in schema["paths"].values() for operation in path.values()]
    assert operations
    for operation in operations:
        assert operation["responses"]["default"]["content"] == {
            PROBLEM_MEDIA_TYPE: {"schema": {"$ref": "#/components/schemas/Problem"}}
        }
