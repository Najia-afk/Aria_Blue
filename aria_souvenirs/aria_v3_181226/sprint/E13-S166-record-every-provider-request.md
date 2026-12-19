# S-166: Every provider request is recorded, with its own duration and the model that answered
**Epic:** E13 — Sprint 12 | **Priority:** P1 | **Points:** 2 | **Phase:** 3 (batch 2, additive schema)
**Status:** Implemented on `s12/b2-a` (commit `5c7075e`), 2026-12-18. Not deployed: the restart and the checks after it are the lead's.

## What this changes for Aria
- Nothing in her tools, their arguments, their answers or her prompts, and nothing is withdrawn. No registered tool writes or deletes usage rows (no manifest under `aria_skills/` names them).
- It is the base of the allowance she will be shown (S-147): every request the gateway sends to the provider becomes one row that can be counted, including those invisible today: an attempt that failed and was retried on the backup alias, the forced summary call, a roundtable or swarm turn, a call its caller stopped waiting for.
- A usage row that cannot be written never fails her call; it is logged.

Baseline for every line number and BEFORE text: `s12/b2-a` at `fbb2185` (thirteen tickets on the tag `pre-s12-programme`). Figures: REVIEW-3 (context, cache, quota), sections 6b and 7. Conditions: the eleven points of the council for this ticket; RESOLUTION.md Z-24, section 7 condition 3 and section 9 "Schema".

## Problem
1. **Requests that count against the quota leave no row.** A first attempt that fails and rotates to the backup alias is only a log line (`aria_engine/llm_gateway.py:585-592`); the forced summary call has no usage call (`aria_engine/chat_engine.py:817-824`, `aria_engine/streaming.py:1318-1325`), nor has the streaming re-call (`aria_engine/streaming.py:976-983`) or the roundtable and swarm path (`aria_engine/agent_pool.py:178-188`). REVIEW-3 6b: 918 logged successes + 41 summary calls + 45 rotated attempts = 1,004 on 12-16, and 927 + 31 + 36 = 994 on 12-17, against a limit of 1,000: 8 to 9 % of the requests are not in `aria_data.model_usage`.
2. **A call its caller stops waiting for, and a stream that breaks, leave nothing.** `except Exception` (`aria_engine/llm_gateway.py:574`, `:717`) does not see a cancellation, and callers set their own time limits (`aria_engine/roundtable.py:512,599,695`, `aria_engine/swarm.py:405,662,764`). A stream that fails after its first chunk raises at once (`aria_engine/llm_gateway.py:724-727`).
3. **`latency_ms` is the age of the turn, not the duration of the call**: `iter_latency = int((time.monotonic() - overall_start) * 1000)` (`aria_engine/chat_engine.py:574`), also on the failure row (`:560`). Recorded average 119.8 s, true average per call 17.1 s (REVIEW-3 section 7).
4. **The row names the session's alias, never the model that answered** (`model=session.model or "unknown"`, `aria_engine/chat_engine.py:577`), and the primary alias is a router of the provider that chooses a model for each request (`aria_models/models.yaml:137-158`).
5. **Failure rows mix refusals with provider errors.** Of the 105 failed rows of the primary alias on 12-17, 103 are `All configured LLM candidates are in quota cooldown`: no request was sent. The WebSocket path writes one row per turn with `success=True` whatever happened (`aria_engine/streaming.py:1459-1468`; a failed stream only leaves the loop, `:936-941`).
6. **The table can be written and emptied with the standard key**: `POST /model-usage` and `DELETE /model-usage/{id}` (`src/api/routers/model_usage.py:111`, `:219`) are mounted with `_api_deps` (`src/api/main.py:648`), and the allowance will count from this table. `error_message` stores provider-written text unfiltered (`aria_engine/chat_engine.py:562`).

## Root Cause
- Usage is written by the callers after the fact, and only two of the six call sites do it (`aria_engine/chat_engine.py:557-583` and the end of a WebSocket turn). A rotation, a refusal and a cancellation happen inside the gateway, where no caller sees them. The gateway already measures each attempt (`elapsed_ms`, `aria_engine/llm_gateway.py:510`, returned at `:570`); the caller ignores it.
- `log_model_usage` (`aria_engine/telemetry.py:17-28`) has no parameter for a kind or for the answering model, and `ModelUsage` (`src/api/db/models.py:595-611`) has no column for them. The gateway returns the catalog's model string (`aria_engine/llm_gateway.py:566`), not the id in the provider's answer.
- Three places build `ModelUsage` rows, each with its own field list: `aria_engine/telemetry.py:34`, `src/api/sentiment_autoscorer.py:60`, `src/api/routers/model_usage.py:113`.

