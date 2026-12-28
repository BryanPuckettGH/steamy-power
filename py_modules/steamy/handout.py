"""Only in test versions: the reports for a phone in the same Wi-Fi, for when GitHub can't be reached.

Only while somebody asked for it, only for some minutes, and only with the number in the address.
"""

import asyncio
import json
import secrets
import socket

PORT = 8765
LASTS_S = 900


def address():
    """This handheld's own one in the Wi-Fi. Nothing is sent for this."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return None


class Handout:
    def __init__(self, reports, address=address, port=PORT):
        self.reports, self.address, self.port = reports, address, port
        self.server = self.url = self._timer = None
        self.fetched = False

    async def start(self):
        await self.stop()
        host = self.address()
        if host is None:
            return False
        self.code, self.fetched = f"{secrets.randbelow(9000) + 1000}", False
        self.server = await asyncio.start_server(self._answer, "0.0.0.0", self.port, limit=8192)
        self.url = f"{host}:{self.port}/{self.code}"
        self._timer = asyncio.get_running_loop().call_later(LASTS_S, lambda: asyncio.ensure_future(self.stop()))
        return True

    async def stop(self):
        server, self.server, self.url = self.server, None, None
        if self._timer:
            self._timer.cancel()
            self._timer = None
        if server:
            server.close()

    async def _answer(self, reader, writer):
        try:
            line = (await asyncio.wait_for(reader.readline(), 10)).split()
            while (await asyncio.wait_for(reader.readline(), 10)).strip():
                pass
            right = len(line) > 1 and line[0] == b"GET" and secrets.compare_digest(line[1].strip(b"/"), self.code.encode())
            if right:
                body = json.dumps(self.reports(), separators=(",", ":")).encode()
                head = 'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Disposition: attachment; filename="steamy-results.json"\r\n'
            else:
                await asyncio.sleep(1)       # no quick guessing
                body, head = b"Not here", "HTTP/1.1 404 Not Found\r\nContent-Type: text/plain\r\n"
            writer.write(f"{head}Content-Length: {len(body)}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n".encode() + body)
            await asyncio.wait_for(writer.drain(), 60)
            self.fetched = self.fetched or right
        except (OSError, ValueError, asyncio.TimeoutError):
            pass
        finally:
            writer.close()
