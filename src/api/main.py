"""
Aria Brain — FastAPI Application Factory (v3.0)

Modular API with:
  • SQLAlchemy 2.0 async ORM + psycopg 3 driver
  • Sub-routers for every domain
  • Strawberry GraphQL on /graphql
  • Prometheus instrumentation
"""

import logging
import os
import asyncio
import time as _time
import traceback
import uuid as _uuid
import sys
import shutil
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from prometheus_fastapi_instrumentator import Instrumentator

# S-103: Authentication dependencies
from fastapi import Depends
try:
    from .auth import require_api_key, require_admin_key
    from .operator_log import log_admin_action, log_operator_action
except ImportError:
    from auth import require_api_key, require_admin_key
    from operator_log import log_admin_action, log_operator_action

# Import-path compatibility for mixed absolute/relative imports across src/api.
_API_DIR = str(Path(__file__).resolve().parent)
if _API_DIR not in sys.path:
    sys.path.insert(0, _API_DIR)

if os.name == "nt":
    try:
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    except Exception as e:
        logging.debug("Could not set WindowsSelectorEventLoopPolicy: %s", e)

try:
    from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
    HAS_PROMETHEUS = True
except ImportError:
    HAS_PROMETHEUS = False

try:
    from .config import API_VERSION, SKILL_BACKFILL_ON_STARTUP
    from .db import async_engine, ensure_schema
    from .startup_skill_backfill import run_skill_invocation_backfill
except ImportError:
    from config import API_VERSION, SKILL_BACKFILL_ON_STARTUP
    from db import async_engine, ensure_schema
    from startup_skill_backfill import run_skill_invocation_backfill

try:
    from aria_mind.logging_config import configure_logging
    configure_logging()
except Exception:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
    )

_logger = logging.getLogger("aria.api")


def _ensure_runtime_heartbeat_artifact() -> None:
    """Keep the copies of HEARTBEAT.md that her jobs read equal to the one of this version.

    The guide is the operator's (`artifacts.protected`): she reads it and cannot write it. A copy that was made once
    and never again told her for days that she could not pause a job, after she could. The older text stays beside it.
    """
    src_candidates = [
        Path(_source).expanduser() if (_source := os.getenv("HEARTBEAT_SOURCE_PATH")) else None,
        Path("/aria_mind/HEARTBEAT.md"),
        Path("/app/HEARTBEAT.md"),
        Path(__file__).resolve().parent.parent.parent / "aria_mind" / "HEARTBEAT.md",
    ]
    dst_candidates = [
        Path("/aria_memories/HEARTBEAT.md"),
        Path(__file__).resolve().parent.parent.parent / "aria_memories" / "HEARTBEAT.md",
    ]

    source = next((p for p in src_candidates if p and p.exists() and p.is_file()), None)
    if source is None:
        _logger.warning("HEARTBEAT seed skipped: no source HEARTBEAT.md found")
        return

    text = source.read_text(encoding="utf-8")
    try:
        from aria_engine.config import EngineConfig
        from aria_engine.prompts import PromptAssembler

        text = PromptAssembler(EngineConfig())._load_soul_file("HEARTBEAT.md") or text  # with the owner's name, or the instance's own file
    except Exception as exc:
        _logger.warning("HEARTBEAT copied as it is written: %s", exc)
    root = next((p for p in dst_candidates if p.parent.exists()), dst_candidates[-1])
    root.parent.mkdir(parents=True, exist_ok=True)
    second = root.parent / "memory" / root.name  # read first when it is there
    for copy in (root, *([second] if second.is_file() else [])):
        held = copy.read_text(encoding="utf-8", errors="replace") if copy.is_file() else None
        if held == text:
            continue
        if held is not None:
            copy.with_name(f"{copy.name}.before.bak").write_text(held, encoding="utf-8")
        copy.write_text(text, encoding="utf-8")
        _logger.info("HEARTBEAT copy written: %s", copy)


# ── Lifespan ─────────────────────────────────────────────────────────────────

async def _start_background_delegation(chat_engine, prompt_assembler):
    from routers import engine_chat

    engine_chat._BACKGROUND_DELEGATION_ENABLED = False
    if os.getenv("ARIA_BACKGROUND_DELEGATION_ENABLED", "true").strip().lower() != "true":
        return None
    worker = None
    try:
        from background_delegation import BackgroundDelegationWorker

        worker = BackgroundDelegationWorker(chat_engine, prompt_assembler)
        await worker.start()
    except (Exception, asyncio.CancelledError) as exc:
        if worker is not None:
            try:
                await worker.stop()
            except Exception:
                _logger.exception("Could not stop background delegation after startup failure")
        if isinstance(exc, asyncio.CancelledError):
            raise
        print(f"⚠️ Background delegation unavailable: {type(exc).__name__}")
        return None
    engine_chat._BACKGROUND_DELEGATION_ENABLED = True
    return worker


async def _stop_background_delegation(worker):
    from routers import engine_chat

    engine_chat._BACKGROUND_DELEGATION_ENABLED = False
    if worker is not None:
        await worker.stop()


