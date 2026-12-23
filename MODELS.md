# Models

How Aria chooses a language model. The list itself is one file, [`aria_models/models.yaml`](aria_models/models.yaml). No model name stands in the code.

| Tier | What it is for | Cost |
|---|---|---|
| Local | Turns text into number codes for memory search, and reads its mood. MLX on a Mac with an Apple chip; Ollama is prepared for other computers | Free, runs on your machine |
| Free | Thinking and writing, through OpenRouter's router for free models. It picks a free model that fits the request | Free, with a limit of requests a day |
| Paid | Nothing by default. The list holds an example | You pay per use, and only when you switch it on and choose it by name |

**The way of a call.** Every call goes through one gateway, LiteLLM, which holds the keys and writes down what was used. Its settings file is made from the list:

```bash
python scripts/generate_litellm_config.py
```

**The free requests of a day** are shared out: a part for your chat, a part for your jobs, the rest for her own work. The shares are the `allowance:` block of the list. How it works: [configuration.md](docs/operations/configuration.md#api-keys).

**Local models** are chosen under `task_models`. How to run them, on a Mac or with Ollama: [quick start](docs/operations/quickstart.md#local-models).

More: [the models as a table](docs/reference/models.md) (generated) and [how code reads the list](aria_models/README.md).
