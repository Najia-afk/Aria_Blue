"""Egress proxy for the sandbox: the public internet, and nothing else.

The sandbox runs code written by the model. It sits on an internal Docker
network with no route out; this proxy is its only way to the internet. Every
destination is resolved here and must be a public address, so sandbox code can
install packages and fetch web pages but cannot reach other containers, the
host, the dashboard (which adds API keys to requests) or the LAN.

Supports CONNECT tunnels (HTTPS) and plain HTTP requests in absolute form.
Standard library only.
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import socket

logger = logging.getLogger("sandbox.egress")

ALLOWED_PORTS = frozenset(
    int(p) for p in os.environ.get("SANDBOX_EGRESS_PORTS", "80,443").split(",") if p.strip()
)
MAX_CONNECTIONS = int(os.environ.get("SANDBOX_EGRESS_MAX_CONNECTIONS", "32"))
MAX_HEAD_BYTES = 16 * 1024
CONNECT_TIMEOUT = 10.0
IDLE_TIMEOUT = 120.0


class Denied(Exception):
    """The destination is not allowed; the message is shown to the caller."""


def split_host_port(target: str, default_port: int) -> tuple[str, int]:
    """'host:443', '[::1]:443' or 'host' -> (host, port)."""
    target = target.strip()
    if target.startswith("["):
        host, _, rest = target[1:].partition("]")
        port = rest.lstrip(":")
    else:
        host, _, port = target.rpartition(":") if target.count(":") == 1 else (target, "", "")
    if not host:
        raise Denied("missing host")
    try:
        return host.lower().rstrip("."), int(port) if port else default_port
    except ValueError:
        raise Denied("invalid port") from None


def require_public(host: str, port: int, addresses: list[str]) -> str:
    """Return the address to connect to, or raise Denied.

    Every resolved address must be public: a name that resolves to one public
    and one private address is refused, and the caller connects to the address
    returned here rather than resolving the name a second time.
    """
    if port not in ALLOWED_PORTS:
        raise Denied(f"port {port} is not allowed (allowed: {sorted(ALLOWED_PORTS)})")
    if not addresses:
        raise Denied(f"{host} does not resolve")
    for raw in addresses:
        address = ipaddress.ip_address(raw)
        mapped = getattr(address, "ipv4_mapped", None)
        if not (mapped or address).is_global:
            raise Denied(f"{host} is not a public internet address")
    return addresses[0]


async def resolve(host: str, port: int) -> list[str]:
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return []
    return list(dict.fromkeys(info[4][0] for info in infos))


async def open_upstream(host: str, port: int):
    address = require_public(host, port, await resolve(host, port))
    return await asyncio.wait_for(asyncio.open_connection(address, port), CONNECT_TIMEOUT)


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await asyncio.wait_for(reader.read(65536), IDLE_TIMEOUT):
            writer.write(data)
            await writer.drain()
    except (asyncio.TimeoutError, ConnectionError, OSError):
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def _reply(writer: asyncio.StreamWriter, status: str, message: str) -> None:
    body = f"sandbox egress: {message}\n".encode()
    writer.write(
        f"HTTP/1.1 {status}\r\nContent-Type: text/plain\r\nContent-Length: {len(body)}\r\n"
        "Connection: close\r\n\r\n".encode() + body
    )
    try:
        await writer.drain()
    finally:
        writer.close()


_slots = asyncio.Semaphore(MAX_CONNECTIONS)


async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    if _slots.locked():
        await _reply(writer, "503 Service Unavailable", "too many connections")
        return
    async with _slots:
        target = "?"
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), CONNECT_TIMEOUT)
            if len(head) > MAX_HEAD_BYTES:
                raise Denied("request headers too large")
            request_line, _, header_block = head.partition(b"\r\n")
            method, target, version = request_line.decode("latin-1").split(" ", 2)

            if method.upper() == "CONNECT":
                host, port = split_host_port(target, 443)
                up_reader, up_writer = await open_upstream(host, port)
                writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            else:
                scheme, sep, rest = target.partition("://")
                if not sep or scheme.lower() != "http":
                    raise Denied("only http:// URLs and CONNECT are supported")
                authority, _, path = rest.partition("/")
                host, port = split_host_port(authority.rpartition("@")[2], 80)
                up_reader, up_writer = await open_upstream(host, port)
                headers = [
                    line for line in header_block.split(b"\r\n")
                    if line and not line.lower().startswith((
                        b"proxy-",
                        b"connection:",
                        b"authorization:",
                        b"x-api-key:",
                        b"x-operator-key:",
                        b"cookie:",
                    ))
                ]
                up_writer.write(
                    f"{method} /{path} {version}\r\n".encode("latin-1")
                    + b"\r\n".join(headers) + b"\r\nConnection: close\r\n\r\n"
                )
            await writer.drain()
            await up_writer.drain()
            logger.info("allow %s %s", method, target)
            await asyncio.gather(_pipe(reader, up_writer), _pipe(up_reader, writer))
        except Denied as denied:
            logger.warning("deny %s: %s", target, denied)
            await _reply(writer, "403 Forbidden", str(denied))
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError,
                ConnectionError, OSError, ValueError) as error:
            logger.info("fail %s: %s", target, type(error).__name__)
            try:
                await _reply(writer, "502 Bad Gateway", f"could not reach {target}")
            except Exception:
                pass


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    port = int(os.environ.get("SANDBOX_EGRESS_PORT", "3128"))
    server = await asyncio.start_server(handle, "0.0.0.0", port, limit=MAX_HEAD_BYTES)
    logger.info("listening on :%d, ports %s, public destinations only", port, sorted(ALLOWED_PORTS))
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
