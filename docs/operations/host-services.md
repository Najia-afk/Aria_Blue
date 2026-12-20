# Host services: Ollama and MLX

Two model servers can run on the host, outside Docker. Ollama is available on macOS and Linux; MLX is macOS/Apple-Silicon only. Both are optional, and the stack reaches each at the address `aria_models/models.yaml` gives it (`api_base`). macOS launchd and Linux systemd templates are supported.

| Server | What Aria uses it for | Without it |
|---|---|---|
| Ollama | Embeddings: semantic memory and recall. The embedding model is named in `aria_models/models.yaml`; pull it once with `ollama pull <model>` | Recall is skipped, and a semantic write is refused until the server answers |
| MLX server (Apple Silicon) | Sentiment, nothing else | Sentiment is scored by the built-in lexicon |

The MLX server's port, 8080, is also the default of `TRAEFIK_HTTP_PORT`: on a host that runs both, give one of them another port.

The units of the host services exist in a portable form: `python3 deploy/templates/render.py --out <folder>` renders the launchd and systemd units of `deploy/templates/` into a folder. The plists under `deploy/mac/` belong to the NAS installation.

## Ollama on macOS (persistent auto-start)

In this stack, Ollama is host-native on macOS (not a Docker Compose service), so Docker `restart:` policies do not manage it.
Use `launchd` (not `systemctl`) for auto-start and auto-restart.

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

4. Linux persistent auto-start:

```bash
python3 deploy/templates/render.py --out /tmp/aria-host-units --platform systemd
```

The renderer prints the exact copy and `systemctl --user` commands. Ollama must be bound to `0.0.0.0:11434` and start with `OLLAMA_HOST=0.0.0.0:11434 ollama serve`.

For a Docker-only Linux or Windows clone, start the `local-models` profile instead:

```bash
OLLAMA_URL=http://aria-ollama:11434 \
OLLAMA_API_BASE=http://aria-ollama:11434 \
docker compose -f stacks/brain/docker-compose.yml --profile local-models up -d aria-ollama aria-ollama-models litellm
```

This starts Ollama and pulls `nomic-embed-text` plus `qwen2.5:0.5b` into a named Docker volume.

5. Disable/remove later (if needed):

```bash
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/com.<user>.ollama.plist
launchctl disable gui/$(id -u)/com.<user>.ollama
```

## MLX server (Apple Silicon)

Optional. On macOS with Apple Silicon a local MLX server can classify sentiment; nothing else is routed to it. The stack reads the model and host address from [`aria_models/models.yaml`](../../aria_models/models.yaml). Installation, start command and launchd agent: [deploy/mac/MLX_SETUP.md](../../deploy/mac/MLX_SETUP.md).
