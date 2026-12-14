---
name: aria-hourlygoals
description: Manage Aria's hourly goals and micro-tasks for short-term focus.
metadata: {"aria": {"emoji": "â°", "requires": {"env": ["DATABASE_URL"]}}}
---

# aria-hourlygoals

Manage hourly goals for focused, short-term work. Links to main goals for progress tracking.

## Usage

```tool
hourly_goals__<function>(<json_args>)
```

## Functions

### hourly_create
Create an hourly goal.

```tool
# (no registered tool "hourly_goals__hourly_create" - callable names are in `tools` returned by skill_guide__read)
```

### hourly_list
List hourly goals.

```tool
# (no registered tool "hourly_goals__hourly_list" - callable names are in `tools` returned by skill_guide__read)
```

### hourly_update
Update goal status.

```tool
# (no registered tool "hourly_goals__hourly_update" - callable names are in `tools` returned by skill_guide__read)
```

## API Endpoints

- `GET /hourly-goals` - List hourly goals
- `POST /hourly-goals` - Create hourly goal
- `PATCH /hourly-goals/{id}` - Update hourly goal

## Database Schema

**hourly_goals:**
| Column | Type | Description |
|--------|------|-------------|
| id | SERIAL | Primary key |
| title | TEXT | Goal title |
| description | TEXT | Details |
| status | TEXT | pending/in_progress/completed/failed |
| priority | TEXT | low/medium/high/critical |
| target_hour | TIMESTAMP | Target completion time |
| parent_goal_id | INTEGER | Link to main goal |
| notes | TEXT | Progress notes |
| created_at | TIMESTAMP | Creation time |
| completed_at | TIMESTAMP | Completion time |
