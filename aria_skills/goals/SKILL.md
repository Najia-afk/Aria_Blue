---
name: aria-goals
description: Manage user goals, habits, and progress tracking. Create goals with milestones and reminders.
metadata: {"aria": {"emoji": "🎯", "requires": {"env": ["DATABASE_URL"]}}}
---

# aria-goals

Manage user goals, habits, and progress tracking. Create goals with milestones, track progress, and set reminders.

## Usage

```tool
goals__<function>(<json_args>)
```

## Functions

### list
List goals with optional filtering.

```tool
# (no registered tool "goals__list" - callable names are in `tools` returned by skill_guide__read)
```

**Filter options:**
- `status`: "active", "completed", "paused", "all"
- `category`: filter by category name

### create
Create a new goal.

```tool
# (no registered tool "goals__create" - callable names are in `tools` returned by skill_guide__read)
```

### update
Update goal progress or details.

```tool
# (no registered tool "goals__update" - callable names are in `tools` returned by skill_guide__read)
```

### complete_milestone
Mark a milestone as completed.

```tool
# (no registered tool "goals__complete_milestone" - callable names are in `tools` returned by skill_guide__read)
```

### get_reminders
Get goals with upcoming deadlines or check-in reminders.

```tool
# (no registered tool "goals__get_reminders" - callable names are in `tools` returned by skill_guide__read)
```

## Goal Categories

Common categories:
- `health` - Fitness, wellness, medical
- `work` - Career, professional development
- `learning` - Education, skills, languages
- `personal` - Hobbies, relationships, lifestyle
- `financial` - Savings, investments, budgets

## Database Schema

Goals are stored in the `goals` table with:
- `id`, `title`, `description`
- `category`, `status`, `progress` (0-100)
- `target_date`, `created_at`, `updated_at`
- `milestones` (JSONB array)
- `metadata` (JSONB for extra data)

## Python Module

This skill wraps `/app/skills/aria_skills/goals.py`
