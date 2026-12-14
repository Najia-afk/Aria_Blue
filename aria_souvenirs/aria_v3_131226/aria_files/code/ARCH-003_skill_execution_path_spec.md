# ARCH-003: Skill Execution Path Specification

## Goal
Auto-sync the skill graph to the skill registry at load time with CI validation. New skills must self-register their execution path (input schema, output schema, side effects, rate limits) or fail CI. Publish canonical execution-path docs to `aria_memories/specs/`.

## Overview
This document provides the canonical specification for skill execution paths in the Aria system. Every skill must provide an execution path definition that describes how to invoke the skill, what inputs it accepts, what outputs it produces, what side effects it has, and what rate limits apply.

## Skill Execution Path Schema

Every skill MUST include an execution path definition in its `skill.json` with the following structure:

```json
{
  "name": "skill_name",
  "version": "1.0.0",
  "category": "skill_category",
  "focus": "focus_type",
  "execution_path": {
    "entry_point": "path/to/skill_entry.py",
    "input_schema": {
      "type": "object",
      "properties": {
        "param_name": {
          "type": "string",
          "description": "Parameter description"
        }
      },
      "required": ["required_param"]
    },
    "output_schema": {
      "type": "object",
      "description": "Description of output structure",
      "properties": {
        "output_field": {
          "type": "string",
          "description": "Output field description"
        }
      }
    },
    "side_effects": [
      "Side effect 1 description",
      "Side effect 2 description"
    ],
    "rate_limits": {
      "calls_per_minute": 60,
      "calls_per_hour": 500,
      "burst_limit": 10
    }
  },
  "capabilities": ["capability1", "capability2"]
}
```

## CI Validation Rules

### 1. Mandatory Fields
- `execution_path.entry_point` must exist and be a valid Python file
- `execution_path.input_schema` must define at least one property
- `execution_path.output_schema` must be defined
- `execution_path.side_effects` must be an array (may be empty)
- `execution_path.rate_limits` must include `calls_per_minute`

### 2. Input Schema Validation
- All required parameters must be documented
- Type annotations must be valid JSON Schema types
- No circular references allowed

### 3. Output Schema Validation
- Must define at least one output property
- Types must be consistent with actual return values

### 4. Side Effects Documentation
- All side effects must be explicitly listed
- Side effects that modify state must be flagged for CI review

### 5. Rate Limit Validation
- `calls_per_minute` must be a positive integer
- `calls_per_hour` must be >= `calls_per_minute`
- `burst_limit` must be <= `calls_per_minute`

## Auto-Sync Hook

At skill registry load time, the `sync_skill_graph` function validates all registered skills:

```python
def sync_skill_graph():
    """Hook called at skill registry load time."""
    registry = load_skill_registry()
    graph = load_skill_graph()
    
    # Validate all registry entries have execution paths
    unregistered = []
    for skill_name, skill_info in registry.items():
        if "execution_path" not in skill_info:
            unregistered.append(skill_name)
    
    if unregistered:
        raise CIValidationError(
            f"Skills missing execution_path: {unregistered}"
        )
    
    # Sync graph nodes with registry
    for skill_name, skill_info in registry.items():
        graph.add_node(
            skill_name,
            **skill_info["execution_path"]
        )
    
    # Check for skills in graph but not in registry
    for skill_name in graph.nodes():
        if skill_name not in registry:
            graph.remove_node(skill_name)
```

## CI Check Workflow

The CI pipeline runs the following checks on every PR that adds or modifies a skill:

1. **Parse skill.json** - Verify valid JSON with required fields
2. **Validate execution_path** - Check all schema fields are present and valid
3. **Test entry_point import** - Verify the skill can be imported
4. **Schema consistency** - Compare input/output schemas against actual function signatures
5. **Rate limit compliance** - Verify rate limit values are reasonable

## Example: Alert Validator Skill Execution Path

```json
{
  "name": "alert_validator",
  "version": "1.0.0",
  "category": "devsecops",
  "focus": "devsecops",
  "execution_path": {
    "entry_point": "skills/alert_validator/alert_validator.py",
    "input_schema": {
      "type": "object",
      "properties": {
        "alert_data": {
          "type": "object",
          "description": "Alert data to validate"
        },
        "config": {
          "type": "object",
          "description": "Validation configuration"
        }
      },
      "required": ["alert_data"]
    },
    "output_schema": {
      "type": "object",
      "description": "Validation result",
      "properties": {
        "valid": {"type": "boolean"},
        "reason": {"type": "string", "description": "Reason if invalid"},
        "severity": {"type": "string", "enum": ["low", "medium", "high", "critical"]}
      }
    },
    "side_effects": [
      "Writes validation log entry"
    ],
    "rate_limits": {
      "calls_per_minute": 30,
      "calls_per_hour": 300,
      "burst_limit": 5
    }
  },
  "capabilities": ["code_review", "security_scan", "testing", "deployment"]
}
```

## Compliance Checklist

Before a skill is merged, ensure:

- [ ] `skill.json` has `execution_path` section
- [ ] `execution_path.entry_point` file exists
- [ ] `execution_path.input_schema` has at least `required` field
- [ ] `execution_path.output_schema` is defined with properties
- [ ] `execution_path.side_effects` is an array
- [ ] `execution_path.rate_limits.calls_per_minute` is a positive integer
- [ ] `execution_path.rate_limits.calls_per_hour` >= `calls_per_minute`
- [ ] `execution_path.rate_limits.burst_limit` <= `calls_per_minute`
- [ ] Entry point can be imported without errors
- [ ] Skill tests pass with the defined schemas