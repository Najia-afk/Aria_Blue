"""
Aria Brain API — Configuration
All environment variables and service configuration in one place.
"""

import os
import logging
from pathlib import Path
from datetime import datetime, timezone

from aria_engine.env import env

_logger = logging.getLogger("aria.config")


def _load_stack_env_if_present() -> None:
    """Best-effort load of stacks/brain/.env into process env.

    Only fills missing keys; never overrides explicitly provided env vars.
    """
    env_path = Path(__file__).resolve().parents[2] / "stacks" / "brain" / ".env"
    if not env_path.exists():
        return

    try:
        for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except Exception as e:
        _logger.warning("Failed to load stack .env from %s: %s", env_path, e)

# ── Database ──────────────────────────────────────────────────────────────────
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    _load_stack_env_if_present()
    db_user = os.getenv("DB_USER", "aria_admin")
    db_password = os.getenv("DB_PASSWORD", "admin")
    db_host = os.getenv("DB_HOST", "localhost")
    db_port = os.getenv("DB_PORT", "5432")
    db_name = os.getenv("DB_NAME", "aria_warehouse")
    DATABASE_URL = (
        f"postgresql+asyncpg://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}"
    )
    logging.getLogger("aria.api").warning(
        "DATABASE_URL not set — using fallback DSN from DB_* env/defaults"
    )

# ── Networking ────────────────────────────────────────────────────────────────
DOCKER_HOST_IP = os.getenv("DOCKER_HOST_IP", "host.docker.internal")
MLX_ENABLED = os.getenv("MLX_ENABLED", "false").lower() == "true"

# ── Service discovery (name → (base_url, health_path)) ───────────────────────
SERVICE_URLS: dict[str, tuple[str, str]] = {
    "grafana":    (os.getenv("GRAFANA_URL",    "http://grafana:3000"),           "/api/health"),
    "prometheus": (os.getenv("PROMETHEUS_URL",  "http://prometheus:9090"),        "/prometheus/-/healthy"),
    "ollama":     (os.getenv("OLLAMA_URL",      f"http://{DOCKER_HOST_IP}:11434"), "/api/tags"),
    "litellm":    (env("LITELLM_URL"),          "/health/liveliness"),
    "pgadmin":    (os.getenv("PGADMIN_URL",     "http://aria-pgadmin:80"),       "/"),
    "browser":    (os.getenv("BROWSER_URL", "http://aria-browser:3000"),         "/"),
    "traefik":    (os.getenv("TRAEFIK_URL",     "http://traefik:8080"),          "/api/overview"),
    "aria-web":   (os.getenv("ARIA_WEB_URL",    "http://aria-web:5000"),         "/"),
    "aria-api":   (os.getenv("ARIA_API_SELF_URL", f"http://localhost:{os.getenv('API_INTERNAL_PORT', '8000')}"), "/health"),
}

OPTIONAL_SERVICE_IDS: set[str] = {
    value.strip()
    for value in os.getenv(
        "ARIA_OPTIONAL_SERVICES",
        "grafana,prometheus,pgadmin",
    ).split(",")
    if value.strip()
}

if MLX_ENABLED:
    SERVICE_URLS["mlx"] = (
        os.getenv("MLX_URL", f"http://{DOCKER_HOST_IP}:8080"),
        "/v1/models",
    )

# ── Admin / Service control ──────────────────────────────────────────────────
ARIA_ADMIN_TOKEN = os.getenv("ARIA_ADMIN_TOKEN")
if not ARIA_ADMIN_TOKEN:
    import logging as _logging
    _logging.getLogger("aria.api").warning("ARIA_ADMIN_TOKEN not set — admin endpoints will reject all requests")
SERVICE_CONTROL_ENABLED = os.getenv(
    "ARIA_SERVICE_CONTROL_ENABLED", "false"
).lower() in {"1", "true", "yes"}

# ── LiteLLM / Providers ─────────────────────────────────────────────────────
LITELLM_MASTER_KEY = env("LITELLM_MASTER_KEY")
MOONSHOT_KIMI_KEY  = env("MOONSHOT_KIMI_KEY") or ""
# Backward compatibility: support legacy OPENROUTER_API_KEY naming.
# Use `or` so empty OPEN_ROUTER_KEY still falls back to legacy key.
OPEN_ROUTER_KEY    = os.getenv("OPEN_ROUTER_KEY") or os.getenv("OPENROUTER_API_KEY", "")

# ── Startup jobs ─────────────────────────────────────────────────────────────
SKILL_BACKFILL_ON_STARTUP = os.getenv(
    "SKILL_BACKFILL_ON_STARTUP", "false"
).lower() in {"1", "true", "yes"}

