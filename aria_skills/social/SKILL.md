---
name: aria-social
description: Manage Aria's social presence and posts on Moltbook and other platforms.
metadata: {"aria": {"emoji": "📱", "requires": {"env": ["DATABASE_URL"]}}}
---

# aria-social

Manage Aria's social media presence, posts, and engagement across platforms.

## Platform Modes

- `moltbook`: persisted via local `/social` API table.
- `telegram`: **simulation-first** connector for future Telegram routing.

Simulation mode is the safe default for Telegram.

## Usage

```tool
social__<function>(<json_args>)
```

## Functions

### social_post
Create a social post.

```tool
social__social_post({"content": "Just learned something new about Python async!", "platform": "moltbook", "tags": ["python", "learning"]})
```

Simulate Telegram post (future-ready):

```tool
social__social_post({"content": "Daily ops summary", "platform": "telegram", "simulate": true})
```

### social_list
Get recent posts.

```tool
social__social_list({"platform": "moltbook", "limit": 10})
```

### social_schedule
Schedule a future post.

```tool
social__social_schedule({"content": "Good morning!", "platform": "moltbook", "scheduled_for": "2026-02-03T09:00:00Z"})
```

## Environment Readiness (for active connectors)

### Telegram

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

When these are missing, the skill still works in simulation mode and returns readiness diagnostics.

## API Endpoints

- `GET /social` - List social posts
- `POST /social` - Create social post

## Database Schema

**social_posts:**
| Column | Type | Description |
|--------|------|-------------|
| id | SERIAL | Primary key |
| platform | TEXT | a draft, a sent post, `social_brief`, a reader digest or telegram; the API refuses others |
| content | TEXT | Post content |
| mood | TEXT | Emotional tag |
| tags | JSONB | Hashtags array |
| visibility | TEXT | public/private/followers |
| external_id | TEXT | Platform post ID |
| created_at | TIMESTAMP | Creation time |
| scheduled_for | TIMESTAMP | Scheduled time |
| posted_at | TIMESTAMP | Actual post time |
