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

### add_source
Add a source to a research project.

```tool
research__add_source({"project_id": "abc", "title": "Example source", "url": "https://example.com"})
```

### synthesize
Synthesize research into a summary.

```tool
research__synthesize({"project_id": "abc"})
```

