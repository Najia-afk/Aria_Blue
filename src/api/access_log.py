"""S-246: one access line per request: method, path, status and duration.

Never the query string: the chat socket reads its key there. A request that went well and fast
is a debug line; a refusal or a slow one informs; a server error warns.
"""

import logging

logger = logging.getLogger("aria.access")

SLOW_MS = 100


def level_of(status: int, elapsed_ms: float) -> int:
    if status >= 500:
        return logging.WARNING
    return logging.INFO if status >= 400 or elapsed_ms > SLOW_MS else logging.DEBUG


def log_request(method: str, path: str, status: int, elapsed_ms: float) -> None:
    logger.log(level_of(status, elapsed_ms), "%s %s %s %.1fms", method, path, status, elapsed_ms)
