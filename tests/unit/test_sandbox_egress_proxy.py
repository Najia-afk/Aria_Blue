"""The sandbox egress proxy reaches the public internet and nothing internal."""
import asyncio
import importlib.util
from pathlib import Path

import pytest

_PROXY_SOURCE = Path(__file__).resolve().parents[2] / "stacks" / "sandbox" / "egress_proxy.py"
if not _PROXY_SOURCE.is_file():
    # The nightly job runs this directory inside aria-engine, where stacks/ is not mounted.
    pytest.skip("stacks/sandbox/egress_proxy.py is not available here", allow_module_level=True)

_spec = importlib.util.spec_from_file_location("egress_proxy", _PROXY_SOURCE)
proxy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(proxy)


@pytest.mark.parametrize("addresses", [
    ["127.0.0.1"],                    # loopback
    ["172.18.0.2"],                   # another container
    ["192.168.65.254"],               # host.docker.internal
    ["192.168.1.50"],                 # the LAN / dashboard
    ["10.0.0.5"],
    ["169.254.169.254"],              # link-local / metadata
    ["100.100.100.100"],              # CGNAT / Tailscale
    ["::1"], ["fd00::1"], ["::ffff:10.0.0.1"],
    ["93.184.216.34", "192.168.1.50"],  # one private answer is enough to refuse
    [],
])
def test_internal_destinations_are_denied(addresses):
    with pytest.raises(proxy.Denied):
        proxy.require_public("name.test", 443, addresses)


def test_public_destination_is_pinned_to_the_checked_address():
    assert proxy.require_public("pypi.org", 443, ["151.101.0.223", "151.101.64.223"]) == "151.101.0.223"


def test_other_ports_are_denied():
    with pytest.raises(proxy.Denied, match="port 22"):
        proxy.require_public("github.com", 22, ["140.82.112.3"])


@pytest.mark.parametrize("target, default, expected", [
    ("pypi.org:443", 443, ("pypi.org", 443)),
    ("Example.ORG.", 80, ("example.org", 80)),
    ("[::1]:443", 443, ("::1", 443)),
])
def test_split_host_port(target, default, expected):
    assert proxy.split_host_port(target, default) == expected


async def _request(port: int, payload: bytes) -> bytes:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(payload)
    await writer.drain()
    data = await asyncio.wait_for(reader.read(65536), 5)
    writer.close()
    return data


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [
    b"CONNECT 127.0.0.1:443 HTTP/1.1\r\nHost: 127.0.0.1:443\r\n\r\n",
    b"CONNECT localhost:443 HTTP/1.1\r\n\r\n",
    b"GET http://192.168.1.50:80/api/goals HTTP/1.1\r\nHost: 192.168.1.50\r\n\r\n",
    b"GET http://169.254.169.254/latest/meta-data/ HTTP/1.1\r\n\r\n",
    b"GET https://pypi.org/ HTTP/1.1\r\n\r\n",          # https must use CONNECT
    b"GET /etc/passwd HTTP/1.1\r\n\r\n",
])
async def test_proxy_answers_403_without_connecting(payload):
    server = await asyncio.start_server(proxy.handle, "127.0.0.1", 0)
    async with server:
        reply = await _request(server.sockets[0].getsockname()[1], payload)
    assert reply.startswith(b"HTTP/1.1 403 Forbidden")


@pytest.mark.asyncio
async def test_allowed_http_request_and_tunnel_are_relayed(monkeypatch):
    seen = []

    async def upstream(reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        seen.append(head)
        if head.startswith(b"ping"):
            writer.write(b"pong")
        else:
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
        await writer.drain()
        writer.close()

    origin = await asyncio.start_server(upstream, "127.0.0.1", 0)
    origin_port = origin.sockets[0].getsockname()[1]
    # Stand-in for a public host: allow exactly this test server.
    monkeypatch.setattr(proxy, "require_public", lambda host, port, addresses: "127.0.0.1")
    server = await asyncio.start_server(proxy.handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    async with origin, server:
        reply = await _request(port, (
            f"GET http://public.test:{origin_port}/simple/?q=1 HTTP/1.1\r\nHost: public.test\r\n"
            "Proxy-Authorization: Basic x\r\nAuthorization: Bearer secret\r\n"
            "X-API-Key: secret\r\nCookie: session=secret\r\nUser-Agent: t\r\n\r\n").encode())
        assert reply.endswith(b"ok")
        assert seen[0].startswith(b"GET /simple/?q=1 HTTP/1.1\r\n")
        assert b"Proxy-Authorization" not in seen[0] and b"User-Agent: t" in seen[0]
        assert b"Authorization:" not in seen[0]
        assert b"X-API-Key:" not in seen[0]
        assert b"Cookie:" not in seen[0]

        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(f"CONNECT public.test:{origin_port} HTTP/1.1\r\n\r\n".encode())
        assert (await reader.readuntil(b"\r\n\r\n")).startswith(b"HTTP/1.1 200")
        writer.write(b"ping\r\n\r\n")
        assert await asyncio.wait_for(reader.read(16), 5) == b"pong"
        writer.close()
