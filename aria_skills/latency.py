# aria_skills/latency.py
"""
Skill latency logging decorator (S-165).

.. deprecated:: 3.0
    Prefer ``BaseSkill.execute_with_metrics()`` which consolidates latency
    tracking into Prometheus + DB telemetry + in-memory health dashboard.
    ``@log_latency`` will be removed in a future release.

Measures execution time of async skill methods and writes it to the debug
log (no API route stores a latency record).
Never breaks the decorated method if logging fails.
"""
import functools
import logging
import time
import warnings

logger = logging.getLogger(__name__)


def log_latency(method):
    """Decorator to log skill method execution latency.

    .. deprecated:: 3.0
        Use ``execute_with_metrics()`` instead.  This decorator is kept for
        backward-compatibility but will be removed in a future release.

    Usage::

        from aria_skills.latency import log_latency

        class MySkill(BaseSkill):
            @log_latency
            async def execute(self, ...):
                ...

    Behaviour:
    - Measures wall-clock time (``time.monotonic``) around the awaited method.
    - Logs skill, method, duration and error via ``logger.debug``.
    - Exceptions from the wrapped method propagate normally.
    - Logging failures are silently swallowed so they never break the skill.
    """

    warnings.warn(
        "log_latency is deprecated — use BaseSkill.execute_with_metrics() instead (S-25)",
        DeprecationWarning,
        stacklevel=2,
    )

    @functools.wraps(method)
    async def wrapper(self, *args, **kwargs):
        start = time.monotonic()
        error = None
        try:
            result = await method(self, *args, **kwargs)
            return result
        except Exception as e:
            error = str(e)
            raise
        finally:
            elapsed_ms = (time.monotonic() - start) * 1000
            try:
                skill_name = getattr(self, "name", self.__class__.__name__)
                method_name = method.__name__
                logger.debug(
                    "%s.%s: %.1fms%s",
                    skill_name,
                    method_name,
                    elapsed_ms,
                    f" error={error}" if error else "",
                )
            except Exception:
                pass  # Never break the skill for logging

    return wrapper