## Fix
The gateway records each attempt where the request is made, and it alone; callers stop writing rows for a request. One function builds every row and requires a kind, so **`call_kind IS NULL` means exactly "written before the column existed"**: no backfill, no marker.
### 1. Schema: two nullable columns
`ensure_schema()` creates tables from the ORM and then adds the columns of `_column_migrations` (`src/api/db/session.py:195-225`): on an empty database it creates both columns alone (a test proves it); the init script line keeps the script for fresh volumes equal to the ORM. No default, no index, no constraint; nothing is dropped, renamed or rewritten, so the code at the rollback tag still inserts into the table.

| File:line | AFTER THIS LINE | INSERT |
|---|---|---|
| `src/api/db/models.py:601` | `provider: Mapped[str \| None] = mapped_column(String(50))` | `response_model: Mapped[str \| None] = mapped_column(String(200))  # model id in the provider's answer`<br>`call_kind: Mapped[str \| None] = mapped_column(String(30))  # kinds: aria_engine/telemetry.py; NULL = before the column` |
| `src/api/db/session.py:217` | `("aria_data.skill_invocations", "agent_id", "VARCHAR(100)", None),` | `# model_usage — one row per provider attempt: the answering model and the kind of row`<br>`("aria_data.model_usage", "response_model", "VARCHAR(200)", None),`<br>`("aria_data.model_usage", "call_kind", "VARCHAR(30)", None),` |
| `stacks/brain/init-scripts/01-aria-data.sql:220` | `provider VARCHAR(50),` | `response_model VARCHAR(200),`<br>`call_kind VARCHAR(30),` |
| `src/api/db/MODELS.md:43` | (one line changed) | the column list of `ModelUsage` gains `response_model, call_kind` after `provider` |
### 2. `aria_skills/outbound_guard.py`: one redaction function, inserted after line 17 (the end of `_LEAK_PATTERNS`)
A top-level helper of the skills package, not a skill; the engine already imports this module (`aria_engine/operator_notice.py:50`) and `tests/check_architecture.py:203-212` allow it.
```python
_REDACTED = "[redacted]"
_PRIVATE_KEY_BLOCK = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.DOTALL
)
_URL_USERINFO = re.compile(r"(?<=://)[^/\s@]+(?=@)")
_URL_KEY_PARAM = re.compile(r"(?i)([?&](?:api[_-]?key|key|token|access_token)=)[^&\s\"']+")


def redact_secrets(text: str | None) -> str | None:
    """Text someone else wrote (a provider's error, a model id) as it may be stored or shown.

    The credential shapes of the outbound check, a private-key block and credentials in a URL
    become [redacted]; the rest of the text is kept.
    """
    if not text:
        return text
    text = _PRIVATE_KEY_BLOCK.sub(_REDACTED, text)
    for label, pattern in _LEAK_PATTERNS:
        if label == "credential":
            text = pattern.sub(_REDACTED, text)
    text = _URL_USERINFO.sub(_REDACTED, text)
    return _URL_KEY_PARAM.sub(lambda found: found.group(1) + _REDACTED, text)
```
### 3. `aria_engine/telemetry.py`: the kinds, defined once; one builder
Inserted after line 15 (the blank line under `logger = …`), followed by `usage_row()`:
```python
# call_kind of aria_data.model_usage, defined here and nowhere else.
# A provider request is one attempt the gateway sent to a provider. A count of requests reads
# these kinds and no other row; only LLMGateway._record_attempt writes them.
PROVIDER_REQUEST_KINDS = frozenset({"tool_iteration", "final", "summary", "stream", "rotated", "failed"})
# Recorded, never counted as a request: quota_refused (the provider answered with its quota
# error), not_sent (refused before any provider: quota cooldown, circuit breaker), ws_turn (token
# estimates of a WebSocket turn), sentiment (the local scorer), external (POST /model-usage).
# NULL: the row was written before the column existed.
OTHER_USAGE_KINDS = frozenset({"quota_refused", "not_sent", "ws_turn", "sentiment", "external"})
_STORED_TEXT_LIMIT = 200


def stored_text(value) -> str | None:
    """Text a provider or a caller wrote, as it is stored: credentials redacted, then cut."""
    if not value:
        return None
    from aria_skills.outbound_guard import redact_secrets

    return redact_secrets(str(value))[:_STORED_TEXT_LIMIT]
```
`usage_row(*, model, call_kind, provider=None, input_tokens=0, output_tokens=0, cost_usd=0.0, latency_ms=None, success=True, error_message=None, response_model=None, session_id=None)` returns `ModelUsage(id=uuid.uuid4(), …)` with these fields, `response_model=stored_text(response_model)` and `error_message=stored_text(error_message)`. It is **the one place where a row is built** (S-147 adds its column here). In `log_model_usage`: `call_kind: str,` is inserted after `model: str,` (line 20) and `response_model: str | None = None,` after `error_message: str | None = None,` (line 27); lines 31-48 (the `ModelUsage(...)` built inside `async with db_factory() as db:`) become `row = usage_row(model=model or "unknown", call_kind=call_kind, provider=_infer_provider(model, provider), …, response_model=response_model)` built before the `async with`, which keeps `db.add(row)` and `await db.commit()`. The two `except` blocks (lines 49-53) are unchanged: a failed write is a warning, never an exception.
### 4. `aria_engine/llm_gateway.py`: one row per attempt
Inserted before line 327 (`def _is_circuit_open`):
```python
    def _record_attempt(
        self,
        candidate: str | None,
        call_kind: str,
        *,
        started: float | None = None,
        answer: LLMResponse | None = None,
        error: object = None,
        response_model: str | None = None,
    ) -> None:
        """Write one aria_data.model_usage row for one attempt. Never raises, never waits.

        The kinds are in aria_engine/telemetry.py. latency_ms is this attempt alone, counted from
        ``started`` (NULL when nothing was sent); ``response_model`` is the model id in the
        provider's answer. Without a database engine nothing is written.
        """
        if self._db_engine is None:
            return
        try:
            from sqlalchemy.ext.asyncio import AsyncSession
            from aria_engine.telemetry import log_model_usage

            engine = self._db_engine
            if isinstance(error, BaseException):
                error = f"{type(error).__name__}: {error}".rstrip(": ")
            safe_fire_and_forget(log_model_usage(
                lambda: AsyncSession(engine, expire_on_commit=False),
                model=normalize_model_id(candidate or self.config.default_model),
                input_tokens=int(getattr(answer, "input_tokens", 0) or 0),
                output_tokens=int(getattr(answer, "output_tokens", 0) or 0),
                cost_usd=float(getattr(answer, "cost_usd", 0.0) or 0.0),
                latency_ms=None if started is None else int((time.monotonic() - started) * 1000),
                success=error is None,
                error_message=str(error) if error else None,
                call_kind=call_kind,
                response_model=response_model,
            ), name=f"telemetry-llm-{call_kind}")
        except Exception as exc:
            logger.warning("Usage row of a %s attempt was not written (non-fatal): %s", call_kind, exc)

    def _refused(self, model: str | None, reason: str) -> LLMError:
        """The error of a call that was sent to no provider; its usage row is marked not_sent."""
        self._record_attempt(model, "not_sent", error=reason)
        return LLMError(reason)
```
| Line | BEFORE | AFTER |
|---|---|---|
| 451, 618 | `enable_thinking: bool = False,` (signatures of `complete()` and `stream()`) | the same line, then `call_kind: str \| None = None,` |
| 462 | `enable_thinking: Request thinking/reasoning tokens` | the same line, then `call_kind: Kind of the usage row when the caller knows it ("summary");` and, four spaces deeper, `otherwise the answer decides (tool_iteration or final)` |
| 468, 626 | `raise LLMError("Circuit breaker open — too many consecutive failures")` | `raise self._refused(model, "Circuit breaker open — too many consecutive failures")` |
| 473, 631 | `raise LLMError("All configured LLM candidates are in quota cooldown")` | `raise self._refused(model, "All configured LLM candidates are in quota cooldown")` |

