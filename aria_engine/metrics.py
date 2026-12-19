"""
Prometheus counters of the engine.

The two series the engine writes: a model fallback (llm_gateway) and a failure to close the
session of a job (scheduler). They are in the default registry of their process. The series
nothing wrote, the decorators nothing used and the metrics server nothing started are gone (S-248).
"""
from prometheus_client import REGISTRY, CollectorRegistry, Counter

registry = REGISTRY


class AriaMetrics:
    """The engine's metrics in one place."""

    def __init__(self, reg: CollectorRegistry = registry):
        self.llm_fallback_total = Counter(
            "aria_llm_fallback_total",
            "Total LLM fallback events",
            ["primary_model", "fallback_model"],
            registry=reg,
        )

        self.scheduler_session_close_failures_total = Counter(
            "aria_scheduler_session_close_failures_total",
            "Total scheduler session close/cleanup failures",
            ["job_id", "phase"],
            registry=reg,
        )


# Singleton
METRICS = AriaMetrics()