@asynccontextmanager
async def lifespan(app: FastAPI):
    print(f"🧠 Aria Brain API v{API_VERSION} starting up…")
    from routers import engine_chat as _engine_chat
    _engine_chat._BACKGROUND_DELEGATION_ENABLED = False
    background_delegation_worker = None
    background_delegation_engine = None
    try:
        await ensure_schema()
        print("✅ Database schema ensured (SQLAlchemy 2 + psycopg3)")
    except Exception as e:
        print(f"⚠️  Database init failed: {e}")
        _logger.error("Schema bootstrap did not complete: %s", e)

    # S-220: the key that signs the caller identity, from the row the schema steps made.
    from aria_engine.turn_signing import load_signing_key
    from sqlalchemy.ext.asyncio import AsyncSession
    await load_signing_key(lambda: AsyncSession(async_engine, expire_on_commit=False))

    # ── Phase 1: Seed DB tables (models + agents) BEFORE engine pool loads ──
    # Models must be in DB before LLM gateway resolves them.
    # Agents must be in DB before AgentPool.load_agents() reads them.

    # Seed LLM models from models.yaml → llm_models DB table
    try:
        try:
            from .models_sync import sync_models_from_yaml
        except ImportError:
            from models_sync import sync_models_from_yaml
        try:
            from .db import AsyncSessionLocal as _SeedSessionLocal
        except ImportError:
            from db import AsyncSessionLocal as _SeedSessionLocal
        seed_stats = await sync_models_from_yaml(_SeedSessionLocal)
        print(
            f"✅ Models synced to DB: {seed_stats['inserted']} new, "
            f"{seed_stats['updated']} updated, {seed_stats.get('deleted', 0)} removed "
            f"({seed_stats['total']} total)"
        )
    except Exception as e:
        print(f"⚠️  Models DB sync failed (non-fatal): {e}")

    # What the owner changed on the Models page, before anything asks which model is the primary.
    from aria_engine import catalog_overlay
    await catalog_overlay.refresh(async_engine)
    catalog_tasks = [asyncio.create_task(catalog_overlay.keep_fresh(async_engine, routes=True))]

    # Auto-sync agents from AGENTS.md → agent_state DB table
    try:
        try:
            from .agents_sync import sync_agents_from_markdown
        except ImportError:
            from agents_sync import sync_agents_from_markdown
        try:
            from .db import AsyncSessionLocal as _AgentSessionLocal
        except ImportError:
            from db import AsyncSessionLocal as _AgentSessionLocal
        agent_stats = await sync_agents_from_markdown(_AgentSessionLocal)
        if personas := await seed_when_empty(_AgentSessionLocal):
            print(f"✅ Personas of a new installation: {personas}")
        import agents_sync
        async with _AgentSessionLocal() as _db:
            await agents_sync.load_added(_db)
        print(f"✅ Agents synced to DB: {agent_stats.get('inserted', 0)} new, {agent_stats.get('updated', 0)} updated ({agent_stats.get('total', 0)} total)")
    except Exception as e:
        print(f"⚠️  Agents DB sync failed (non-fatal): {e}")

    # S-54: Auto-sync cron jobs from YAML → DB
    try:
        try:
            from .cron_sync import sync_cron_jobs_from_yaml
        except ImportError:
            from cron_sync import sync_cron_jobs_from_yaml
        cron_summary = await sync_cron_jobs_from_yaml()
        print(f"✅ Cron jobs synced: {cron_summary}")
    except Exception as e:
        print(f"⚠️  Cron job sync failed (non-fatal): {e}")

    # The optional parts the installer or the owner switched: after the agents and jobs are in the database,
    # before the pool loads them and each agent gets its skills.
    try:
        from db import AsyncSessionLocal as _ModuleSessionLocal
        import installed_modules
        parts = await installed_modules.apply_at_start(_ModuleSessionLocal)
        print(f"✅ Optional parts on: {', '.join(name for name, on in parts.items() if on) or 'none'}")
    except Exception as e:
        print(f"⚠️  Optional parts not applied (non-fatal): {e}")
    # ── Phase 2: Initialize Aria Engine (chat, streaming, agents) ─────────
    # S-52/S-53: Now that DB is seeded, engine pool will find all agents.
    _rt_pool = None  # Keep reference for reload on POST /agents/db/sync
    try:
        from aria_engine.config import EngineConfig
        from aria_engine.llm_gateway import LLMGateway
        from aria_engine.tool_registry import ToolRegistry
        from aria_engine.chat_engine import ChatEngine
        from aria_engine.streaming import StreamManager
        from aria_engine.context_manager import ContextManager
        from aria_engine.prompts import PromptAssembler
        try:
            from .db import AsyncSessionLocal
        except ImportError:
            from db import AsyncSessionLocal

        engine_cfg = EngineConfig()
        catalog_overlay.follow(engine_cfg)
        gateway = LLMGateway(engine_cfg)
        # Restore persistent CB state from DB (non-fatal if DB unavailable)
        try:
            await gateway.initialize(async_engine)
            print("\u2705 LLM circuit breaker restored from DB")
        except Exception as _ge:
            print(f"\u26a0\ufe0f  LLM CB restore failed (non-fatal): {_ge}")
        configure_allowance(gateway)  # GET /engine/allowance reads this gateway's allowance (S-147)
        tool_registry = app.state.tool_registry = ToolRegistry()
        # Auto-discover tools from aria_skills/*/skill.json manifests
        try:
            tool_count = tool_registry.discover_from_manifests()
            print(f"\u2705 Tool registry: {tool_count} tools discovered from skill manifests")
        except Exception as te:
            import traceback
            print(f"\u26a0\ufe0f  Tool manifest discovery failed (non-fatal): {te}")
            traceback.print_exc()
        # Auto-wire: compute agent → skills from manifest metadata and persist
        try:
            try:
                from .config import SKILL_AUTO_WIRE
            except ImportError:
                from config import SKILL_AUTO_WIRE
            if SKILL_AUTO_WIRE:
                from db import AsyncSessionLocal as _WireSessionLocal
                from installed_modules import wire_agent_skills

                wired, mapped = await wire_agent_skills(tool_registry, _WireSessionLocal)
                print(f"\u2705 Skill auto-wire: {wired} agents updated, {mapped} agents mapped")
        except Exception as _aw:
            import traceback
            print(f"🔴 Skill auto-wire FAILED — agents will only have input_guard tools: {_aw}")
            traceback.print_exc()
        # Session protection: prompt-injection guard + persistent rate-limit windows
        try:
            from aria_engine.session_protection import SessionProtection
            protector = SessionProtection(async_engine)
            await protector.load_windows()
            print("\u2705 Session protection loaded (injection patterns + rate-limit windows)")
        except Exception as _pe:
            print(f"\u26a0\ufe0f  Session protection init failed (non-fatal): {_pe}")
            protector = None
        chat_engine = ChatEngine(engine_cfg, gateway, tool_registry, AsyncSessionLocal, session_protection=protector)
        stream_manager = StreamManager(engine_cfg, gateway, tool_registry, AsyncSessionLocal)
        context_manager = ContextManager(engine_cfg)
        prompt_assembler = PromptAssembler(engine_cfg)

        configure_engine(
            config=engine_cfg,
            chat_engine=chat_engine,
            stream_manager=stream_manager,
            context_manager=context_manager,
            prompt_assembler=prompt_assembler,
        )
        # Initialize Roundtable + Swarm engines (multi-agent discussions)
        try:
            from aria_engine.roundtable import Roundtable
            from aria_engine.agent_pool import AgentPool
            from aria_engine.routing import EngineRouter
            from aria_engine.swarm import SwarmOrchestrator

            _rt_pool = AgentPool(engine_cfg, async_engine, llm_gateway=gateway)
            await _rt_pool.load_agents()
            _rt_router = EngineRouter(async_engine)
            _n_patterns = await _rt_router.initialize_patterns()
            print(f"✅ Routing patterns: {_n_patterns} focus profiles loaded from DB")
            _roundtable = Roundtable(async_engine, _rt_pool, _rt_router)
            _swarm = SwarmOrchestrator(async_engine, _rt_pool, _rt_router)
            configure_roundtable(_roundtable, async_engine)
            configure_swarm(_swarm)
            print("✅ Roundtable + Swarm engines initialized")

            # Inject orchestrators into ChatEngine for /roundtable & /swarm commands
            chat_engine.set_roundtable(_roundtable)
            chat_engine.set_swarm(_swarm)
            chat_engine.set_escalation_router(_rt_router)
            print("✅ Slash commands wired (chat → roundtable/swarm)")
        except Exception as rte:
            print(f"⚠️  Roundtable/Swarm init failed (non-fatal): {rte}")

        background_delegation_engine = (chat_engine, prompt_assembler)

        print("✅ Aria Engine initialized (chat + streaming + agents + roundtable + swarm)")
    except Exception as e:
        print(f"⚠️  Engine init failed (chat will be degraded): {e}")

    # Store pool reference so /agents/db/sync can reload it
    app.state.agent_pool = _rt_pool
    share_pool(_rt_pool)

    # S4-07: Auto-sync skill graph on startup
    try:
        try:
            from .graph_sync import sync_skill_graph
        except ImportError:
            from graph_sync import sync_skill_graph
        stats = await sync_skill_graph()
        print(f"✅ Skill graph synced: {stats['entities']} entities, {stats['relations']} relations")
    except Exception as e:
        print(f"⚠️  Skill graph sync failed (non-fatal): {e}")

    # Ensure runtime HEARTBEAT artifact exists (fresh clone safe)
    try:
        _ensure_runtime_heartbeat_artifact()
        print("✅ HEARTBEAT runtime artifact ensured")
    except Exception as e:
        print(f"⚠️  HEARTBEAT artifact ensure failed (non-fatal): {e}")

    # Auto-heal skill telemetry gaps on startup (idempotent, toggleable).
    if SKILL_BACKFILL_ON_STARTUP:
        try:
            summary = await run_skill_invocation_backfill()
            print(
                "✅ Skill invocation backfill complete: "
                f"{summary['total']} inserted "
                f"(sessions={summary['agent_sessions']}, "
                f"model_usage={summary['model_usage']}, "
                f"activity_log={summary['activity_log']})"
            )
        except Exception as e:
            print(f"⚠️  Skill invocation backfill failed (non-fatal): {e}")
    else:
        print("ℹ️  Skill invocation backfill skipped (SKILL_BACKFILL_ON_STARTUP=false)")

    # S-AUTO: Background sentiment auto-scorer (zero LLM tokens)
    try:
        from .sentiment_autoscorer import run_autoscorer_loop
    except ImportError:
        from sentiment_autoscorer import run_autoscorer_loop
    scorer_task = asyncio.create_task(run_autoscorer_loop())
    print("🎯 Sentiment auto-scorer background task launched")

    # S-67: Background session auto-cleanup (every 6 hours)
    async def _session_cleanup_loop():
        """Prune stale sessions (>30 days) every 6 hours."""
        from aria_engine.session_manager import NativeSessionManager
        from aria_models.workspace import retention
        policy = (retention().get("sessions") or {})
        stale_days = int(policy.get("interactive_days", 30))
        interval = int(policy.get("stale_interval_seconds", 21600))
        mgr = NativeSessionManager(async_engine)
        while True:
            try:
                await asyncio.sleep(interval)
                result = await mgr.prune_old_sessions(days=stale_days, dry_run=False)
                if result["pruned_count"] > 0:
                    _logger.info(
                        "Session cleanup: pruned %d sessions (%d messages)",
                        result["pruned_count"], result["message_count"],
                    )
            except asyncio.CancelledError:
                break
            except Exception as exc:
                _logger.warning("Session cleanup error: %s", exc)

    # Ghost session purge: delete 0-message sessions older than 60 min every 10 min
    # RT-01 decision: 1 hour TTL (15 min was too aggressive for slow typers)
    async def _ghost_purge_loop():
        """Delete ghost sessions (message_count=0, >60 min old) every 10 minutes."""
        from aria_engine.session_manager import NativeSessionManager
        from aria_models.workspace import retention
        policy = (retention().get("sessions") or {})
        ghost_minutes = int(policy.get("ghost_minutes", 60))
        interval = int(policy.get("ghost_interval_seconds", 600))
        mgr = NativeSessionManager(async_engine)
        while True:
            try:
                await asyncio.sleep(interval)
                deleted = await mgr.delete_ghost_sessions(older_than_minutes=ghost_minutes)
                if deleted:
                    _logger.info("Ghost purge: removed %d empty sessions", deleted)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                _logger.warning("Ghost purge error: %s", exc)

    # Cron session purge: delete cron/swarm sessions older than 1 day (every 1 hour)
    # RT-02/05: 1-day TTL keeps only today's cron sessions; runs hourly to bound accumulation
    async def _cron_session_cleanup_loop():
        """Prune cron/swarm/subagent sessions older than 1 day every hour.

        The same hour ends the private sessions nobody ended (S-176): their messages are deleted.
        """
        from aria_engine.session_manager import NativeSessionManager
        from config import PRIVATE_SESSION_IDLE_HOURS
        from aria_models.workspace import retention
        policy = (retention().get("sessions") or {})
        cron_days = int(policy.get("cron_days", 1))
        swarm_days = int(policy.get("swarm_days", 1))
        kinds = (("cron", cron_days), ("swarm", swarm_days), ("scoped", int(policy.get("scoped_days", 1))),
                 ("roundtable", int(policy.get("roundtable_days", 1))))
        subagent_hours = int(policy.get("subagent_hours", 1))
        interval = int(policy.get("cron_interval_seconds", 3600))
        from db.models import KnowledgeQueryLog
        from sqlalchemy import delete, func
        mgr = NativeSessionManager(async_engine)
        # Run once immediately on startup to clear any existing backlog
        try:
            for stype, days in (*kinds, ("subagent", subagent_hours // 24 or 1)):
                result = await mgr.prune_sessions_by_type(stype, days=days, dry_run=False)
                if result["pruned_count"] > 0:
                    _logger.info(
                        "Cron startup cleanup: pruned %d '%s' sessions",
                        result["pruned_count"], stype,
                    )
            from aria_engine.auto_session import AutoSessionManager
            auto = AutoSessionManager(async_engine, mgr)
            closed = await auto.close_stale_subagent_sessions(stale_hours=subagent_hours)
            if closed["closed_count"] > 0:
                _logger.info("Sub-agent stale cleanup: closed %d sessions", closed["closed_count"])
            await mgr.end_idle_private_sessions(PRIVATE_SESSION_IDLE_HOURS)
        except Exception as exc:
            _logger.warning("Cron startup cleanup error: %s", exc)
        while True:
            try:
                await asyncio.sleep(interval)
                for stype, days in (*kinds, ("subagent", subagent_hours // 24 or 1)):
                    result = await mgr.prune_sessions_by_type(stype, days=days, dry_run=False)
                    if result["pruned_count"] > 0:
                        _logger.info(
                            "Cron cleanup: pruned %d '%s' sessions",
                            result["pruned_count"], stype,
                        )
                from aria_engine.auto_session import AutoSessionManager
                closed = await AutoSessionManager(async_engine, mgr).close_stale_subagent_sessions(
                    stale_hours=subagent_hours
                )
                if closed["closed_count"] > 0:
                    _logger.info("Sub-agent stale cleanup: closed %d sessions", closed["closed_count"])
                await mgr.end_idle_private_sessions(PRIVATE_SESSION_IDLE_HOURS)
                # What was searched for is kept for a time, not for ever.
                query_days = int((retention().get("knowledge_query_log") or {}).get("days", 90))
                async with async_engine.begin() as conn:
                    await conn.execute(delete(KnowledgeQueryLog).where(
                        KnowledgeQueryLog.created_at < func.now() - func.make_interval(0, 0, 0, query_days)))
            except asyncio.CancelledError:
                break
            except Exception as exc:
                _logger.warning("Cron session cleanup error: %s", exc)
            # Machine files of aria_memories/ past their time (retention.files of the catalog).
            try:
                import workspace_retention
                from db import AsyncSessionLocal as _file_sessions
                await workspace_retention.run(_file_sessions, act=True)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                _logger.warning("Workspace clean-up error: %s", exc)

    cleanup_task = asyncio.create_task(_session_cleanup_loop())
    ghost_task = asyncio.create_task(_ghost_purge_loop())
    cron_cleanup_task = asyncio.create_task(_cron_session_cleanup_loop())
    from aria_engine.chat_attachments import sweep_loop as attachment_sweep_loop
    from db import AsyncSessionLocal as _attachment_sessions
    attachment_cleanup_task = asyncio.create_task(attachment_sweep_loop(_attachment_sessions))
    print("🧹 Session auto-cleanup launched (every 6h, >30d) + ghost purge (every 10m, 0-msg >60m) + cron TTL (every 1h, >1d, runs on startup)")

    # S-158: working-memory rows past their TTL are exported, then removed. Never at start-up:
    # the first run is one period after this start (WORKING_MEMORY_CLEANUP_INTERVAL_SECONDS).
    from aria_models.workspace import retention
    wm_interval = int(
        (retention().get("memories") or {}).get(
            "working_memory_prune_interval_seconds",
            3600,
        )
    )
    wm_cleanup_task = asyncio.create_task(working_memory_cleanup_loop(wm_interval))
    if wm_interval:
        print("🧹 Working-memory clean-up launched (export, then delete; first run one period after start)")
    else:
        print("🧹 Automatic working-memory clean-up is disabled")

    # DA-9: one data-health row a day (rows per store, retrieval canary). Never at start-up: the
    # first look is one period after this start (DATA_HEALTH_INTERVAL_SECONDS).
    data_health_task = asyncio.create_task(data_health_loop())
    print("🩺 Data-health row launched (one row a day; first look one period after start)")

    # S-181a: GET /goals/board no longer stores the board columns when it is read; this task does,
    # on its period (GOAL_BOARD_SETTLE_INTERVAL_SECONDS), and only the rows whose value changes.
    board_settle_task = asyncio.create_task(goal_board_settle_loop())

    # S-245: the process watches the memory of its container (API_MEMORY_GUARD: off | report | exit).
    memory_guard_task = asyncio.create_task(memory_guard.guard_loop())

    # 16-R: the rows of the request log leave their queue here, in batches, on a session of the writer's own.
    def _request_log_sessions():
        return AsyncSession(async_engine, expire_on_commit=False)
    request_log_task = request_log.start(_request_log_sessions)

    # S-15K: the memory-cache counters of this process are kept on a timer, only when they moved.
    cache_snapshot_task = asyncio.create_task(memory_cache_snapshot_loop())
    print("🧹 Goals-board settling launched (first run one period after start)")

    # A turn that nobody runs any more (the process was stopped, a closing write failed) is closed:
    # until then its session refuses every message. The first pass is at once, for the last stop.
    async def _abandoned_turns_loop():
        from aria_engine.durable_turns import settle_abandoned_turns

        # The turns run in this process; with more than one, a session of another one is left alone while it changes.
        quiet = 0 if os.getenv("API_WORKERS", "1").strip() in ("", "1") else 1800
        while True:
            try:
                if closed := await settle_abandoned_turns(AsyncSessionLocal, quiet_seconds=quiet):
                    _logger.warning("Closed %d interrupted turns; their sessions take messages again", closed)
            except Exception as exc:
                _logger.warning("Interrupted turns not closed at this pass: %s", type(exc).__name__)
            await asyncio.sleep(30)
    abandoned_turns_task = asyncio.create_task(_abandoned_turns_loop())

    try:
        if background_delegation_engine is not None:
            background_delegation_worker = await _start_background_delegation(*background_delegation_engine)
        yield
    finally:
        data_health_task.cancel()  # DA-9: it holds nothing to finish
        memory_guard_task.cancel()  # S-245: it holds nothing to finish
        cache_snapshot_task.cancel()  # S-15K: the counters are written once more below
        abandoned_turns_task.cancel()  # what it leaves is closed at the next start

        # Graceful shutdown
        stop_error = None
        try:
            await _stop_background_delegation(background_delegation_worker)
        except Exception as exc:
            _logger.exception("Could not stop background delegation")
            stop_error = exc
        for task in (*catalog_tasks, scorer_task, cleanup_task, ghost_task, cron_cleanup_task, attachment_cleanup_task,
                     wm_cleanup_task, board_settle_task):
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        print("🛑 Background tasks stopped (auto-scorer + session-cleanup + ghost-purge + cron-cleanup + working-memory clean-up + goals-board settling)")

        # The pages she left open in the browser are closed.
        try:
            if registry := getattr(app.state, "tool_registry", None):
                await registry.close()
        except Exception as exc:
            _logger.warning("Skills not closed at shutdown: %s", type(exc).__name__)

        # 16-R: the writer stops and what is still queued is written, before the engine goes.
        await request_log.stop(request_log_task, _request_log_sessions)

        # S-181a: the memory-cache counters live in this process. They are kept here, a last time, for
        # the dashboard of the next start; GET /memory-cache/analytics no longer writes them.
        try:
            await persist_memory_cache_snapshot()
        except Exception as exc:
            _logger.warning("Memory-cache snapshot at shutdown not written: %s", type(exc).__name__)

        await async_engine.dispose()
        print("🔌 Database engine disposed")
        if stop_error is not None:
            raise stop_error


# ── Application ──────────────────────────────────────────────────────────────

app = FastAPI(
    title="Aria Brain API",
    description=(
        "## Aria Blue Data API v3\n\n"
        "Canonical data API for the Aria AI assistant ecosystem.\n\n"
        "### Stack\n"
        "- **ORM**: SQLAlchemy 2.0 async\n"
        "- **Driver**: psycopg 3\n"
        "- **GraphQL**: Strawberry (at `/graphql`)\n\n"
        "### Domains\n"
        "Activities · Thoughts · Memories · Goals · Sessions · Model Usage · "
        "LiteLLM · Providers · Security · Knowledge Graph · Social · "
        "Records · Admin"
    ),
    version=API_VERSION,
    lifespan=lifespan,
    root_path="/api",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

# ── Middleware ────────────────────────────────────────────────────────────────

_web_port = os.getenv("WEB_INTERNAL_PORT", "5000")
_CORS_ORIGINS = os.getenv(
    "CORS_ALLOWED_ORIGINS",
    f"http://localhost:{_web_port},http://aria-web:{_web_port}",
).split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-Request-ID", "X-API-Key", "X-Operator-Key"],
)

# Security middleware — rate limiting, injection scanning, security headers
from security_middleware import SecurityMiddleware, RateLimiter

app.add_middleware(
    SecurityMiddleware,
    rate_limiter=RateLimiter(
        requests_per_minute=300,
        requests_per_hour=5000,
        burst_limit=50,
    ),
    max_body_size=2_000_000,
)

Instrumentator().instrument(app).expose(app)

import access_log

# 16-R: one row per request, queued when the response ends and written outside the request.
import request_log

request_log.listen()
app.add_middleware(request_log.RequestLogMiddleware)


# ── Global Exception Handlers (S6-07) ────────────────────────────────────────
# Catch SQLAlchemy errors globally so missing tables return clean 503 JSON
# instead of crashing the connection (server disconnect).

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Catch-all for unhandled exceptions — return 500 JSON instead of disconnect."""
    exc_type = type(exc).__name__
    exc_module = type(exc).__module__ or ""

    # SQLAlchemy ProgrammingError (missing table, bad column, etc.)
    if "ProgrammingError" in exc_type or "UndefinedTableError" in exc_type:
        _logger.error("Database schema error on %s %s: %s",
                       request.method, request.url.path, exc)
        return JSONResponse(
            status_code=503,
            content={
                "error": "Database table not available",
                "detail": str(exc).split("\n")[0][:200],
                "path": request.url.path,
                "hint": "Run ensure_schema() or check pgvector extension",
            },
        )

    # SQLAlchemy OperationalError (connection issues, etc.)
    if "OperationalError" in exc_type:
        _logger.error("Database connection error on %s %s: %s",
                       request.method, request.url.path, exc)
        return JSONResponse(
            status_code=503,
            content={
                "error": "Database connection error",
                "detail": str(exc).split("\n")[0][:200],
                "path": request.url.path,
            },
        )

    # Everything else — log full traceback but return clean JSON
    _logger.error("Unhandled exception on %s %s: %s\n%s",
                   request.method, request.url.path, exc,
                   traceback.format_exc())
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "detail": str(exc)[:200],
            "type": exc_type,
            "path": request.url.path,
        },
    )


@app.middleware("http")
async def request_timing_middleware(request, call_next):
    start = _time.perf_counter()
    with memory_guard.serving():
        response = await call_next(request)
    elapsed_ms = (_time.perf_counter() - start) * 1000
    response.headers["X-Response-Time-Ms"] = f"{elapsed_ms:.1f}"
    # S-246: the path alone, never the query string
    access_log.log_request(request.method, request.url.path, response.status_code, elapsed_ms)
    return response


@app.middleware("http")
async def correlation_middleware(request, call_next):
    try:
        from aria_mind.logging_config import correlation_id_var
    except ModuleNotFoundError:
        import contextvars as _ctx
        correlation_id_var = _ctx.ContextVar("correlation_id", default="")
    cid = request.headers.get("X-Correlation-ID", str(_uuid.uuid4())[:8])
    correlation_id_var.set(cid)
    response = await call_next(request)
    response.headers["X-Correlation-ID"] = cid
    return response


@app.get("/api/metrics")
async def metrics():
    if HAS_PROMETHEUS:
        from starlette.responses import Response
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
    return {"error": "prometheus_client not installed"}


# ── REST routers ─────────────────────────────────────────────────────────────

from routers.health import router as health_router
from routers.activities import router as activities_router
from routers.creative import router as creative_router
from routers.thoughts import router as thoughts_router
from routers.memories import router as memories_router, persist_memory_cache_snapshot, memory_cache_snapshot_loop
from routers.memory_validity import router as memory_validity_router
from routers.recall_log import router as recall_log_router
from routers.flow_measured import router as flow_measured_router
from routers.goals import router as goals_router, goal_board_settle_loop
from routers.sessions import router as sessions_router
from routers.model_usage import router as model_usage_router, admin_router as model_usage_admin_router
from routers.litellm import router as litellm_router
from routers.providers import router as providers_router
from routers.security import router as security_router
from routers.advisories import router as advisories_router
from routers.knowledge import router as knowledge_router
from routers.social import router as social_router
from routers.sources import router as sources_router
from routers.operations import router as operations_router
from routers.reviews import router as reviews_router
from routers.records import router as records_router
from routers.admin import router as admin_router, files_router
from routers.models_config import router as models_config_router
from routers.models_crud import router as models_crud_router
from routers.modules import router as modules_router
from routers.settings import router as settings_router
from routers.pictures import router as pictures_router
from routers.working_memory import router as working_memory_router, working_memory_cleanup_loop
from routers.data_health import router as data_health_router, data_health_loop
import memory_guard
from routers.memory_guard import router as memory_guard_router
from routers.skills import router as skills_router
from routers.lessons import router as lessons_router
from routers.proposals import router as proposals_router
from routers.tickets import router as tickets_router
from routers.analysis import router as analysis_router
from routers.sentiment import router as sentiment_router
from routers.engine_cron import router as engine_cron_router
from routers.allowance_moves import router as allowance_moves_router
from routers.engine_allowance import router as engine_allowance_router, admin_router as engine_allowance_admin_router, configure_allowance
from routers.engine_sessions import router as engine_sessions_router
from routers.actors import router as engine_actors_router
from routers.chat_attachments import router as chat_attachments_router
from routers.engine_agents import router as engine_agents_router, share_pool
from routers.engine_agent_metrics import router as engine_agent_metrics_router
from routers.agents_crud import router as agents_crud_router
from routers.engine_focus import router as engine_focus_router, seed_when_empty
from routers.team import router as team_router
from routers.engine_roundtable import router as engine_roundtable_router, configure_roundtable, configure_swarm, register_roundtable
from routers.engine_chat import register_engine_chat, configure_engine
from routers.editor import router as editor_router
from routers.artifacts import router as artifacts_router
from routers.artifact_index import router as artifact_index_router
from routers.results import router as results_router
from routers.source import router as source_code_router
from routers.workspace import router as workspace_router
from routers.digests import router as digests_router
from routers.flow import router as flow_router
from routers.memory_flow import router as memory_flow_router
from routers.identity_flow import router as identity_flow_router
from routers.history import router as history_router
from routers.rpg import router as rpg_router
from routers.telegram import router as telegram_router, admin_router as telegram_admin_router, telegram_enabled
from routers.setup_status import router as setup_status_router
from routers.memory_scope import router as memory_scope_router
from routers.directions import router as directions_router
from routers.memory_review import router as memory_review_router
from routers.ticket_analysis import router as ticket_analysis_router
from routers.ticket_checks import router as ticket_checks_router
from routers.ticket_reads import router as ticket_reads_router
from routers.ticket_queue import router as ticket_queue_router
from routers.ticket_schedule import router as ticket_schedule_router

app.include_router(health_router)  # S-103: Health exempt from auth (monitoring)
# S-103: All data routers require API key
# C-9: both lists end with the operator log, which records what an operator or admin key did.
_api_deps = [Depends(require_api_key), Depends(log_operator_action)]
_admin_deps = [Depends(require_admin_key), Depends(log_admin_action)]
app.include_router(activities_router, dependencies=_api_deps)
app.include_router(creative_router, dependencies=_api_deps)
app.include_router(thoughts_router, dependencies=_api_deps)
app.include_router(memories_router, dependencies=_api_deps)
app.include_router(memory_scope_router, dependencies=_api_deps)
app.include_router(memory_review_router, dependencies=_api_deps)
app.include_router(directions_router, dependencies=_api_deps)
app.include_router(memory_validity_router, dependencies=_api_deps)
app.include_router(recall_log_router, dependencies=_api_deps)
app.include_router(flow_measured_router, dependencies=_api_deps)  # 16-R: GET /flow/measured, the request log read (pure read)
app.include_router(goals_router, dependencies=_api_deps)
app.include_router(sessions_router, dependencies=_api_deps)
app.include_router(model_usage_router, dependencies=_api_deps)
app.include_router(model_usage_admin_router, dependencies=_admin_deps)  # DELETE /model-usage/{id}
app.include_router(litellm_router, dependencies=_api_deps)
app.include_router(providers_router, dependencies=_api_deps)
app.include_router(security_router, dependencies=_api_deps)
app.include_router(advisories_router, dependencies=_api_deps)  # S-214: inventory, advisories and the runs of the watch
app.include_router(knowledge_router, dependencies=_api_deps)
app.include_router(social_router, dependencies=_api_deps)
app.include_router(sources_router, dependencies=_api_deps)
app.include_router(operations_router, dependencies=_api_deps)
app.include_router(reviews_router, dependencies=_api_deps)  # S-15K: the runs of her review jobs (pure reads)
app.include_router(records_router, dependencies=_api_deps)
app.include_router(admin_router, dependencies=_admin_deps)  # Admin needs elevated key
app.include_router(files_router, dependencies=_api_deps)  # Read-only file browser (standard key)
app.include_router(models_config_router, dependencies=_api_deps)
app.include_router(models_crud_router, dependencies=_api_deps)
app.include_router(modules_router, dependencies=_api_deps)  # the optional parts and their switches
app.include_router(settings_router, dependencies=_api_deps)  # ports, limits and switches, for the owner
app.include_router(pictures_router, dependencies=_api_deps)  # she looks at a picture, and makes one
app.include_router(working_memory_router, dependencies=_api_deps)
app.include_router(data_health_router, dependencies=_api_deps)
app.include_router(memory_guard_router, dependencies=_api_deps)  # S-245: container memory as this process sees it
app.include_router(setup_status_router, dependencies=_api_deps)  # U-6: what is off; U-11: what is left to set up
app.include_router(skills_router, dependencies=_api_deps)
app.include_router(lessons_router, dependencies=_api_deps)
app.include_router(proposals_router, dependencies=_api_deps)
app.include_router(ticket_checks_router, dependencies=_api_deps)  # before tickets_router: /tickets/triage is no ticket id
app.include_router(ticket_reads_router, dependencies=_api_deps)  # before tickets_router: /tickets/board is no ticket id
app.include_router(ticket_queue_router, dependencies=_api_deps)  # before tickets_router: /tickets/queue is no ticket id
app.include_router(ticket_schedule_router, dependencies=_api_deps)  # before tickets_router: /tickets/schedules is no ticket id
app.include_router(tickets_router, dependencies=_api_deps)
app.include_router(ticket_analysis_router, dependencies=_api_deps)
app.include_router(analysis_router, dependencies=_api_deps)
app.include_router(sentiment_router, dependencies=_api_deps)
app.include_router(engine_cron_router, dependencies=_api_deps)
app.include_router(engine_allowance_router, dependencies=_api_deps)  # GET /engine/allowance (S-147)
app.include_router(allowance_moves_router, dependencies=_api_deps)  # her own share, hers to move (S-276)
app.include_router(engine_allowance_admin_router, dependencies=_admin_deps)  # DELETE /engine/quota-block/{key} (S-146)
app.include_router(engine_sessions_router, dependencies=_api_deps)
# External actor routes authenticate per-route: local operations require the API/admin
# keys, while peer operations use only their scoped actor credential.
app.include_router(engine_actors_router)
app.include_router(chat_attachments_router, dependencies=_api_deps)
# Its own door (require_editor): off unless switched on; editors send the key as Bearer.
app.include_router(editor_router, dependencies=[Depends(log_operator_action)])
app.include_router(engine_agent_metrics_router, dependencies=_api_deps)
app.include_router(engine_agents_router, dependencies=_api_deps)
app.include_router(engine_focus_router, dependencies=_api_deps)
app.include_router(team_router, dependencies=_api_deps)
app.include_router(agents_crud_router, dependencies=_api_deps)
app.include_router(artifacts_router, dependencies=_api_deps)
app.include_router(results_router, dependencies=_api_deps)  # GET /results: what a person should read
app.include_router(artifact_index_router, dependencies=_api_deps)  # S-237: index, keep or scratch
app.include_router(source_code_router, dependencies=_api_deps)  # E12-S124: read-only source access
app.include_router(workspace_router, dependencies=_api_deps)  # S-232: the workspace catalog; S-233: search
app.include_router(history_router, dependencies=_api_deps)  # S-228: history of her files (read-only)
app.include_router(digests_router, dependencies=_api_deps)  # S-235: review and brief digests (pure reads)
app.include_router(flow_router, dependencies=_api_deps)  # 14-V: the architecture's nodes and edges (pure read)
app.include_router(memory_flow_router, dependencies=_api_deps)  # how memory works, as boxes and lines (pure read)
app.include_router(identity_flow_router, dependencies=_api_deps)  # how what she is becomes a session (pure read)
app.include_router(rpg_router, dependencies=_api_deps)
# Telegram is mounted only when a bot token AND a webhook secret are configured.
# /webhook takes no API key (Telegram calls it) and is guarded by the secret;
# /register-webhook, /webhook-info and DELETE /webhook need the admin key.
if telegram_enabled():
    app.include_router(telegram_router)
    app.include_router(telegram_admin_router, dependencies=_admin_deps)
    _logger.warning("Telegram webhook mounted: bot token and webhook secret are set")
else:
    _logger.warning(
        "Telegram webhook NOT mounted: TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET "
        "must both be set; /api/telegram/* answers 404"
    )

# ── Static file serving (RPG Dashboard at /rpg/) ─────────────────────────────
# Mounted AFTER API routers so /api/* takes priority.
# Path resolved relative to src/api/static/ — bind-mounted in Docker.
_STATIC_DIR = Path(__file__).resolve().parent / "static"
_RPG_STATIC = _STATIC_DIR / "rpg"
if _RPG_STATIC.exists():
    app.mount("/rpg", StaticFiles(directory=str(_RPG_STATIC), html=True), name="rpg-dashboard")

# Engine Roundtable + Swarm — REST + WebSocket
register_roundtable(app, dependencies=_api_deps)

# Engine Chat — REST + WebSocket
register_engine_chat(app, dependencies=_api_deps)

# ── GraphQL ──────────────────────────────────────────────────────────────────

try:
    from .gql import graphql_app as gql_router   # noqa: E402
except ImportError:
    from gql import graphql_app as gql_router   # noqa: E402

app.include_router(gql_router, prefix="/graphql", dependencies=_api_deps)

# ── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("API_INTERNAL_PORT", "8000")))