The other hunks, as `git diff -U0` prints them (old line numbers after `-`):
```diff
@@ -562 +610 @@
-                return LLMResponse(
+                answer = LLMResponse(
@@ -572,0 +621,5 @@
+                self._record_attempt(
+                    candidate, call_kind or ("tool_iteration" if tool_calls else "final"),
+                    started=start, answer=answer, response_model=getattr(response, "model", None),
+                )
+                return answer
@@ -573,0 +627,4 @@
+            except asyncio.CancelledError:
+                # The caller stopped waiting (its own time limit); the request was sent all the same.
+                self._record_attempt(candidate, "failed", started=start, error="cancelled by the caller")
+                raise
@@ -582,0 +640,4 @@
+                self._record_attempt(
+                    candidate, "quota_refused" if quota_exhausted else "rotated" if has_next else "failed",
+                    started=start, error=e,
+                )
@@ -663,0 +726 @@
+            start = time.monotonic()
@@ -714,0 +778,2 @@
+                # No response_model: on a stream the SDK puts the model it was asked for on every chunk.
+                self._record_attempt(candidate, call_kind or "stream", started=start)
@@ -716,0 +782,6 @@
+            except (asyncio.CancelledError, GeneratorExit):
+                # The caller stopped reading (client gone, time limit); the request was sent all the same.
+                self._record_attempt(
+                    candidate, "failed", started=start, error="stream closed by the caller before its end",
+                )
+                raise
@@ -724,0 +796 @@
+                    self._record_attempt(candidate, "failed", started=start, error=e)
@@ -734,0 +807,4 @@
+                self._record_attempt(
+                    candidate, "quota_refused" if quota_exhausted else "rotated" if has_next else "failed",
+                    started=start, error=e,
+                )
```
The answer is recorded after `LLMResponse` is built, and the stream's end as the last statement before `return`: an attempt can never be two rows.
### 5. Callers and the other writers
| File:line | BEFORE | AFTER |
|---|---|---|
| `aria_engine/chat_engine.py:35` | `from aria_engine.telemetry import log_model_usage, log_skill_invocation, _parse_skill_from_tool` | `from aria_engine.telemetry import log_skill_invocation, _parse_skill_from_tool` |
| `aria_engine/chat_engine.py:557-563` | `asyncio.ensure_future(log_model_usage(` … `))` (the failure row, 7 lines) | removed |
| `aria_engine/chat_engine.py:573-583` | `# Telemetry → aria_data.model_usage`, `iter_latency = …` and `asyncio.ensure_future(log_model_usage(` … `))` (11 lines) | `# Telemetry → aria_data.model_usage: the gateway writes one row per attempt`<br>`# (LLMGateway._record_attempt); nothing is written here.` |
| `aria_engine/chat_engine.py:823`, `aria_engine/streaming.py:1324` | `enable_thinking=False,` (the forced summary call) | the same line, then `call_kind="summary",` |
| `aria_engine/streaming.py:66` | `model: str = ""` (`StreamAccumulator`) | the same line, then `# Tokens of the turn's complete() calls: the gateway wrote them on its own usage rows.`<br>`recorded_input_tokens: int = 0`<br>`recorded_output_tokens: int = 0` |
| `aria_engine/streaming.py:1018` | `accumulator.cost_usd += float(fallback_cost or 0.0)` | the same line, then `accumulator.recorded_input_tokens += int(fallback_tokens_in or 0)`<br>`accumulator.recorded_output_tokens += int(fallback_tokens_out or 0)` |
| `aria_engine/streaming.py:1334` | `accumulator.cost_usd += float(summary_response.cost_usd or 0.0)` | the same line, then `accumulator.recorded_input_tokens += int(summary_response.input_tokens or 0)`<br>`accumulator.recorded_output_tokens += int(summary_response.output_tokens or 0)` |
| `aria_engine/streaming.py:1459-1465` | `# Telemetry → aria_data.model_usage` and, in the call, `input_tokens=accumulator.input_tokens,`<br>`output_tokens=accumulator.output_tokens,`<br>`cost_usd=accumulator.cost_usd,` | a four-line comment (the turn's row, never counted, holds what no attempt row holds) and `call_kind="ws_turn",`<br>`input_tokens=accumulator.input_tokens - accumulator.recorded_input_tokens,`<br>`output_tokens=accumulator.output_tokens - accumulator.recorded_output_tokens,` (no `cost_usd`) |
| `src/api/sentiment_autoscorer.py:19,25,28` | `import uuid`; —; `from db.models import SessionMessage, SentimentEvent, EngineChatMessage, ModelUsage` | removed; `from aria_engine.telemetry import usage_row` before `from config import ARIA_AGENTS_ROOT`; the import without `ModelUsage` |
| `src/api/sentiment_autoscorer.py:60-62` | `row = ModelUsage(`<br>`id=uuid.uuid4(),`<br>`model=model or "unknown",` | `row = usage_row(`<br>`model=model or "unknown",`<br>`call_kind="sentiment",` |
| `src/api/routers/model_usage.py:4-5,16,21` | module docstring; —; `router = APIRouter(tags=["Model Usage"])` | docstring names `usage_row` and the kinds; `from aria_engine.telemetry import PROVIDER_REQUEST_KINDS, usage_row` before `from db.models import ModelUsage`; after `router`: a comment and `admin_router = APIRouter(tags=["Model Usage"])` |
| `src/api/routers/model_usage.py:113-115` | `usage = ModelUsage(`<br>`id=uuid.uuid4(),`<br>`model=body.model,` | `# The kind is set here: a posted row cannot name one, nor the model that answered.`<br>`usage = usage_row(`<br>`model=body.model,`<br>`call_kind="external",` |
| `src/api/routers/model_usage.py:150,179` | `func.coalesce(func.avg(ModelUsage.latency_ms), 0).label("avg_latency"),` | `_avg_request_latency(),` — new function after line 49: `is_request = ModelUsage.call_kind.in_(sorted(PROVIDER_REQUEST_KINDS))`<br>`return func.coalesce(func.avg(ModelUsage.latency_ms).filter(is_request), 0).label("avg_latency")` |
| `src/api/routers/model_usage.py:219` | `@router.delete("/model-usage/{usage_id}")` | `@admin_router.delete("/model-usage/{usage_id}")` |
| `src/api/main.py:572,608` | `… import router as model_usage_router` | `… import router as model_usage_router, admin_router as model_usage_admin_router` |
| `src/api/main.py:648` | `app.include_router(model_usage_router, dependencies=_api_deps)` | the same line, then `app.include_router(model_usage_admin_router, dependencies=_admin_deps)  # DELETE /model-usage/{id}` |
| `src/web/templates/model_usage.html:227-228` | `<h4>Avg Skill Latency</h4>` | `<h4>Avg Model Call</h4>` and, after the value line, `<div class="stats-sub">one provider request; rows from before per-request timing are left out</div>` |
| `tests/test_model_usage.py:62` | `assert r.status_code in (200, 204, 404, 405)` | `assert r.status_code in (200, 204, 403, 404, 405)  # 403: deleting a row needs the admin key` |
| `tests/unit/test_guardrail_telemetry.py:97` | `monkeypatch.setattr(module, "log_model_usage", _no_model_telemetry)` | the same call with `raising=False` (the chat engine no longer holds the name) |

**The two routes.** `POST /model-usage` keeps the standard key and cannot write the gateway's columns or a counted kind: `CreateModelUsage` (`src/api/schemas/requests.py:347-357`) declares neither field, undeclared fields are ignored, and the route sets `external` itself. Its callers today are the skill runner (`aria_mind/skills/_tracking.py:129-139`, rows named `skill:<name>:<function>`) and `api_client.create_model_usage` (`aria_skills/api_client/__init__.py:1174-1205`, not a registered tool). `DELETE /model-usage/{id}` is on its own router mounted with `_admin_deps`, as the Telegram operator routes are (`src/api/main.py:681`): a route-level dependency on the old router would have asked one `X-API-Key` header to equal both keys. No skill, page or script calls this delete (searched the tree); only `tests/test_model_usage.py:61` does, an integration test, which now accepts 403 and leaves its `external` row. The dashboard proxy sends the admin key for `/admin/…` only (`src/web/app.py:134`): no new path.

### What a row means after this change
| `call_kind` | Written by | When | Counted as a provider request |
|---|---|---|---|
| `tool_iteration` / `final` / `summary` | gateway | `complete()` returned an answer with tool calls / without / the caller named the forced summary call | yes |
| `stream` | gateway | one `stream()` attempt was read to its end; tokens 0, `response_model` NULL | yes |
| `rotated` / `failed` | gateway | an attempt failed and the next alias is tried / no other alias is tried: the last one failed, a stream broke after its first chunk, or the caller stopped waiting or reading | yes (REVIEW-3 6b: a timeout is charged) |
| `quota_refused` | gateway | the provider answered with its quota error; the chain stops | no: the sums of REVIEW-3 6b reach the limit without these answers |
| `not_sent` | gateway | refused before any provider (quota cooldown, circuit breaker); `latency_ms` NULL | no |
| `ws_turn` | `StreamManager` | end of a WebSocket turn: the token estimates of its streamed calls, the turn's total time, cost 0 | no |
| `sentiment` / `external` | the local scorer / `POST /model-usage` | as today | no |

Each gateway row holds the alias tried (`model`), that attempt's own `latency_ms`, tokens and cost of the answer, the redacted error, and in `response_model` the model id of the provider's answer. An attempt the SDK refuses before sending (unknown model, missing key) is counted like one that left, so on such a day the count can exceed the provider's. A gateway attempt is missing from it only when its row could not be written, which is logged.

**The WebSocket path, exactly.** A turn writes: one gateway row per `stream()` attempt (`stream`, `rotated`, `failed`, `quota_refused`, `not_sent`); one gateway row per attempt of the streaming re-call and of the forced summary call (`tool_iteration`, `final`, `summary`, with the provider's tokens and cost); and one `ws_turn` row, never counted, which holds only what no gateway row holds (the engine's token estimates of the streamed calls: `aria_engine/streaming.py:821-824`, `:952-957`), so tokens and cost are not summed twice. Out of scope, as before: tokens of `stream` rows stay 0, `ws_turn` keeps `success=True`, `chat_messages.latency_ms` is not changed on either path. On a stream the SDK puts the model it was asked for on every chunk and drops the provider's (`litellm/litellm_core_utils/streaming_handler.py:673`, `:1417`, version 1.82.0; reproduced with a canned HTTP answer, no network): `response_model` stays NULL on `stream` rows rather than name the wrong model.

**The dashboard.** The card titled "Avg Skill Latency" on the usage page averaged `latency_ms` over every row of the table: model calls (at the age of their turn), the scorer's calls and posted skill runs. It is now "Avg Model Call": the average duration of one provider request (the six counted kinds) in the chosen window, `0ms` when the window holds none; rows written before the deploy are left out, so the old meaning (age of the turn) is never mixed in. For a day like 12-17 the number falls from about 84 s to the order of the per-call average of REVIEW-3 section 7 (17 s): a change of meaning, not of speed. `by_model[].avg_latency` follows the same rule (0 for the scorer's and posted rows; no page shows it). Request counts still count every row and rise by the attempts that were invisible; a line for the backup alias appears. The Records page shows both new columns without a change (`Base.to_dict()`, `src/api/db/models.py:38`) and escapes every cell (`src/web/templates/records.html:150-157`); no other page receives `response_model`. Templates are reloaded without a restart (`src/web/app.py:24-25`).

