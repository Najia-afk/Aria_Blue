"""The key that signs the caller identity, read from its database row (S-220).

``ensure_schema()`` makes the row once (src/api/db/session.py). The API reads it at its start
and hands it to ``aria_skills.turn_identity``, which signs every request of a turn and verifies
the signatures that arrive: the engine's turns run in that process. Nothing else reads the row:
no route, no tool, no skill.
"""
import asyncio
import logging
import time

from aria_skills import turn_identity

logger = logging.getLogger("aria.engine.turn_signing")

# Seconds before a key that could not be read is asked for again.
_RETRY_SECONDS = 60
_next_read = 0.0


async def ensure_signing_key(db_factory) -> bool:
    """Give this process the signing key when it has none yet; whether it has one now. Never raises.

    Without the key (the row is not there yet, the database is away) turns run unsigned and
    their names are treated as before S-220. A failed read is tried again after _RETRY_SECONDS.
    """
    global _next_read
    if turn_identity.has_signing_key():
        return True
    if time.monotonic() < _next_read:
        return False
    _next_read = time.monotonic() + _RETRY_SECONDS
    try:
        from sqlalchemy import select

        from db.models import EngineSigningKey

        async with db_factory() as db:
            secret = (await db.execute(
                select(EngineSigningKey.secret).where(EngineSigningKey.purpose == EngineSigningKey.TURN_IDENTITY)
            )).scalar_one_or_none()
    except Exception as exc:
        # The class of the error only: the text of a database error can quote a stored value.
        logger.warning("Signing key not read, turns stay unsigned: %s", type(exc).__name__)
        return False
    if isinstance(secret, str):
        turn_identity.use_signing_key(secret)
    return turn_identity.has_signing_key()


async def _until_read(db_factory) -> None:
    while not await ensure_signing_key(db_factory):
        await asyncio.sleep(_RETRY_SECONDS)


async def load_signing_key(db_factory) -> None:
    """Read the key at the start of a process; when it is not there, keep asking in the background."""
    if await ensure_signing_key(db_factory):
        logger.info("Turn signing key loaded: the requests of a turn are signed")
        return
    from aria_engine.exceptions import safe_fire_and_forget

    logger.warning("Turn signing key not loaded: turns run unsigned until it is read")
    safe_fire_and_forget(_until_read(db_factory), name="turn-signing-key")
