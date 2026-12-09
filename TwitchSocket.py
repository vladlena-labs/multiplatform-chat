"""Receive-only EventSub WebSocket transport using asyncio streams."""
import asyncio
import base64
import hashlib
import os
import ssl
import struct
from urllib.parse import urlsplit

LIMIT = 2 ** 20
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


async def connect(url):
    endpoint = urlsplit(url)
    if endpoint.scheme != "wss" or not endpoint.hostname or endpoint.username or endpoint.fragment:
        raise ValueError("Invalid EventSub endpoint")
    host = endpoint.hostname
    port = endpoint.port or 443
    target = endpoint.path or "/"
    if endpoint.query:
        target += "?" + endpoint.query
    if any(ord(c) < 33 or ord(c) > 126 for c in target):
        raise ValueError("Invalid EventSub path")
    reader, writer = await asyncio.wait_for(asyncio.open_connection(
        host, port, ssl=ssl.create_default_context(), server_hostname=host), 15)
    try:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        authority = host if port == 443 else "{}:{}".format(host, port)
        request = ("GET {} HTTP/1.1\r\nHost: {}\r\nUpgrade: websocket\r\n"
                   "Connection: Upgrade\r\nSec-WebSocket-Key: {}\r\n"
                   "Sec-WebSocket-Version: 13\r\n\r\n").format(target, authority, key)
        writer.write(request.encode("ascii"))
        await writer.drain()
        reply = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 15)
        status, *lines = reply.decode("latin1").split("\r\n")
        headers = {}
        for line in filter(None, lines):
            name, value = line.split(":", 1)
            headers[name.lower()] = value.strip()
        expected = base64.b64encode(hashlib.sha1((key + GUID).encode("ascii")).digest()).decode("ascii")
        if (status.split()[:2] != ["HTTP/1.1", "101"]
                or headers.get("sec-websocket-accept") != expected
                or headers.get("upgrade", "").lower() != "websocket"
                or "upgrade" not in [s.strip().lower() for s in headers.get("connection", "").split(",")]
                or headers.get("sec-websocket-extensions")):
            raise ConnectionError("WebSocket upgrade refused")
        return Socket(reader, writer)
    except BaseException:
        writer.close()
        raise


class Socket:
    def __init__(self, reader, writer):
        self.reader = reader
        self.writer = writer
        self.closed = False

    async def control(self, opcode, data):
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.writer.write(bytes((0x80 | opcode, 0x80 | len(data))) + mask + masked)
        await self.writer.drain()

    async def recv(self):
        message = bytearray()
        fragmented = False
        while True:
            first, second = await self.reader.readexactly(2)
            final, opcode, size = bool(first & 128), first & 15, second & 127
            if first & 112 or second & 128 or opcode not in (0, 1, 8, 9, 10):
                raise ValueError("Unsupported WebSocket frame")
            if opcode >= 8 and (not final or size > 125):
                raise ValueError("Invalid control frame")
            if size == 126:
                size, = struct.unpack("!H", await self.reader.readexactly(2))
            elif size == 127:
                size, = struct.unpack("!Q", await self.reader.readexactly(8))
            if size > LIMIT or (opcode < 8 and len(message) + size > LIMIT):
                raise ValueError("EventSub message too large")
            data = await self.reader.readexactly(size)
            if opcode == 8:
                await self.close()
                raise ConnectionError("EventSub closed")
            if opcode == 9:
                await self.control(10, data)
            if opcode >= 8:
                continue
            if (opcode == 0) != fragmented:
                raise ValueError("Invalid continuation")
            message.extend(data)
            if final:
                return message.decode("utf-8")
            fragmented = True

    async def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            await asyncio.wait_for(self.control(8, b"\x03\xe8"), 2)
        except (OSError, asyncio.TimeoutError):
            pass
        finally:
            self.writer.close()