**Not covered: model calls that do not pass the gateway.** They reach a model through the proxy or directly, wrote no row before and write none now: `src/api/routers/memories.py:595` (session summary), `aria_skills/llm/__init__.py:201`, `aria_skills/litellm/__init__.py:140`, `aria_skills/memory_compression/__init__.py:262`, `aria_skills/moonshot/__init__.py:122`, `aria_skills/sentiment_analysis/__init__.py:388`, and the embedding calls (`src/api/routers/memories.py:244`, `analysis.py:53`, `sentiment.py:71`, `aria_engine/memory_file_ingest.py:132`). Those that use a free alias draw on the same daily limit: S-147 must not read the gateway's count as the provider's counter, and S-210 (every call through the proxy, the gateway as policy layer) closes the gap.

**Retention.** This ticket sets none. Telemetry, which this table is, is kept 12 months: a catalog default decided by the council. No purge runs on this host yet.

**Not taken from the first version of this ticket.** The second insert "without the two columns" when a column is missing: it would be a second place where a row is built, and with a column missing the usage page and the scorer fail as well; the deploy check below catches it at once. The change of `chat_messages.latency_ms` on REST intermediate rows: it is not a usage row, and REST and WebSocket would then differ.
### 6. Tests (all without a database, a model or the network)
`tests/unit/test_llm_gateway_fallback.py`, 16 new cases. Fixture `usage`: a gateway with `_db_engine = object()`, `aria_engine.telemetry.log_model_usage` replaced by a recorder, aliases read from the catalog.

