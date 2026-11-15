"""Transport B: Unix domain socket, one JSON envelope per line, stdlib asyncio.

The socket is 0600 inside the 0700 runtime directory, and each connection's
peer uid is read from the kernel (SO_PEERCRED) and must be this user.
Change events are pushed on the same connection as lines without an id.
"""
from __future__ import annotations

import asyncio
import json
import os
import signal
import socket
import struct

import core

MAX_LINE = 64 * 1024


async def main() -> None:
    c = core.Core(core.data_dir() / "spike.sqlite3")
    loop = asyncio.get_running_loop()
    path = core.runtime_dir() / "service.sock"
    path.unlink(missing_ok=True)
    writers: set[asyncio.StreamWriter] = set()

    def push(event: dict) -> None:
        line = (json.dumps(event, separators=(",", ":")) + "\n").encode()
        for w in list(writers):
            w.write(line)

    unsubscribe = c.subscribe(lambda e: loop.call_soon_threadsafe(push, e))

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        sock = writer.get_extra_info("socket")
        _pid, uid, _gid = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid != os.getuid():
            writer.close()
            return
        writers.add(writer)
        try:
            while True:
                try:
                    line = await reader.readline()
                except ValueError:  # line longer than the stream limit
                    break
                if not line:
                    break
                try:
                    request = json.loads(line)
                except ValueError:
                    request = None
                response = c.call(request)
                writer.write((json.dumps(response, separators=(",", ":")) + "\n").encode())
                await writer.drain()
        except ConnectionError:
            pass
        finally:
            writers.discard(writer)
            writer.close()

    old_umask = os.umask(0o177)
    try:
        server = await asyncio.start_unix_server(serve, path=str(path), limit=MAX_LINE)
    finally:
        os.umask(old_umask)
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    print(f"ready uds {path}", flush=True)
    await stop.wait()
    server.close()
    for w in list(writers):
        w.close()
    await server.wait_closed()
    unsubscribe()
    path.unlink(missing_ok=True)
    c.close()


if __name__ == "__main__":
    asyncio.run(main())
