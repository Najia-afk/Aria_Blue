"""
Social posts endpoints (Moltbook + other platforms).
"""

import json as json_lib
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, func, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import (
    EngineAgentState, EngineChatMessage, EngineChatMessageArchive, EngineChatSession,
    EngineChatSessionArchive, SocialPost,
)
from aria_engine import memory_scope
from caller_scope import caller_scope
from deps import get_db, refuse_test_write, registered_caller
from pagination import paginate_query, build_paginated_response
from schemas.requests import CreateSocialPost, SocialCleanup, SocialDedupe, ImportMoltbook, UpdateSocialPost
from social_drafts import (
    AUTHOR_KEY, DRAFT_PLATFORMS, DRAFT_SAVE_REFUSED, LINKED_PLATFORM, POSTED_PLATFORMS, RECORD_REFUSED,
    REFUSAL_KEY, SENDER_KEY, SENT_PLATFORMS, UNPOSTED, next_redo_step, platform_refusal, publish_decision,
    redo_metadata, redo_session, redo_to_link, refusal_decision, what_follows_a_refusal, what_goes_out, without_server_keys,
)

try:
    import httpx
except Exception:  # pragma: no cover
    httpx = None

router = APIRouter(tags=["Social"])
logger = logging.getLogger("aria.api.social")

from aria_engine.env import DEFAULTS, env

_DEFAULT_MOLTBOOK_API = DEFAULTS["MOLTBOOK_API_URL"]


def effective_platform(platform: str | None, post_id: str | None) -> str:
    """A row may be labelled ``moltbook``, ``moltbook_reply``, ``x`` or ``x_reply`` only
    when it carries the id the platform returned. Without one nothing was published, so the row is a draft."""
    name = (platform or "moltbook").strip().lower()
    if name in POSTED_PLATFORMS and not (post_id or "").strip():
        return f"{name}_draft"
    return name