| Test | Asserts |
|---|---|
| `test_answer_is_one_row_with_its_own_duration_and_the_answering_model` | one row: alias, `final`, success, `response_model` of the answer, tokens 10 and 5, `0 <= latency_ms < 1000` |
| `test_kind_follows_the_answer_unless_the_caller_names_it` (2) | tool calls give `tool_iteration`; `call_kind="summary"` gives `summary` |
| `test_rotated_attempt_and_the_answer_are_two_rows_each_with_its_own_duration` | `rotated` on the first alias (60 ms, error text `Exception: …`), `final` on the backup with `latency_ms < 50` |
| `test_last_attempt_that_fails_is_failed_and_both_count_as_requests` | `rotated`, `failed`; both in `PROVIDER_REQUEST_KINDS` |
| `test_quota_answer_of_the_provider_is_recorded_and_not_counted` | one provider call; `quota_refused`, in `OTHER_USAGE_KINDS` |
| `test_call_refused_before_any_provider_is_a_row_marked_not_sent` (3: cooldown on `complete` and `stream`, circuit breaker) | no provider call; `not_sent`, `latency_ms is None`, the refusal text |
| `test_stream_is_one_row_per_attempt` (2) | `stream`; `rotated` then `stream`; tokens 0; `response_model is None` |
| `test_stream_that_does_not_reach_its_end_is_one_failed_row` (2) | the provider breaks it after a chunk, or the caller stops reading: one `failed` row, one provider call |
| `test_call_its_caller_stops_waiting_for_is_one_failed_row` | `asyncio.wait_for(…, 0.05)` around `complete()`: one `failed` row, `cancelled by the caller` |
| `test_without_a_database_engine_nothing_is_written` | no row |
| `test_usage_row_that_cannot_be_written_never_fails_the_call` | the recorder raises: the answer is returned, one provider call (no rotation), one WARNING |

