"""Experimental request-log observations for newly queued delegation requests.

Call only after the enqueue route has verified the caller and validated its
server-loaded, locked sessions. This is not a complete privacy writer barrier.
"""
import logging

logger = logging.getLogger("aria.api.delegation_privacy_producer")


def capture_session_facts(parent, child=None):
    """Copy immutable facts while the validated session rows are still locked."""
    try:
        sessions = (parent,) if child is None else (parent, child)
        return tuple((session.id, session.privacy_mode) for session in sessions)
    except Exception:
        logger.warning("Delegation privacy could not be captured.")
        return None


def observe_new_delegation(scope, facts):
    """Observe committed work without claiming its full lineage is known."""
    try:
        import request_log

        if any(privacy == "private" for _, privacy in facts):
            classification = request_log.PRIVATE_DELEGATION
        else:
            classification = request_log.UNKNOWN
        request_log.observe_delegation_privacy(
            scope, classification, tuple(session_id for session_id, _ in facts),
        )
    except Exception:
        # A missing or failed observation must remain unsealed in the guard.
        logger.warning("Delegation privacy could not be observed.")
