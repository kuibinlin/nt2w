"""The pure pipeline loads nothing heavy, so the API and every worker can import it."""

import subprocess
import sys

OUTSIDE_LIBRARIES = [
    "fastapi",
    "starlette",
    "sqlalchemy",
    "psycopg",
    "pydantic",
    "taskiq",
    "redis",
    "torch",
    "transformers",
    "numpy",
    "mlx",
]


def test_c3_importing_the_pipeline_loads_no_web_database_queue_or_model_library() -> None:
    """C3: checked in a fresh interpreter, since this test process has the web framework loaded."""
    program = (
        "import sys\n"
        "import n2watch.transcription.chunking, n2watch.transcription.segments\n"
        f"print(','.join(name for name in {OUTSIDE_LIBRARIES!r} if name in sys.modules))\n"
    )

    result = subprocess.run(
        [sys.executable, "-c", program], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == ""