`tests/unit/test_usage_rows.py` (new, 16 cases): `test_redact_secrets_removes_what_is_shaped_like_a_key_and_keeps_the_rest` (7); `test_row_needs_a_kind_and_stores_no_key` (`TypeError` without a kind; redacted, then cut to 200); `test_gateway_row_is_written_through_the_builder`; `test_failed_write_is_logged_and_not_raised`; `test_scorer_rows_are_marked_and_not_counted`; `test_two_nullable_columns_are_created_on_an_empty_database_by_the_bootstrap` (`ensure_schema()` on a fake connection: both columns in `CREATE TABLE`, exactly two `ALTER TABLE aria_data.model_usage` statements, nullable, no default); `test_posted_row_is_external_whatever_the_body_says`; `test_deleting_a_row_needs_the_admin_key` (both routers mounted as `main.py` does: no key 403, standard key 403, admin key 404 then deleted); `test_main_mounts_the_delete_route_with_the_admin_key`; `test_stats_average_is_the_duration_of_one_provider_request` (the compiled SQL filters on the six kinds). `tests/unit/test_guardrail_telemetry.py::test_chat_engine_writes_no_usage_row_and_names_its_summary_call` and `tests/test_streaming_activity.py::test_turn_usage_row_holds_only_what_the_gateway_rows_do_not` (both fail on the old callers).

