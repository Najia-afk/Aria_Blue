---
name: aria-goals
description: Manage goals and track progress.
metadata: {"aria": {"emoji": "🎯"}}
---

# aria-goals

Manage goals and track progress. The `tools` returned by `skill_guide__read` name the registered calls; their argument schemas are in the tool definitions.

## Usage

The registered `list_goals` tool defines the supported filters and their types in its schema.

The guide does not define milestone or reminder tools. Use the registered tool list returned by `skill_guide__read`.

## Goal Organization

Use the registered tool schemas for supported tags and filters.

## Storage

The skill reaches the goals API through `api_client`. Subtask calls are not stored; the `add_subtask` description suggests creating a separate goal instead.
