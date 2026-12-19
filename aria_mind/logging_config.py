"""Structured logging configuration for Aria."""
import logging
import contextvars
import re
import uuid

try:
    import structlog
    HAS_STRUCTLOG = True
except ImportError:
    HAS_STRUCTLOG = False

correlation_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "correlation_id", default=""
)


# A credential in the query string of a URL: the chat socket reads its key there (S-246).
_URL_CREDENTIAL = re.compile(r"([?&](?:api[_-]?key|access_token|token)=)[^&\s\"']+", re.IGNORECASE)
# Loggers of the web server: they keep handlers of their own, so the formatter below never sees them.
_SERVER_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


def redact_credentials(text: str) -> str:
    """``text`` without the credentials a transport URL carries."""
    text = re.sub(r"(https?://api\.telegram\.org/bot)[^/\s]+", r"\1[REDACTED]", text)
    text = re.sub(r"(postgres(?:ql)?(?:\+\w+)?://[^:/\s]+:)[^@\s]+@", r"\1[REDACTED]@", text)
    return _URL_CREDENTIAL.sub(r"\1[REDACTED]", text)


class CredentialRedactingFormatter(logging.Formatter):
    """Keep credential-bearing transport URLs out of rendered logs."""

    def format(self, record: logging.LogRecord) -> str:
        return redact_credentials(super().format(record))


class CredentialRedactingFilter(logging.Filter):
    """The same redaction before a handler sees the record; its arguments keep their shape."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_credentials(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(redact_credentials(a) if isinstance(a, str) else a for a in record.args)
        return True


def redact_server_loggers() -> None:
    """Give the web server's loggers the filter, once."""
    for name in _SERVER_LOGGERS:
        server_logger = logging.getLogger(name)
        if not any(isinstance(f, CredentialRedactingFilter) for f in server_logger.filters):
            server_logger.addFilter(CredentialRedactingFilter())


def new_correlation_id() -> str:
    """Generate a new correlation ID."""
    return str(uuid.uuid4())[:8]

def add_correlation_id(logger, method_name, event_dict):
    """Structlog processor to add correlation ID."""
    cid = correlation_id_var.get("")
    if cid:
        event_dict["correlation_id"] = cid
    return event_dict

def configure_logging(level: int = logging.INFO):
    """Configure structured logging with structlog."""
    # Always configure stdlib root logger so standard logging.getLogger()
    # calls (used by scheduler, chat_engine, etc.) output to stderr.
    # Use force=True to ensure handler is added even if basicConfig was
    # called elsewhere (e.g. by an import side-effect).
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        force=True,
    )
    for handler in logging.root.handlers:
        handler.setFormatter(CredentialRedactingFormatter(
            "%(asctime)s [%(name)s] %(levelname)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S",
        ))
    redact_server_loggers()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    if not HAS_STRUCTLOG:
        return

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            add_correlation_id,
            structlog.dev.ConsoleRenderer() if logging.root.level <= logging.DEBUG else structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
    )
