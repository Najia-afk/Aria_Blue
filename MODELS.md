# Models

How Aria chooses a language model. The list itself is one file, [`aria_models/models.yaml`](aria_models/models.yaml). No model name stands in the code.

| Tier | What it is for | Cost |
|---|---|---|
| Local | Memory search and mood: MLX on a Mac with an Apple chip, Ollama elsewhere. With an NVIDIA card also thinking and writing: Qwen4 through Strata | Free, runs on your machine |
| Free | Thinking and writing, through OpenRouter's router for free models. It picks a free model that fits the request | Free, with a limit of requests a day |
| Paid | Nothing by default. The list holds an example | You pay per use, and only when you switch it on and choose it by name |

**The way of a call.** Every call goes through one gateway, LiteLLM, which holds the keys and writes down what was used. Its settings file is made from the list:

```bash
python scripts/generate_litellm_config.py
```

**The free requests of a day** are shared out: a part for your chat, a part for your jobs, the rest for her own work. The shares are the `allowance:` block of the list. How it works: [configuration.md](docs/operations/configuration.md#api-keys).

**A setup** names which models one installation runs: the `setups:` block of the list, chosen by `ARIA_MODEL_SETUP`. The four there are, and what each needs: [quick start](docs/operations/quickstart.md#local-models).

**The Models page** lies over the list. There you choose the main model, the one that steps in and when it does, how long an answer may take, test a model, change one, or add your own server. It takes effect at once, stays after a restart and an update, and "Reset" goes back to the list. The model for memory search is chosen at install, because another one cannot read what the first one stored.

**Pictures.** Whether a model sees pictures is `input: [text, image]` in the list; for Strata and a server of yours a setting decides it (`vision_env`), on the Models page the box *Vision*. A model that draws has `type: image`: it answers no chat and is used by one tool only. How to switch both on: [pictures.md](docs/operations/pictures.md).

**When the free requests are used up**, a model that does not draw on them (one on your computer) answers in the same turn, and her own work goes on with it.

More: [the models as a table](docs/reference/models.md) (generated) and [how code reads the list](aria_models/README.md).