## Constraints
| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 1 | 5-layer (DB→ORM→API→api_client→Skills→Agents) | ✅ | No skill is touched. The gateway runs in the API process and writes through the ORM model by way of `aria_engine/telemetry.py`, on the engine it holds for the circuit breaker. No SQL. The redaction helper is in `aria_skills/outbound_guard.py` and nowhere else. |
| 2 | .env for secrets | ✅ | No new variable. Provider text is redacted before it is stored; the delete route uses the existing `ARIA_ADMIN_KEY`. |
| 3 | models.yaml single source of truth | ✅ | Rows hold the catalog alias of the candidate and the id the provider returned; no model name in Python (the tests read the aliases from the catalog). |
| 4 | Docker-first | ✅ | Works in the Compose stack: columns at API start. No compose file, Dockerfile or `.env.example` changes. |
| 5 | aria_memories only writable path | ❌ | Nothing is written there. |
| 6 | No soul modification | ❌ | No file under `aria_mind/`; no manifest; no prompt. |

## Dependencies
- **S-282** (in this branch) gives the two column steps a 5 s lock limit and shows a missing column on `/health/db`. **S-277** and **S-220a** touch other lines of the gateway and of the callers.
- **S-147 (her allowance) gets**: one row per attempt with `created_at`, `call_kind` and `model` = the catalog alias tried, which maps to a quota through `retry_policy.quota_key`; `PROVIDER_REQUEST_KINDS`; rows that cannot be forged or removed with the standard key. It adds its class column in `usage_row()` and passes it from `LLMGateway._record_attempt()`, which runs inside the turn's task (`aria_skills/turn_identity.py` names the agent and the session there).
- **S-146** edits other lines of the gateway (`_activate_quota_cooldown(candidate, e)`); its morning check reads refusal rows by `model`, `success` and `error_message`, which `not_sent` rows keep. **S-183, S-185** build "requests" and "latency" on `PROVIDER_REQUEST_KINDS`. **S-210** must keep `response_model` true through the proxy.

