---
name: aria-research
description: "📰 Research and information gathering for Journalist"
metadata: {"aria": {"emoji": "📰"}}
---

# aria-research

Research and information gathering. Create projects, add sources, take notes, generate questions, assess source quality, synthesize findings, and generate bibliographies.

## Usage

```tool
research__<function>(<json_args>)
```

## Functions

### create_project
Create a new research project.

```tool
# (no registered tool "research__create_project" - callable names are in `tools` returned by skill_guide__read)
```

### add_source
Add a source to a research project.

```tool
research__add_source({"project_id": "abc", "title": "Example source", "url": "https://example.com"})
```

### add_note
Add a research note.

```tool
# (no registered tool "research__add_note" - callable names are in `tools` returned by skill_guide__read)
```

### generate_questions
Generate research questions (surface, medium, deep).

```tool
# (no registered tool "research__generate_questions" - callable names are in `tools` returned by skill_guide__read)
```

### assess_sources
Assess source quality and coverage.

```tool
# (no registered tool "research__assess_sources" - callable names are in `tools` returned by skill_guide__read)
```

### synthesize
Synthesize research into a summary.

```tool
research__synthesize({"project_id": "abc"})
```

### get_bibliography
Generate bibliography (apa, mla, chicago).

```tool
# (no registered tool "research__get_bibliography" - callable names are in `tools` returned by skill_guide__read)
```
