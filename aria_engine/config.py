"""Engine configuration — all settings from environment + models.yaml."""

import logging
import os
from typing import Any, ClassVar
from pathlib import Path

from aria_engine.env import env
from aria_engine.limits import LIMITS, EngineLimits

try:
    from pydantic_settings import BaseSettings
    from pydantic import field_validator, Field
    HAS_PYDANTIC = True
except ImportError:
    HAS_PYDANTIC = False
    logging.getLogger("aria.engine.config").warning(
        "pydantic-settings not installed — EngineConfig running without validation "
        "(env-var dict fallback active, no type checking or range guards). "
        "Fix: pip install 'pydantic-settings>=2.0'"
    )

# The value of an agent's fallback model that says: no other model speaks for it, it waits.
NO_STAND_IN = "none"
# And the value that says: only a model at home speaks for it, never one in the cloud.
AT_HOME = "home"


def _resolve_default_model() -> str:
    """Resolve default model from models.yaml (avoids hardcoded name)."""
    try:
        from aria_models.loader import get_primary_model
        return get_primary_model()
    except Exception:
        return ""


if HAS_PYDANTIC:
    class EngineConfig(BaseSettings):
        """Runtime configuration for Aria Engine (validated via Pydantic)."""

        model_config = {"env_prefix": "", "extra": "ignore", "hide_input_in_errors": True}

        # Limits (S-257): one group, the same in every process; see aria_engine/limits.py
        limits: ClassVar[EngineLimits] = LIMITS

        # Database
        database_url: str = Field(
            default="postgresql://admin:admin@localhost:5432/aria_warehouse",
            alias="DATABASE_URL",
        )

        # LLM
        litellm_base_url: str = Field(
            default="http://litellm:4000/v1",
            alias="LITELLM_BASE_URL",
        )
        litellm_master_key: str = Field(default="", alias="LITELLM_MASTER_KEY")
        default_model: str = Field(default_factory=_resolve_default_model)
        default_temperature: float = 0.7
        default_max_tokens: int = 4096
        creator_name: str = Field(default="Najia", alias="ARIA_CREATOR_NAME")
        operator_name: str = Field(default="Najia", alias="ARIA_OPERATOR_NAME")

        # Agent pool
        max_concurrent_agents: int = LIMITS.max_concurrent_agents
        agent_context_limit: int = 50

        # Scheduler
        scheduler_enabled: bool = True
        heartbeat_interval_seconds: int = 3600

        # Paths
        models_yaml_path: str = str(
            Path(__file__).parent.parent / "aria_models" / "models.yaml"
        )
        soul_path: str = str(
            Path(__file__).parent.parent / "aria_mind" / "soul"
        )
        memories_path: str = Field(
            default=str(Path(__file__).parent.parent / "aria_memories"),
            alias="ARIA_MEMORIES_PATH",
        )
        # Instance directory (U-4): the folder of this installation, outside the product files and
        # outside what the agent writes. Empty: none. Its mind/<FILE>.md takes the place of the
        # mind file of that name in every prompt (aria_engine/prompts.py).
        instance_path: str = Field(default="", alias="ARIA_INSTANCE_PATH")
        # Operator notice (S-277): the file only the operator writes, how many of its characters
        # close a scheduled prompt (0 = none), and the artifact folder that receives an answer.
        operator_notice_path: str = Field(
            default=str(Path(__file__).parent.parent / "aria_mind" / "operator" / "NOTICE.md"),
            alias="ARIA_OPERATOR_NOTICE_PATH",
        )
        operator_notice_head_chars: int = Field(
            default=4000,
            alias="ARIA_OPERATOR_NOTICE_HEAD_CHARS",
        )
        operator_notice_answer_dir: str = Field(
            default="memory/operator_notice_answers",
            alias="ARIA_OPERATOR_NOTICE_ANSWER_DIR",
        )
        # Deferred loading (S-271, aria_engine/deferred.py): off, home or always. The days of an agent's
        # own calls that decide which tools a request carries, and the words that keep a reference
        # section of a mind file in the prompt.
        deferred_loading: str = Field(default="home", alias="ARIA_DEFERRED_LOADING")
        deferred_window_days: int = Field(default=7, alias="ARIA_DEFERRED_WINDOW_DAYS")
        deferred_min_calls: int = Field(default=50, alias="ARIA_DEFERRED_MIN_CALLS")
        always_loaded_tools: str = Field(
            default="input_guard,skill_guide,api_client__find_endpoint,api_client__call_endpoint,agent_manager__who_can,agent_manager__start_background_delegation",
            alias="ARIA_ALWAYS_LOADED_TOOLS",
        )
        always_loaded_words: str = Field(
            default="rule,operator,consent,instructions,trust",
            alias="ARIA_ALWAYS_LOADED_WORDS",
        )

        # WebSocket
        ws_ping_interval: int = 30
        ws_ping_timeout: int = 10
        streaming_promised_action_repair: bool = Field(
            default=True,
            alias="STREAMING_PROMISED_ACTION_REPAIR",
        )

        # Database pool
        db_pool_size: int = Field(default=10, alias="DB_POOL_SIZE")
        db_max_overflow: int = Field(default=20, alias="DB_MAX_OVERFLOW")

        # Debug
        debug: bool = False

        @field_validator("database_url")
        @classmethod
        def validate_database_url(cls, v: str) -> str:
            if "admin:admin" in v and env("ARIA_ENV") == "production":
                raise ValueError("Default database credentials detected in production!")
            if not v.startswith(("postgresql://", "postgresql+asyncpg://", "postgresql+psycopg://", "sqlite://")):
                raise ValueError("Invalid database URL scheme")
            return v

        @field_validator("default_temperature")
        @classmethod
        def validate_temperature(cls, v: float) -> float:
            if not 0.0 <= v <= 2.0:
                raise ValueError(f"Temperature must be 0.0-2.0, got {v}")
            return v

        @field_validator("default_max_tokens")
        @classmethod
        def validate_max_tokens(cls, v: int) -> int:
            if v < 1 or v > 200000:
                raise ValueError(f"max_tokens must be 1-200000, got {v}")
            return v

        @field_validator("max_concurrent_agents")
        @classmethod
        def validate_max_agents(cls, v: int) -> int:
            if v < 1 or v > 50:
                raise ValueError(f"max_concurrent_agents must be 1-50, got {v}")
            return v

        @classmethod
        def from_env(cls) -> "EngineConfig":
            """Create config from environment variables."""
            return cls()

