# aria-images — Make a picture

**Layer:** 3 (Domain) | **Status:** Active, an optional part (`images` in `aria_models/modules.yaml`)

## Purpose

A picture from words: an illustration for a letter, a scene of a story, a sketch of an idea. An image model draws it.
The tool is there only while the part is on and an image model is configured.

## Tools

| Tool | Description |
|------|-------------|
| `make(prompt, size?, name?)` | Make one picture. Answers `picture` (its path), `size`, `kept_days` and `left_today` |
| `list()` | The newest pictures, those being made, what failed, the sizes, and how many are left today |

```python
images__make({"prompt": "A lighthouse on a cliff at dawn, a small paper boat on the sea, soft pastel illustration", "size": "1024x576", "name": "lighthouse"})
```

- **Where it is kept:** `aria_memories/work/images/`, for the days of `made_pictures` in `aria_models/workspace.yaml`. One you want to keep: `api_client__mark_artifact` with `keep`.
- **How it takes time:** a graphics card needs seconds, a processor minutes. After four minutes the answer is `being_made`: the work goes on, `images__list` shows it when it is there. The same call again waits for the same picture.
- **How many:** a number a day (`pictures.make.per_day` in `aria_models/models.yaml`, or `ARIA_IMAGES_PER_DAY`). Only pictures that were made count.
- **Is it what you wanted?** `vision__look_at` with its path tells you, when a model here sees.
- **It only makes a file.** The rules of public posts are their own.

## Dependencies

- `api_client` — the routes `POST /pictures/make` and `GET /pictures`