SKILL_AUTO_WIRE = os.getenv(
    "ARIA_SKILL_AUTO_WIRE", "true"
).lower() in {"1", "true", "yes"}

# Schema steps at API start (S-282): how long one step may wait for a lock, and may run.
SCHEMA_LOCK_TIMEOUT_MS = int(os.getenv("SCHEMA_LOCK_TIMEOUT_MS", "5000"))
SCHEMA_STATEMENT_TIMEOUT_MS = int(os.getenv("SCHEMA_STATEMENT_TIMEOUT_MS", "60000"))

# ── Filesystem paths ────────────────────────────────────────────────────────
ARIA_AGENTS_ROOT = os.getenv("ARIA_AGENTS_ROOT", "/app/agents")
# U-4, U-11: the instance directory as this container sees it; empty when none is mounted.
ARIA_INSTANCE_PATH = os.getenv("ARIA_INSTANCE_PATH", "")
ARIA_CREATOR_NAME = os.getenv("ARIA_CREATOR_NAME", "Najia")
ARIA_OPERATOR_NAME = os.getenv("ARIA_OPERATOR_NAME", ARIA_CREATOR_NAME)
ARIA_JOBS_PATH = os.getenv("ARIA_JOBS_PATH", "/app/jobs.json")

# ── Runtime ──────────────────────────────────────────────────────────────────
STARTUP_TIME = datetime.now(timezone.utc)


def _product_version() -> str:
    """The one version (U-8): aria_engine/version.py, mounted beside this package in the API container."""
    try:
        from aria_engine.version import __version__
    except ImportError:  # this package alone, without the engine beside it
        return "0+unknown"
    return __version__


API_VERSION  = _product_version()

# ── Delegate transcripts (S-167) ──────────────────────────────────────────────
# The most characters of message text that one read of a delegated session's transcript returns.
DELEGATE_TRANSCRIPT_PAGE_CHARS = int(os.getenv("DELEGATE_TRANSCRIPT_PAGE_CHARS", "20000"))

# ── Private session (S-176) ───────────────────────────────────────────────────
# Hours without a message after which a private session nobody ended is ended and its messages
# are deleted (checked every hour). 0 switches the check off: then only an explicit end deletes.
PRIVATE_SESSION_IDLE_HOURS = max(0, int(os.getenv("PRIVATE_SESSION_IDLE_HOURS", "6")))

# ── Working memory (S-158) ────────────────────────────────────────────────────
# Seconds between two clean-ups of rows past their TTL (exported, then removed). The clean-up
# never runs at start-up: the first run is one period after the API starts. 0 switches it off.
WORKING_MEMORY_CLEANUP_INTERVAL_SECONDS = int(os.getenv("WORKING_MEMORY_CLEANUP_INTERVAL_SECONDS", "3600"))
# Retention of aria_data.working_memory_checkpoints: the newest N copies are kept, never fewer than 1.
WORKING_MEMORY_CHECKPOINTS_KEPT = max(1, int(os.getenv("WORKING_MEMORY_CHECKPOINTS_KEPT", "20")))

# 16-D: the operator clean-up commands (cleanup_commands.py). None of them runs at start-up.
# Rows exported, then deleted, per transaction.
CLEANUP_BATCH_ROWS = max(1, int(os.getenv("CLEANUP_BATCH_ROWS", "500")))
# S-237: a folder of aria_memories/ goes to archive/ when nobody wrote or read a file in it for
# the idle days and a notice named it at least the notice days before. Nothing is deleted.
ARTIFACT_ARCHIVE_IDLE_DAYS = max(1, int(os.getenv("ARTIFACT_ARCHIVE_IDLE_DAYS", "30")))
ARTIFACT_ARCHIVE_NOTICE_DAYS = max(0, int(os.getenv("ARTIFACT_ARCHIVE_NOTICE_DAYS", "7")))
# Categories whose files are scratch unless marked "keep"; anywhere else a file is kept unless
# marked "scratch". Which categories belong here is the owner's decision (review 9, question 3).
ARTIFACT_SCRATCH_CATEGORIES = frozenset(
    name.strip() for name in os.getenv("ARTIFACT_SCRATCH_CATEGORIES", "logs,sandbox").split(",") if name.strip()
)

# ── Goals board (S-181a) ──────────────────────────────────────────────────────
# Seconds between two runs that store the board columns (the column of a status, completed_at,
# the archive 24 hours after completion). GET /goals/board computes them and writes nothing.
# The first run is one period after the API starts. 0 switches the storing off.
GOAL_BOARD_SETTLE_INTERVAL_SECONDS = int(os.getenv("GOAL_BOARD_SETTLE_INTERVAL_SECONDS", "300"))
