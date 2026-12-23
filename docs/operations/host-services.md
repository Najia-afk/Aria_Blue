# Host services: MLX and optional Ollama

The default catalog selects one MLX server for sentiment and semantic embeddings on Apple Silicon. Ollama is an optional alternative for hosts without MLX. The selected model IDs are in `task_models` in `aria_models/models.yaml`; LiteLLM reads each model's configured endpoint. Ollama is available on macOS and Linux, while MLX requires Apple Silicon and macOS 15 or later.

| Server | What Aria uses it for | Without it |
|---|---|---|
| MLX server (Apple Silicon) | Sentiment and semantic embeddings; both models load in one server | Recall is skipped and semantic writes are refused while the endpoint is unavailable; sentiment uses the configured fallback |
| Ollama (optional) | Sentiment and embeddings when selected in `task_models`; also available to the Ollama skill | Those selected tasks need an available endpoint |

The MLX server uses port 8080. A new settings file puts Traefik on 8088 (`TRAEFIK_HTTP_PORT`). An older file may still say 8080: on a host that runs both, give one of them another port.

The units of the host services exist in a portable form: `python3 deploy/templates/render.py --out <folder>` renders the launchd and systemd units of `deploy/templates/` into a folder. The plists under `deploy/mac/` belong to the NAS installation.

## Ollama on macOS (persistent auto-start)

This section describes the optional host-native macOS setup; Compose also defines an optional
`local-models` profile for containerized Ollama. Docker `restart:` policies do not manage a
host-native Ollama process. Use `launchd` (not `systemctl`) for its auto-start and auto-restart.

1. Create `~/Library/LaunchAgents/com.<user>.ollama.plist` (replace `<user>` in the label and in the three paths):

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.<user>.ollama</string>

  <key>ProgramArguments</key>
  <array>
    <string>/opt/homebrew/bin/ollama</string>
    <string>serve</string>
  </array>

  <key>EnvironmentVariables</key>
  <dict>
    <key>OLLAMA_HOST</key>
    <string>0.0.0.0:11434</string>
  </dict>

  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>

  <key>WorkingDirectory</key>
  <string>/Users/<user></string>
  <key>StandardOutPath</key>
  <string>/Users/<user>/Library/Logs/ollama-launchd.out.log</string>
  <key>StandardErrorPath</key>
  <string>/Users/<user>/Library/Logs/ollama-launchd.err.log</string>
</dict>
</plist>
```

2. Load and start the job:

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.<user>.ollama.plist
launchctl enable gui/$(id -u)/com.<user>.ollama
launchctl kickstart -k gui/$(id -u)/com.<user>.ollama
```

3. Verify:

```bash
launchctl print gui/$(id -u)/com.<user>.ollama | grep -E 'state =|program ='
curl -sS http://localhost:11434/api/tags
curl -sS http://localhost:8000/api/status/ollama
```

4. Disable/remove the macOS launchd job later (if needed):

```bash
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/com.<user>.ollama.plist
launchctl disable gui/$(id -u)/com.<user>.ollama
```

## Host-native Ollama on Linux

For persistent auto-start:

```bash
python3 deploy/templates/render.py --out ~/aria-host-units --platform systemd
```

The renderer prints the exact copy and `systemctl --user` commands. Ollama must be bound to `0.0.0.0:11434` and start with `OLLAMA_HOST=0.0.0.0:11434 ollama serve`.

## Containerized Ollama

For a Docker-only Linux or Windows clone, Compose defines the `local-models` profile with
`aria-ollama` and `aria-ollama-models`. LiteLLM can use the container endpoint
`http://aria-ollama:11434` via `OLLAMA_API_BASE`; other consumers use `OLLAMA_URL`.
Choose endpoints for the actual deployment and follow [deploy.md](deploy.md#deploying-code-changes)
when changing a running stack rather than recreating services blindly.

The pull job reads the selected Ollama models from `models.yaml`; with the default MLX selections it
does not download models. Enable the examples and change `task_models` first when choosing Ollama.

## MLX server (Apple Silicon)

On Apple Silicon, the default MLX-VLM server loads both the catalog-selected sentiment model and embedding model. Its OpenAI-compatible endpoint is configured by `MLX_API_BASE`. Installation, launchd rendering and verification: [deploy/mac/MLX_SETUP.md](../../deploy/mac/MLX_SETUP.md).

## Ollama alternative

For a host without Apple MLX, uncomment the Ollama examples under `models`, then set `task_models.sentiment` to `ollama_sentiment` and
`task_models.embedding` to `ollama_embedding` in [`aria_models/models.yaml`](../../aria_models/models.yaml).
The full steps for a new installation are in the [quick start](quickstart.md#local-models). To use an Ollama server on the host,
point `OLLAMA_API_BASE` and `OLLAMA_URL` at it. On a running host, restart the affected services during a maintenance window.
Switching embedding spaces also requires a planned vector migration; existing vectors are not interchangeable.