else:
    # Fallback: plain dataclass if pydantic-settings not installed
    from dataclasses import dataclass, field

    @dataclass
    class EngineConfig:  # type: ignore[no-redef]
        """Runtime configuration for Aria Engine (unvalidated fallback)."""

        limits: ClassVar[EngineLimits] = LIMITS

        # Database
        database_url: str = field(default_factory=lambda: os.environ.get(
            "DATABASE_URL", "postgresql://admin:admin@localhost:5432/aria_warehouse"
        ))

        # LLM
        litellm_base_url: str = field(default_factory=lambda: os.environ.get(
            "LITELLM_BASE_URL", "http://litellm:4000/v1"
        ))
        litellm_master_key: str = field(default_factory=lambda: os.environ.get(
            "LITELLM_MASTER_KEY", ""
        ))
        default_model: str = field(default_factory=_resolve_default_model)
        default_temperature: float = 0.7
        default_max_tokens: int = 4096
        creator_name: str = field(default_factory=lambda: os.environ.get("ARIA_CREATOR_NAME", "Najia"))
        operator_name: str = field(default_factory=lambda: os.environ.get("ARIA_OPERATOR_NAME", os.environ.get("ARIA_CREATOR_NAME", "Najia")))

        # Agent pool
        max_concurrent_agents: int = LIMITS.max_concurrent_agents
        agent_context_limit: int = 50

        # Scheduler
        scheduler_enabled: bool = True
        heartbeat_interval_seconds: int = 3600

        # Paths
        models_yaml_path: str = field(default_factory=lambda: str(
            Path(__file__).parent.parent / "aria_models" / "models.yaml"
        ))
        soul_path: str = field(default_factory=lambda: str(
            Path(__file__).parent.parent / "aria_mind" / "soul"
        ))
        memories_path: str = field(default_factory=lambda: os.environ.get(
            "ARIA_MEMORIES_PATH", str(Path(__file__).parent.parent / "aria_memories")
        ))
        # Instance directory (U-4): see the validated class above.
        instance_path: str = field(default_factory=lambda: os.environ.get("ARIA_INSTANCE_PATH", ""))
        # Operator notice (S-277): see the validated class above.
        operator_notice_path: str = field(default_factory=lambda: os.environ.get(
            "ARIA_OPERATOR_NOTICE_PATH",
            str(Path(__file__).parent.parent / "aria_mind" / "operator" / "NOTICE.md"),
        ))
        operator_notice_head_chars: int = field(default_factory=lambda: int(os.environ.get(
            "ARIA_OPERATOR_NOTICE_HEAD_CHARS", "4000"
        )))
        operator_notice_answer_dir: str = field(default_factory=lambda: os.environ.get(
            "ARIA_OPERATOR_NOTICE_ANSWER_DIR", "memory/operator_notice_answers"
        ))
        # Deferred loading (S-271): see the validated class above.
        deferred_loading: str = field(default_factory=lambda: os.environ.get("ARIA_DEFERRED_LOADING", "home"))
        deferred_min_calls: int = field(default_factory=lambda: int(os.environ.get("ARIA_DEFERRED_MIN_CALLS", "50")))
        always_loaded_tools: str = field(default_factory=lambda: os.environ.get(
            "ARIA_ALWAYS_LOADED_TOOLS", "input_guard,skill_guide,api_client__find_endpoint,api_client__call_endpoint,agent_manager__who_can,agent_manager__start_background_delegation"
        ))
        deferred_window_days: int = field(default_factory=lambda: int(os.environ.get(
            "ARIA_DEFERRED_WINDOW_DAYS", "7"
        )))
        always_loaded_words: str = field(default_factory=lambda: os.environ.get(
            "ARIA_ALWAYS_LOADED_WORDS", "rule,operator,consent,instructions,trust"
        ))

        # WebSocket
        ws_ping_interval: int = 30
        ws_ping_timeout: int = 10
        streaming_promised_action_repair: bool = field(default_factory=lambda: os.environ.get(
            "STREAMING_PROMISED_ACTION_REPAIR", "true"
        ).lower() in ("true", "1", "yes"))

        # Database pool
        db_pool_size: int = field(default_factory=lambda: int(os.environ.get(
            "DB_POOL_SIZE", "10"
        )))
        db_max_overflow: int = field(default_factory=lambda: int(os.environ.get(
            "DB_MAX_OVERFLOW", "20"
        )))

        # Debug
        debug: bool = field(default_factory=lambda: os.environ.get(
            "ENGINE_DEBUG", "false"
        ).lower() in ("true", "1", "yes"))

        @classmethod
        def from_env(cls) -> "EngineConfig":
            """Create config from environment variables."""
            return cls()
