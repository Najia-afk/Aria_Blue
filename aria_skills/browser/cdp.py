"""One browser of the browserless container, driven over its DevTools websocket (CDP).

The browser lives as long as the connection: when it is closed, or this process ends, browserless
ends the browser with everything in it.
"""
import asyncio
import json
import logging
from collections.abc import Callable
from urllib.parse import urlencode

from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

# websockets writes the address of a connection, and with it the token, to its log at DEBUG.
_quiet = logging.getLogger("aria.skills.browser.wire")
_quiet.setLevel(logging.WARNING)

MAX_MESSAGE_BYTES = 64 * 1024 * 1024
ANSWER_SECONDS = 20.0


class CdpError(Exception):
    """The browser refused a command, did not answer, or is gone."""


class Cdp:
    def __init__(self, socket):
        self._socket, self._last, self._waiting = socket, 0, {}
        self._running: set[asyncio.Task] = set()
        self.on_event: Callable[[str, dict, str], None] = lambda method, params, session: None
        self._reader = asyncio.create_task(self._read())

    @classmethod
    async def open(cls, base_url: str, token: str, launch: dict, lifetime_seconds: int) -> "Cdp":
        query = {"timeout": lifetime_seconds * 1000, "launch": json.dumps(launch)} | ({"token": token} if token else {})
        address = f"{base_url.rstrip('/').replace('http', 'ws', 1)}/chromium?{urlencode(query)}"
        try:
            # No ping: Chrome is asked by commands. No proxy: the browser is a neighbour on the internal network.
            socket = await connect(address, max_size=MAX_MESSAGE_BYTES, compression=None, ping_interval=None,
                                   open_timeout=ANSWER_SECONDS, close_timeout=3, proxy=None, logger=_quiet)
        except (OSError, WebSocketException, TimeoutError) as exc:
            raise CdpError(f"The browser service did not open a browser ({type(exc).__name__})") from None
        return cls(socket)

    @property
    def closed(self) -> bool:
        return self._reader.done()

    async def _read(self) -> None:
        try:
            async for text in self._socket:
                message = json.loads(text)
                if "id" in message:
                    if (waiting := self._waiting.pop(message["id"], None)) and not waiting.done():
                        waiting.set_result(message)
                else:
                    try:
                        self.on_event(message["method"], message.get("params") or {}, message.get("sessionId") or "")
                    except Exception:
                        _quiet.exception("Browser event %s not handled", message.get("method"))
        except WebSocketException:
            pass
        finally:
            for waiting in self._waiting.values():
                if not waiting.done():
                    waiting.set_exception(CdpError("The browser is closed"))
            self._waiting.clear()

    async def send(self, method: str, params: dict | None = None, session: str = "") -> dict:
        if self.closed:
            raise CdpError("The browser is closed")
        self._last += 1
        number, answer = self._last, asyncio.get_running_loop().create_future()
        self._waiting[number] = answer
        try:
            await self._socket.send(json.dumps(
                {"id": number, "method": method, "params": params or {}} | ({"sessionId": session} if session else {})))
            message = await asyncio.wait_for(answer, ANSWER_SECONDS)
        except TimeoutError:
            raise CdpError(f"The browser did not answer ({method})") from None
        except WebSocketException:
            raise CdpError("The browser is closed") from None
        finally:
            self._waiting.pop(number, None)
        if "error" in message:
            raise CdpError(f"{method}: {message['error'].get('message', 'refused')}")
        return message.get("result") or {}

    def run(self, work) -> None:
        """Do ``work`` beside the reader: an event must not wait for an answer the reader has to read."""
        task = asyncio.create_task(self._quietly(work))
        self._running.add(task)
        task.add_done_callback(self._running.discard)

    @staticmethod
    async def _quietly(work) -> None:
        try:
            await work
        except CdpError as exc:  # a page that is gone cannot answer any more
            _quiet.debug("%s", exc)

    async def close(self) -> None:
        for task in list(self._running):
            task.cancel()
        await self._socket.close()
        await asyncio.gather(self._reader, return_exceptions=True)