## Verification
```bash
cd ~/.aria_clones/b2-a      # after integration: the tree that holds the commit
PY=~/aria/.venv/bin/python; export DATABASE_URL=postgresql+asyncpg://x:x@127.0.0.1:1/x
# 1. The ticket's tests and the tests of the files it edits.
$PY -m pytest tests/unit/test_llm_gateway_fallback.py tests/unit/test_usage_rows.py tests/unit/test_guardrail_telemetry.py tests/test_streaming_activity.py tests/unit/test_llm_gateway_envelope.py tests/unit/test_schema_bootstrap.py -o addopts="" -q -p no:cacheprovider
# EXPECTED last line: 67 passed   (25, 16, 4, 7, 10, 5)
# 2. The host suite, the architecture check, the suite under production's library versions.
$PY -m pytest tests/unit tests/skills tests/test_streaming_activity.py tests/test_chat_activity_dom.py tests/test_backup_delivery.py -o addopts="" -q -p no:cacheprovider
# EXPECTED: 1392 passed   (1358 before this ticket)
$PY tests/check_architecture.py | grep Summary                      # EXPECTED: 0 errors
~/.aria_clones/run_suite.sh engine "$PWD" s166; ~/.aria_clones/run_suite.sh api "$PWD" s166
# EXPECTED twice: 1365 passed, 2 skipped … / failing ids: 0   (1331 passed, 2 skipped before)
# 3. One builder, no caller row.
grep -rn "ModelUsage(" --include=*.py aria_engine src | grep -v "^src/api/db/models.py\|CreateModelUsage"; grep -c "log_model_usage" aria_engine/chat_engine.py
# EXPECTED: aria_engine/telemetry.py:57:    return ModelUsage(      then 0
```
**Deploy note (the lead's).** The restart runs two schema statements: `ALTER TABLE aria_data.model_usage ADD COLUMN IF NOT EXISTS response_model VARCHAR(200)` and `… ADD COLUMN IF NOT EXISTS call_kind VARCHAR(30)`. Each needs its lock within the 5 s of S-282, and a running `pg_dump` holds it, so before `docker restart aria-api`: `SELECT count(*) FROM pg_stat_activity WHERE application_name LIKE 'pg_dump%'` returns 0. After the restart: `SELECT count(*) FROM information_schema.columns WHERE table_schema = 'aria_data' AND table_name = 'model_usage' AND column_name IN ('response_model', 'call_kind')` returns 2, and after the first work cycle `SELECT count(*) FILTER (WHERE call_kind IS NULL) FROM aria_data.model_usage WHERE created_at > '<restart>'` returns 0. To read the day: `SELECT call_kind, count(*), round(avg(latency_ms)) FROM aria_data.model_usage WHERE created_at > '<restart>' GROUP BY 1`. If the first check returns less than 2: `/health/db` names the missing column; until the next start that adds it no usage row is written (one warning each), the usage page and the sentiment scorer fail, and no model call is affected. Restart again with no dump running; do not roll back. `aria-web` and `aria-engine` need no restart for this ticket.

## Rollback
`git revert` the commit (or return to the rollback tag), then `docker restart aria-api` under the deploy rule. The two columns stay: they are nullable, the old code neither reads nor writes them and still inserts into the table. Rows written meanwhile keep their kind and their per-attempt duration; with the old code back, new rows have a NULL kind again.

## Prompt for Agent
You implement S-166 in your clone of Aria (never in the live tree); code and tests only, no restart, no docker command, no request to the API, no model call, no database.
**Read first:** `aria_engine/llm_gateway.py` (`complete()`, `stream()`, the quota helpers), `aria_engine/telemetry.py`, `aria_skills/outbound_guard.py`, `aria_engine/chat_engine.py:543-585` and `:800-830`, `aria_engine/streaming.py:56-70`, `:890-1025`, `:1310-1345`, `:1455-1470`, `aria_engine/agent_pool.py:176-190`, `src/api/db/models.py:595-620`, `src/api/db/session.py:162-282`, `src/api/routers/model_usage.py`, `src/api/sentiment_autoscorer.py:20-75`, `src/api/auth.py`, `src/api/main.py:560-685`, `src/api/routers/telegram.py:24-32`, the test files named in Fix 6.
**Steps:** (1) Fix 1: the two columns in the ORM, in `_column_migrations`, in the init script. (2) Fix 2 and 3: `redact_secrets()`, the kinds, `stored_text()`, `usage_row()`; `log_model_usage` requires `call_kind`. (3) Fix 4: `_record_attempt()` and `_refused()`; record the answer, each failed attempt, the cancelled call, the broken or abandoned stream, the local refusals; never let a recording error reach the call. (4) Fix 5: remove the two rows of the chat engine, name the summary calls, mark the turn row, route the scorer and `POST /model-usage` through `usage_row()`, move the delete to `admin_router` and mount it with `_admin_deps`, the average, the card. (5) Fix 6: the tests. (6) Run Verification 1 to 3 and compare; commit once.
**Rules that apply:** additive schema only, both columns nullable, no constraint, no index; no SQL and no ORM in a skill; no model name in Python; no person's name in code or tests; nothing changes for Aria's tools or prompts; a failed usage write never fails a model call and is logged; provider text is stored through `stored_text()` only; set no retention and run no purge.
