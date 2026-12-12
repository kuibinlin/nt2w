"""WI-005 C3 and WI-007 C5: the pure pipeline loads nothing heavy, so the API and every worker can import it."""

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
    """C3 (WI-005), C5 (WI-007): checked in a fresh interpreter, since this test process has the web
    framework loaded. chunk_transcripts imports every other module of the package."""
    program = (
        "import sys\n"
        "import nt2w.transcription.chunk_transcripts\n"
        f"print(','.join(name for name in {OUTSIDE_LIBRARIES!r} if name in sys.modules))\n"
    )

    result = subprocess.run(
        [sys.executable, "-c", program], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == ""
