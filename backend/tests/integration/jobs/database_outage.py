"""A way to PostgreSQL that a test can cut, to play a database restart under a running worker.

The worker under test connects through a small TCP relay on this machine.
While the relay is cut, it closes every connection through it, those already
open and every new one, as a restarting PostgreSQL does; the driver sees the
same errors it would see then. The test's own sessions go straight to the
database and keep working.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from pydantic import SecretStr
from sqlalchemy.engine import make_url

from nt2w.core.settings import JobSettings

READ_SIZE_BYTES = 65_536


class InterruptibleDatabase:
    """The relay: forwards connections to PostgreSQL until it is cut, and again once it is restored."""

    def __init__(self, database_host: str, database_port: int) -> None:
        self._database_host = database_host
        self._database_port = database_port
        self._open_connections: set[asyncio.StreamWriter] = set()
        self.is_cut = False
        self.refused_connections = 0

    def cut(self) -> None:
        """Close every open connection, and refuse new ones until `restore`."""
        self.is_cut = True
        for connection in list(self._open_connections):
            connection.transport.abort()

    def restore(self) -> None:
        self.is_cut = False

    async def relay(
        self, client_reader: asyncio.StreamReader, client: asyncio.StreamWriter
    ) -> None:
        if self.is_cut:
            self.refused_connections += 1
            client.transport.abort()
            return
        database_reader, database = await asyncio.open_connection(
            self._database_host, self._database_port
        )
        connection = {client, database}
        self._open_connections |= connection
        try:
            await asyncio.gather(
                _forward(client_reader, database), _forward(database_reader, client)
            )
        finally:
            self._open_connections -= connection
            for writer in connection:
                writer.transport.abort()


async def _forward(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """Copy bytes one way until either side closes; then close the other."""
    with suppress(OSError):
        while data := await reader.read(READ_SIZE_BYTES):
            writer.write(data)
            await writer.drain()
    writer.transport.abort()


@asynccontextmanager
async def interruptible_database(
    settings: JobSettings,
) -> AsyncIterator[tuple[InterruptibleDatabase, JobSettings]]:
    """Start a relay to the settings' database; yield it, and the settings that connect through it."""
    database_url = make_url(settings.database_url.get_secret_value())
    assert database_url.host is not None and database_url.port is not None
    database = InterruptibleDatabase(database_url.host, database_url.port)
    server = await asyncio.start_server(database.relay, "127.0.0.1", 0)
    relay_port: int = server.sockets[0].getsockname()[1]
    relayed_url = database_url.set(host="127.0.0.1", port=relay_port)
    relayed_settings = settings.model_copy(
        update={"database_url": SecretStr(relayed_url.render_as_string(hide_password=False))}
    )
    try:
        yield database, relayed_settings
    finally:
        database.cut()
        server.close()
        await server.wait_closed()
