# 10. Every model call goes through the LiteLLM proxy

- **Date:** 2026-12-18
- **Status:** in force
- **Decided by:** the owner, as a standing rule for Sprint 12 and every sprint after it
- **Short form:** hard constraint 10 of the sprint prompt, `prompts/PO_SCRUM_SPRINT.md`

## Decision

All model calls go through the LiteLLM proxy, as `aria_models/models.yaml` already declares (S-210). It is the one gateway for logging, routing and key custody.

## What it asks of a change

- No code calls a model provider directly: a new model is an entry of the catalog, reached through the proxy.
