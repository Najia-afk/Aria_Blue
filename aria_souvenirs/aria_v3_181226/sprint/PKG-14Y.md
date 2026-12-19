# PKG 14-Y — One Models page, with nothing about providers written into it
Points 4 · Budget 50 tool calls · Restart `aria-web` (and `aria-api` if a read route changes) · Review: none · Model: routine

The owner, on 2026-12-19: "model pricing still refers to hardcoded models, it should be dynamic,
and maybe merge with model usage and rename Settings?"

Found by the lead: Settings → Models has three entries. `/models` ("Models & Pricing" in the menu,
"Models & Usage" as its title, `models.html`) writes the wallet cards of Moonshot/Kimi and
OpenRouter and a "Local (MLX/Ollama)" card into the page (lines 237–241 and 454–523) and reads
`/providers/balances`, `/model-usage`, `/model-usage/stats`; the Kimi card shows "Could not fetch
balance". `/model-usage` (`model_usage.html`) reads the same usage routes and names no provider.
`/model-manager` (`models_manager.html`) edits the models.

1. **One page (3).** `/models` with tabs: Usage (the charts of both pages, each once), Pricing and
   balances, Manage (the Model Manager as it is). `/model-usage`, `/model-manager` and
   `/models/manager` redirect to their tab. One menu entry, "Models".
2. **Nothing written in (1).** Balance cards are drawn from what `/providers/balances` answers: one
   card for each provider in the answer, none for a provider that is not configured; a provider
   that cannot be read says so once. Prices and model names come from the API (which reads
   `aria_models/models.yaml`); no provider or model name is left in the template or its script.
   If `/providers/balances` itself names providers that are not in `models.yaml`, report it: do
   not change `models.yaml`.
3. The menu group "Settings" holds Models, Security and Soul & Identity: propose one better name
   in the report (the lead decides); do not rename it.

**Rules for pages.** No new `innerHTML` with server data. Every figure is the API's or "not available".
**Read first.** The three templates, `src/web/app.py` (`NAVIGATION`, redirects), the providers and
model-usage routers, the web tests of the files you change, `tests/unit/test_web_navigation.py`.