def _extract_items(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("items", "posts", "comments", "results", "data"):
            val = payload.get(key)
            if isinstance(val, list):
                return val
    return []


def _guess_post_id(item: dict) -> str | None:
    for key in ("id", "post_id", "uuid"):
        val = item.get(key)
        if val:
            return str(val)
    return None


def _guess_content(item: dict) -> str:
    for key in ("content", "body", "text", "message", "title"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return json_lib.dumps(item, ensure_ascii=False)


def _to_social_row(item: dict, platform: str, visibility: str = "public", reply_to: str | None = None) -> dict:
    return {
        "post_id": _guess_post_id(item),
        "content": _guess_content(item),
        "visibility": visibility,
        "reply_to": reply_to,
        "url": item.get("url") or item.get("link"),
        "metadata": item,
        "platform": platform,
    }


async def _fetch_paginated_items(client, endpoint_templates: list[str], max_items: int) -> list[dict]:
    """Fetch up to max_items across possible endpoint templates with page/offset support."""
    collected: list[dict] = []

    for template in endpoint_templates:
        items_for_template: list[dict] = []
        page = 1

        while len(items_for_template) < max_items:
            remaining = max_items - len(items_for_template)
            page_size = min(100, remaining)
            endpoint = template.format(limit=page_size, page=page, offset=(page - 1) * page_size)

            try:
                resp = await client.get(endpoint)
            except Exception as e:
                logger.warning("Social template item parse error: %s", e)
                items_for_template = []
                break

            if resp.status_code != 200:
                items_for_template = []
                break

            payload = resp.json()
            items = _extract_items(payload)
            if not items:
                break

            items_for_template.extend(items)

            if len(items) < page_size:
                break

            page += 1

        if items_for_template:
            collected = items_for_template[:max_items]
            break

    return collected


@router.get("/social")
async def get_social_posts(
    page: int = 1,
    limit: int = 25,
    platform: str | None = None,
    scope: Any = Depends(caller_scope),
    db: AsyncSession = Depends(get_db),
):
    """The rows, newest first. A text that was never published is listed only when it is asked for by its
    label, and never to an isolated agent: what that agent reads can become public."""
    base = select(SocialPost).order_by(SocialPost.posted_at.desc())
    if platform:
        base = base.where(SocialPost.platform == platform)
    if platform != UNPOSTED or memory_scope.as_scope(scope).reader == memory_scope.PUBLIC_POST:
        base = base.where(SocialPost.platform != UNPOSTED)

    count_stmt = select(func.count()).select_from(base.subquery())
    total = (await db.execute(count_stmt)).scalar() or 0

    stmt, _ = paginate_query(base, page, limit)
    rows = (await db.execute(stmt)).scalars().all()
    items = [p.to_dict() for p in rows]
    return build_paginated_response(items, total, page, limit)


def _telegram_messages(session_model, message_model):
    """What the owner and Aria wrote to each other on Telegram, from one pair of tables."""
    return (
        select(message_model.id, message_model.role, message_model.content, message_model.created_at,
               message_model.session_id)
        .join(session_model, session_model.id == message_model.session_id)
        .where(
            or_(session_model.metadata_json["channel"].astext == "telegram",
                session_model.title == "Telegram"),
            message_model.role.in_(("user", "assistant")),
            func.length(func.trim(func.coalesce(message_model.content, ""))) > 0,
        )
    )


@router.get("/social/telegram")
async def get_telegram_conversation(page: int = 1, limit: int = 25, db: AsyncSession = Depends(get_db)):
    """The Telegram conversation, newest message first. It is a chat with the owner, never a public post."""
    page, limit = max(1, page), min(max(1, limit), 100)
    both = union_all(
        _telegram_messages(EngineChatSession, EngineChatMessage),
        _telegram_messages(EngineChatSessionArchive, EngineChatMessageArchive),
    ).subquery()
    total = (await db.execute(select(func.count()).select_from(both))).scalar() or 0
    rows = (await db.execute(
        select(both).order_by(both.c.created_at.desc(), both.c.id).limit(limit).offset((page - 1) * limit)
    )).all()
    items = [{
        "id": str(row.id), "platform": "telegram", "visibility": "private", "content": row.content,
        "posted_at": row.created_at.isoformat() if row.created_at else None,
        "author": "you" if row.role == "user" else "Aria", "session_id": str(row.session_id),
    } for row in rows]
    return build_paginated_response(items, total, page, limit)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _social_row(db: AsyncSession, post_id: str, lock: bool = False):
    """The social row with this id, or None when the value is not a row id."""
    try:
        query = select(SocialPost).where(SocialPost.id == uuid.UUID(str(post_id)))
    except ValueError:
        return None
    return (await db.execute(query.with_for_update() if lock else query)).scalar_one_or_none()


async def _is_registered(db: AsyncSession, agent: str) -> bool:
    """Whether this name has a row in aria_engine.agent_state."""
    if not agent:
        return False
    found = await db.execute(select(EngineAgentState.agent_id).where(EngineAgentState.agent_id == agent))
    return found.first() is not None


async def _refused_today(db: AsyncSession, today: str) -> list:
    """Drafts refused on this UTC day, oldest first, locked so that a redo step is taken once."""
    query = (
        select(SocialPost)
        .where(
            SocialPost.platform.in_(list(DRAFT_PLATFORMS)),
            SocialPost.metadata_json[REFUSAL_KEY]["at"].astext >= today,
        )
        .order_by(SocialPost.posted_at)
        .with_for_update()
    )
    return list((await db.execute(query)).scalars().all())


async def _redos_of(db: AsyncSession, refused: list) -> dict:
    """The redo rows of these refused drafts, by id."""
    ids = []
    for row in refused:
        try:
            ids.append(uuid.UUID(str(row.metadata_json[REFUSAL_KEY].get("redo_draft_id"))))
        except ValueError:
            continue
    if not ids:
        return {}
    found = (await db.execute(select(SocialPost).where(SocialPost.id.in_(ids)))).scalars().all()
    return {str(redo.id): redo.to_dict() for redo in found}


async def _latest_url(db: AsyncSession, platform: str) -> str | None:
    """The url of the newest row of this platform that has one."""
    return (await db.execute(
        select(SocialPost.url)
        .where(SocialPost.platform == platform, SocialPost.url.isnot(None))
        .order_by(SocialPost.posted_at.desc())
        .limit(1)
    )).scalar_one_or_none()


async def _refused_draft_to_redo(db: AsyncSession, platform: str, author: str):
    """The refused draft that a draft saved now redoes. A failed lookup never blocks the save."""
    today = _now()[:10]
    try:
        rows = await _refused_today(db, today)
    except Exception as exc:
        logger.warning("Redo link skipped: %s", exc)
        await db.rollback()
        return None
    target = redo_to_link([row.to_dict() for row in rows], platform, author, today)
    return next((row for row in rows if target and str(row.id) == target["id"]), None)


@router.post("/social")
async def create_social_post(body: CreateSocialPost, request: Request, db: AsyncSession = Depends(get_db)):
    platform = body.platform
    content = body.content
    metadata = without_server_keys(body.metadata)

    refuse_test_write(request)

    platform = effective_platform(platform, body.post_id)
    if refused_label := platform_refusal(platform):
        raise HTTPException(status_code=422, detail=refused_label)
    row_id, refused = uuid.uuid4(), None
    if platform in DRAFT_PLATFORMS:
        # A draft is what goes out in public: it carries the registered agent whose turn saved it.
        author = await registered_caller(request, db)
        if not author:
            logger.warning("Draft save refused: platform=%s, the call names no registered agent", platform)
            raise HTTPException(status_code=403, detail=DRAFT_SAVE_REFUSED)
        metadata[AUTHOR_KEY] = author
        refused = await _refused_draft_to_redo(db, platform, author)
        if refused is not None:
            metadata = redo_metadata(refused.to_dict(), metadata)
            refused.metadata_json = {
                **refused.metadata_json,
                REFUSAL_KEY: {**refused.metadata_json[REFUSAL_KEY], "redo_draft_id": str(row_id)},
            }
        logger.info(
            "Draft saved: id=%s platform=%s author=%s redo_of=%s",
            row_id, platform, author, refused.id if refused is not None else None,
        )
    post = SocialPost(
        id=row_id,
        platform=platform,
        post_id=(body.post_id or "").strip() or None,
        content=content,
        visibility=body.visibility,
        reply_to=body.reply_to,
        url=body.url,
        metadata_json=metadata,
    )
    db.add(post)
    await db.commit()
    saved = {
        "id": str(post.id),
        "created": True,
        "platform": platform,
        "published": not platform.endswith("_draft") and bool(post.post_id),
    }
    return {**saved, "redo_of": str(refused.id)} if refused is not None else saved


@router.get("/social/{post_id}/publishable")
async def draft_publishable(post_id: str, platform: str, request: Request, db: AsyncSession = Depends(get_db)):
    """Asked by a publishing tool before it sends: may this draft go out, and with which values?

    The rule is ``publish_decision``. A yes carries the draft's own text, title, link,
    community and target, which is all the tool sends.
    """
    caller = await registered_caller(request, db)
    row = await _social_row(db, post_id)
    draft = row.to_dict() if row is not None else None
    metadata = (draft or {}).get("metadata") or {}
    author = str(metadata.get(AUTHOR_KEY) or "")
    registered = author != caller and await _is_registered(db, author)
    link_url = None
    if platform == "x_draft" and metadata.get("plan") == "link":
        link_url = await _latest_url(db, LINKED_PLATFORM)
    decision = publish_decision(draft, platform, caller, registered, link_url)
    logger.info(
        "Publish check: draft=%s platform=%s caller=%s author=%s publishable=%s reason=%s",
        row.id if row is not None else None, platform, caller or None, author or None,
        decision["publishable"], decision.get("reason"),
    )
    return decision


@router.post("/social/{post_id}/refusal")
async def refuse_draft(post_id: str, body: dict, request: Request, db: AsyncSession = Depends(get_db)):
    """The editor records that a draft failed a named check; the writer may redo it once that day.

    Only the draft's id and the name of a check from the closed list are kept
    (``refusal_decision``): no text of the editor's is stored.
    """
    caller = await registered_caller(request, db)
    row = await _social_row(db, post_id, lock=True)
    draft = row.to_dict() if row is not None else None
    author = str(((draft or {}).get("metadata") or {}).get(AUTHOR_KEY) or "")
    decision = refusal_decision(draft, str(body.get("check") or ""), caller, await _is_registered(db, author))
    if not decision["refused"]:
        return decision
    if not decision["already"]:
        row.metadata_json = {
            **(row.metadata_json or {}),
            REFUSAL_KEY: {"check": decision["check"], "by": caller, "at": _now()},
        }
        await db.commit()
        logger.info("Draft refused: id=%s platform=%s check=%s by=%s", row.id, row.platform, decision["check"], caller)
    return {
        "refused": True, "draft_id": str(row.id), "check": decision["check"],
        "note": what_follows_a_refusal(row.to_dict()),
    }


@router.post("/social/redo/next")
async def next_redo_session(body: dict, db: AsyncSession = Depends(get_db)):
    """Asked by the scheduler after a job of ``editor``: the next redo session to run, or {}.

    One step per call, marked as started before it is returned so that it runs once: the
    writer's redo of a draft this editor refused today, then the send of that redo.
    """
    today = _now()[:10]
    rows = await _refused_today(db, today)
    step = next_redo_step(
        [row.to_dict() for row in rows], await _redos_of(db, rows), str(body.get("editor") or ""), today,
    )
    if step is None:
        return {}
    row = next(row for row in rows if str(row.id) == step["row"]["id"])
    mark = "redo_at" if step["step"] == "write" else "send_at"
    row.metadata_json = {**row.metadata_json, REFUSAL_KEY: {**row.metadata_json[REFUSAL_KEY], mark: _now()}}
    await db.commit()
    session = redo_session(step)
    logger.info("Redo step started: %s draft=%s agent=%s", session["name"], session["draft_id"], session["agent"])
    return session


@router.post("/social/cleanup")
async def cleanup_social_posts(body: SocialCleanup, db: AsyncSession = Depends(get_db)):
    """Remove test/noise social rows by pattern/platform; supports dry-run."""
    patterns = body.patterns or ["test", "live test post", "abc123", "post 42"]
    platform = body.platform
    dry_run = body.dry_run

    clauses = []
    for pat in patterns:
        if isinstance(pat, str) and pat.strip():
            clauses.append(SocialPost.content.ilike(f"%{pat.strip()}%"))

    if not clauses:
        raise HTTPException(status_code=400, detail="No cleanup patterns provided")

    stmt = select(SocialPost).where(or_(*clauses))
    if platform:
        stmt = stmt.where(SocialPost.platform == platform)

    matched = (await db.execute(stmt)).scalars().all()
    if dry_run:
        return {
            "matched": len(matched),
            "deleted": 0,
            "dry_run": True,
            "samples": [m.to_dict() for m in matched[:5]],
        }

    del_stmt = delete(SocialPost).where(or_(*clauses))
    if platform:
        del_stmt = del_stmt.where(SocialPost.platform == platform)
    result = await db.execute(del_stmt)
    await db.commit()
    return {"matched": len(matched), "deleted": int(result.rowcount or 0), "dry_run": False}


@router.post("/social/dedupe")
async def dedupe_social_posts(body: SocialDedupe, db: AsyncSession = Depends(get_db)):
    """Remove duplicates by (platform, post_id), keeping the newest row."""
    dry_run = body.dry_run
    platform = body.platform

    stmt = select(SocialPost).where(SocialPost.post_id.isnot(None)).order_by(SocialPost.posted_at.desc())
    if platform:
        stmt = stmt.where(SocialPost.platform == platform)

    rows = (await db.execute(stmt)).scalars().all()

    kept_keys: set[tuple[str, str]] = set()
    duplicate_ids: list[uuid.UUID] = []
    duplicate_samples: list[dict] = []

    for row in rows:
        key = (row.platform or "", row.post_id or "")
        if key in kept_keys:
            duplicate_ids.append(row.id)
            if len(duplicate_samples) < 10:
                duplicate_samples.append(
                    {
                        "id": str(row.id),
                        "platform": row.platform,
                        "post_id": row.post_id,
                        "posted_at": row.posted_at.isoformat() if row.posted_at else None,
                    }
                )
            continue
        kept_keys.add(key)

    if dry_run:
        return {
            "dry_run": True,
            "duplicates_found": len(duplicate_ids),
            "deleted": 0,
            "samples": duplicate_samples,
        }

    if duplicate_ids:
        await db.execute(delete(SocialPost).where(SocialPost.id.in_(duplicate_ids)))
        await db.commit()

    return {
        "dry_run": False,
        "duplicates_found": len(duplicate_ids),
        "deleted": len(duplicate_ids),
        "samples": duplicate_samples,
    }


@router.post("/social/import-moltbook")
async def import_moltbook(body: ImportMoltbook, db: AsyncSession = Depends(get_db)):
    """Backfill Aria Moltbook posts/comments into social_posts; optional test cleanup."""
    if httpx is None:
        raise HTTPException(status_code=500, detail="httpx is required for import")

    include_comments = body.include_comments
    cleanup_test = body.cleanup_test
    dry_run = body.dry_run
    max_items = body.max_items

    api_url = str(body.api_url or env("MOLTBOOK_API_URL")).rstrip("/")
    api_key = body.api_key or os.getenv("MOLTBOOK_API_KEY") or os.getenv("MOLTBOOK_TOKEN")
    if not api_key:
        raise HTTPException(status_code=400, detail="MOLTBOOK_API_KEY/TOKEN not configured")

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    imported = 0
    skipped_existing = 0
    fetched_posts = []
    fetched_comments = []

    async with httpx.AsyncClient(base_url=api_url, timeout=30, headers=headers) as client:
        post_endpoints = [
            "/posts?sort=new&limit={limit}&page={page}",
            "/posts?sort=new&limit={limit}&offset={offset}",
            "/feed?sort=new&limit={limit}&page={page}",
            "/feed?sort=new&limit={limit}&offset={offset}",
            "/agents/me/posts?limit={limit}&page={page}",
            "/agents/me/posts?limit={limit}&offset={offset}",
            "/agents/me/posts",
        ]
        fetched_posts = await _fetch_paginated_items(client, post_endpoints, max_items)

        if include_comments:
            comment_endpoints = [
                "/agents/me/comments?limit={limit}&page={page}",
                "/agents/me/comments?limit={limit}&offset={offset}",
                "/agents/me/comments",
                "/comments?sort=new&limit={limit}&page={page}",
                "/comments?sort=new&limit={limit}&offset={offset}",
            ]
            fetched_comments = await _fetch_paginated_items(client, comment_endpoints, max_items)

    rows = []
    for post in fetched_posts:
        rows.append(_to_social_row(post, platform="moltbook", visibility="public"))
    for comment in fetched_comments:
        reply_to = str(comment.get("post_id") or comment.get("parent_post_id") or "") or None
        rows.append(_to_social_row(comment, platform="moltbook_comment", visibility="public", reply_to=reply_to))

    # Deduplicate by post_id where available
    post_ids = [r["post_id"] for r in rows if r.get("post_id")]
    existing_ids = set()
    if post_ids:
        existing = (await db.execute(select(SocialPost.post_id).where(SocialPost.post_id.in_(post_ids)))).all()
        existing_ids = {row[0] for row in existing if row[0]}

    to_insert = []
    for row in rows:
        if row.get("post_id") and row["post_id"] in existing_ids:
            skipped_existing += 1
            continue
        to_insert.append(row)

    cleanup_result = None
    if cleanup_test:
        patterns = ["test", "live test post", "abc123", "post 42"]
        clauses = [SocialPost.content.ilike(f"%{p}%") for p in patterns]
        if dry_run:
            matched = (await db.execute(select(func.count()).select_from(SocialPost).where(or_(*clauses)))).scalar() or 0
            cleanup_result = {"matched": int(matched), "deleted": 0, "dry_run": True}
        else:
            del_result = await db.execute(delete(SocialPost).where(or_(*clauses)))
            cleanup_result = {"matched": int(del_result.rowcount or 0), "deleted": int(del_result.rowcount or 0), "dry_run": False}

    if not dry_run:
        for row in to_insert:
            db.add(
                SocialPost(
                    id=uuid.uuid4(),
                    platform=row["platform"],
                    post_id=row.get("post_id"),
                    content=row["content"],
                    visibility=row["visibility"],
                    reply_to=row.get("reply_to"),
                    url=row.get("url"),
                    metadata_json=row.get("metadata") or {},
                )
            )
            imported += 1
        await db.commit()
    else:
        imported = len(to_insert)

    return {
        "fetched_posts": len(fetched_posts),
        "fetched_comments": len(fetched_comments),
        "prepared": len(rows),
        "imported": imported,
        "skipped_existing": skipped_existing,
        "cleanup": cleanup_result,
        "dry_run": dry_run,
    }


@router.delete("/social/{post_id}")
async def delete_social_post(post_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(SocialPost).where(SocialPost.id == post_id))
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Social post not found")
    await db.delete(row)
    await db.commit()
    return {"deleted": True, "id": post_id}


async def _row_of_post(db: AsyncSession, post_id: str | None, except_row: uuid.UUID) -> uuid.UUID | None:
    """The other row that already holds this id of a platform."""
    if not post_id:
        return None
    return (await db.execute(select(SocialPost.id).where(
        SocialPost.post_id == post_id, SocialPost.id != except_row).limit(1))).scalar_one_or_none()


@router.patch("/social/{post_id}")
async def update_social_post(post_id: str, body: UpdateSocialPost, request: Request, db: AsyncSession = Depends(get_db)):
    row = await _social_row(db, post_id)
    if not row:
        raise HTTPException(status_code=404, detail="Social post not found")
    updates = body.model_dump(exclude_unset=True)
    updates.pop("posted", None)
    was_draft = row.platform in DRAFT_PLATFORMS
    before = what_goes_out(row.to_dict())
    becomes = effective_platform(updates.get("platform", row.platform), updates.get("post_id", row.post_id))
    if becomes != row.platform and (refused_label := platform_refusal(becomes, row.platform)):
        raise HTTPException(status_code=422, detail=refused_label)
    sender = None
    if was_draft and becomes in SENT_PLATFORMS:
        # The draft becomes the sent record: it keeps whose turn sent it.
        sender = await registered_caller(request, db)
        if not sender:
            logger.warning("Sent record refused: id=%s platform=%s, the call names no registered agent", row.id, becomes)
            raise HTTPException(status_code=403, detail=RECORD_REFUSED)
    if (twin := await _row_of_post(db, updates.get("post_id"), row.id)) is not None:
        # The platform answered with a post that is recorded already: this draft says the same. It is
        # put away, or it would be offered to the publisher again every day.
        row.platform = UNPOSTED
        row.metadata_json = {**(row.metadata_json or {}), "same_post_as": str(twin)}
        await db.commit()
        await db.refresh(row)
        logger.info("Draft put away: id=%s says the same as the published row %s", row.id, twin)
        return row.to_dict()
    if "metadata" in updates:
        row.metadata_json = {**(row.metadata_json or {}), **without_server_keys(updates.pop("metadata"))}
    for key, value in updates.items():
        setattr(row, key, value)
    row.platform = effective_platform(row.platform, row.post_id)
    if sender:
        row.metadata_json = {**(row.metadata_json or {}), SENDER_KEY: sender}
        logger.info(
            "Draft published: id=%s platform=%s author=%s sender=%s",
            row.id, row.platform, (row.metadata_json or {}).get(AUTHOR_KEY), sender,
        )
    elif row.platform in DRAFT_PLATFORMS and what_goes_out(row.to_dict()) != before:
        # What this draft sends has changed (its text, label, link, target or another field its
        # platform reads), or the row has become a draft again: it is a new draft. Its author is
        # whoever changed it now, or nobody. The earlier writer did not write this one.
        author = await registered_caller(request, db)
        kept = {key: value for key, value in (row.metadata_json or {}).items() if key != AUTHOR_KEY}
        row.metadata_json = {**kept, AUTHOR_KEY: author} if author else kept
    await db.commit()
    await db.refresh(row)
    return row.to_dict()
