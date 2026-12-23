# Quick start: from nothing to your first chat

This page takes you from an empty computer to a chat with Aria. You need no experience with servers. It is the one page that holds these steps; other pages point here.

> **Keep her at home.** The dashboard has no login. Whoever can open it can read your chats and give her work. Never make it reachable from the internet: no port forwarding on your router, no public server, no tunnel for everybody. With the settings of this page she answers only on your own computer.

Is Aria already running on this machine? Then do not use this page to change her: read [deploy.md](deploy.md).

## Before you start

| You need | How much |
|---|---|
| A computer | macOS, Linux, or Windows with WSL 2 |
| Memory | 16 GB in the computer, 8 GB of it for Docker. Docker Desktop: Settings, Resources, Memory. With 4 GB for Docker she can run, but it is tight |
| Disk | 20 GB free. This is an estimate: the programs take about 13 GB, building takes more, and her data grows |
| [Docker](https://docs.docker.com/get-started/get-docker/) | with Compose version 2. Docker Desktop has it |
| Small tools | `git`, `make`, `bash`, `python3`. On a Mac: `xcode-select --install`. On Ubuntu or in WSL: `sudo apt install git make python3 python3-venv` |
| An OpenRouter key | free, see the next part |

**On Windows**, install WSL 2 and Docker Desktop, and switch on "WSL integration" in Docker Desktop. Then open the Ubuntu window and type every command there. Keep the folder inside Ubuntu (`~/aria`), not under `/mnt/c`.

What she costs and what leaves your computer: [the README](../../README.md#what-it-needs-what-it-costs-where-your-data-goes).

## Get a key for the language model

Aria thinks with free language models. A service called OpenRouter gives access to them.

1. Make an account at [openrouter.ai](https://openrouter.ai/).
2. Open [Keys](https://openrouter.ai/settings/keys) and create a key. It begins with `sk-or-v1-`. Copy it now: it is shown once.
3. Treat it like a password.

OpenRouter counts requests. One request is one call to a model, and one answer in the chat can take several, because she uses tools and thinks again.

| Your account | Free requests a day | What that means |
|---|---|---|
| New, nothing bought | 50 | Enough to chat and to get to know her. Not enough for work on her own |
| 10 credits bought once (about 10 dollars, plus a fee) | 1,000 | Enough for her scheduled work. The free models still cost nothing per request |

The numbers are from the [OpenRouter FAQ](https://openrouter.ai/docs/faq), read on 23 December 2026. The count starts again at midnight UTC.

## The path

Type one command after the other.

**1. Get the files.**

```bash
git clone https://github.com/Najia-afk/Aria_Blue.git aria
cd aria
```

You see `Receiving objects: 100%`. From now on, stay in this folder.

**2. Make the settings file.**

```bash
make check-env
```

You see `Required secrets generated and written to .env`. The file is `stacks/brain/.env`. It holds passwords that were made for you. On Linux and WSL you may also see a line with `sudo chown`. Run that line once, or Aria cannot write her files.

**3. Put in your key.**

```bash
nano stacks/brain/.env
```

Find the line `OPEN_ROUTER_KEY=` and put your key after the `=`. While you are there, find the lines that begin with `ARIA_OPERATOR_` and write your name, time zone and languages: that is how she knows who you are. Save with Ctrl+O and Enter, leave with Ctrl+X.

**4. Check the file.**

```bash
make doctor
```

You see many lines that begin with `NOTE`; they are normal. No line may begin with `FAIL`. The doctor never shows your key.

**5. Start her.**

```bash
make up
```

The first time, this downloads and builds several gigabytes. How long it takes depends on your connection. At the end the lines say `Started` or `Healthy`.

**6. Look at the services.**

```bash
make ps
```

You see eleven services. After a minute or two they say `Up`, most of them `(healthy)`. `certs-init` is missing from the list: it does one job and stops.

**7. Ask the API and the database.**

```bash
curl -s http://localhost:8000/health
curl -s http://localhost:8000/health/db
```

The first answer holds `"status":"healthy"`. The second is long: it holds `"status":"ok"` and `"failed":[]`.

## Your first chat

Open <http://localhost:5050/chat/> in your browser, start a new chat and write: *Hello Aria, who are you and what can you do?* An answer means that everything works: the page, the API, the database and your key. Free models can be slow; give her a minute.

Then look around: <http://localhost:5050/> is the home page. On a new installation it shows a short list of what is set up.

## Let her work on her own

Aria decides herself what to work on and how. Her schedule gives her the moments to do it, and on a new installation all its jobs are **off**. That protects your free requests while you get to know her.

When you are ready, open Operations, then Cron jobs, and switch jobs on. Begin with `work_cycle`: it wakes her every 15 minutes to take the next step of a goal. You can give her a goal in the chat, or let her find her own. With 50 requests a day, leave the jobs off.

What each job does and when: [the list of jobs](../reference/jobs.md).

## Local models

This part is optional. She can chat without it. With it she can **search her memories by meaning**. Without it she keeps her chats, but she cannot save or find such memories, and pages about memory stay almost empty.

Choose before you use her for long. The two ways make different number codes from a text, and codes of one kind cannot be compared with the other.

**A Mac with an Apple chip:** one small server on the Mac runs both local models. Follow [MLX_SETUP.md](../../deploy/mac/MLX_SETUP.md). It needs macOS 15 and Python 3.14. No other setting changes.

**Linux, Windows, or a Mac with an Intel chip:** use Ollama, in a container. It is not switched on by default. Four changes make it work; do them before step 5, or run `make down` first:

1. Open `aria_models/models.yaml`. Find the two blocks `ollama_sentiment` and `ollama_embedding`. Remove the `# ` at the start of each of their lines, so that the names stand in the same column as the other models.
2. In the same file, near the top under `task_models`, write:

   ```yaml
   task_models:
     sentiment: ollama_sentiment
     embedding: ollama_embedding
   ```

3. Write the new list for the model gateway:

   ```bash
   python3 -m venv .venv
   .venv/bin/pip install pyyaml
   .venv/bin/python scripts/generate_litellm_config.py
   ```

   You see `Generated` and `5 model entries`.
4. In `stacks/brain/.env`, set both lines to the container:

   ```bash
   OLLAMA_URL=http://aria-ollama:11434
   OLLAMA_API_BASE=http://aria-ollama:11434
   ```

Then run `make up`, and after it `make up-local`, which starts Ollama and downloads the two models. Ollama may take up to 5 GB of memory more (`OLLAMA_MEM_LIMIT`).

*How far this was tested:* the settings, the generated list and the choice of the two models were checked on 23 December 2026. The download and the search with Ollama were not. If you try it, please tell us how it went.

## Telegram

This part is optional. You can write to her from your phone.

1. In Telegram, write to `@BotFather`, send `/newbot`, and copy the token it gives you.
2. Put it in `stacks/brain/.env` after `TELEGRAM_BOT_TOKEN=`.
3. Write any message to your new bot. Then open `https://api.telegram.org/bot<token>/getUpdates` in your browser, with your token in place of `<token>`. Find `"chat":{"id":` and copy the number behind it.
4. Put that number after `TELEGRAM_CHAT_ID=`. She reads messages from this one chat only.
5. Give the new values to the services:

   ```bash
   docker compose -f stacks/brain/docker-compose.yml up -d --no-deps aria-api aria-engine aria-brain
   ```

More: [configuration.md](configuration.md#telegram).

## Open her on your phone

This part is optional. [Tailscale](https://tailscale.com/) makes a private network between your own devices. Nobody else can enter it.

1. Install Tailscale on the computer and on the phone, with the same account.
2. Your computer now has a name like `my-computer.tail1234.ts.net`. The middle part is your network's name. Write it in `stacks/brain/.env`: `TAILNET_NAME=tail1234`.
3. Tell the front door, and open it for your own devices:

   ```bash
   docker compose -f stacks/brain/docker-compose.yml up -d --no-deps traefik
   tailscale serve --bg http://127.0.0.1:8088
   ```

   `8088` is `TRAEFIK_HTTP_PORT` in your settings file.
4. On the phone, open `https://my-computer.tail1234.ts.net/chat/` with your own names.

Never use `tailscale funnel`: it opens the page to the whole internet. Everybody you invite into your Tailscale network can open the dashboard too.

## Stop, update, remove

| You want to | Do this |
|---|---|
| Stop her, keep everything | `make down` |
| Start her again | `make up` |
| Save her data | `bash scripts/aria_export.sh --yes` writes one file into your home folder. More: [backups](backups-and-restore.md) |
| Update her | Save her data. Read [UPGRADING.md](../../UPGRADING.md). Then `git pull`, `make build`, `make down`, `make up` |
| Remove her | `bash scripts/aria_uninstall.sh` shows what it would remove. With `--yes` it removes the services, their images **and the database**. Then delete the folder |

## When something goes wrong

Look at the messages of one service first: `docker logs --tail 50 aria-api`. Other names: `aria-web`, `aria-engine`, `litellm`, `aria-db`.

| What you see | Why | What to do |
|---|---|---|
| `Docker daemon is not running` | Docker is installed, but not started | Start Docker Desktop, wait until it is ready, try again |
| `make doctor` says `FAIL OPEN_ROUTER_KEY` | The example text is still there | Put your own key on that line, step 3 |
| `port is already allocated` or `address already in use` | Another program uses 8000, 5050, 8088, 8443 or 8081 | Change the port in `stacks/brain/.env`: `ARIA_API_PORT`, `ARIA_WEB_PORT`, `TRAEFIK_HTTP_PORT`, `TRAEFIK_HTTPS_PORT` or `TRAEFIK_DASH_PORT`. Then `make down`, `make up`, and use the new number in the addresses |
| A service stops again and again, or `Exited (137)` | Docker has too little memory | Give Docker 8 GB, then `make down` and `make up` |
| `no space left on device` | The disk of Docker is full | `docker system df` shows what takes the space; `docker builder prune` frees what building left behind |
| `Permission denied` for `aria_memories`, on Linux or WSL | The containers write as user 1001, the folder belongs to you | `sudo chown -R 1001 aria_memories stacks/brain/secrets`, then `docker restart aria-api aria-engine` |
| `password authentication failed for user "admin"` | The settings file is new, but the database is from an earlier try and has the old password | Put the old file back. If there is nothing to keep: `docker compose -f stacks/brain/docker-compose.yml down -v` deletes the database, then `make up` |
| No answer in the chat, and the log says `401` | OpenRouter does not accept the key | Check it at OpenRouter and correct it. A changed setting arrives only with new containers: `docker compose -f stacks/brain/docker-compose.yml up -d --no-deps litellm aria-api aria-engine aria-brain` |
| No answer in the chat, and the log says `429` or `404` | `429`: the free requests of the day are used up, or too many came in one minute. `404` with "data policy": your privacy settings allow none of the free models | `429`: wait a minute, or until midnight UTC, or buy 10 credits once. `404`: look at [your privacy settings](https://openrouter.ai/settings/privacy). Some free models may use your text for training; decide if you want that |
| Nothing happens between your chats, or a memory page is empty | The jobs are off, or no local model runs. Both are normal at first | [Let her work on her own](#let-her-work-on-her-own), [Local models](#local-models) |

Still stuck? Open an [issue](https://github.com/Najia-afk/Aria_Blue/issues). Say which step, what you saw and which system you have. **Take keys and private text out first.**

## What the commands do

- `make check-env` runs `scripts/first-run.sh --auto`. It copies `stacks/brain/.env.example`, makes the secrets and does nothing when the file exists. `make env-init` is a second way to make the file.
- `make doctor` runs `scripts/aria_doctor.py`. What its words mean: [the operator's commands](../OPERATOR_COMMANDS.md#env-file).
- `make up` starts every service without a profile from `stacks/brain/docker-compose.yml`. It refuses when she already runs.
- `make help` lists all commands.

## Afterwards

| To | See |
|---|---|
| Understand settings and keys | [configuration.md](configuration.md) |
| See services and ports | [services.md](services.md) |
| Look at logs, health and the database | [runbook.md](runbook.md) |
| Give her the first identity files and working memory | [configuration.md, "Seeds"](configuration.md#seeds) |
| Change a running installation | [deploy.md](deploy.md) |

Charts of the machine and traces of requests are optional. Start them by name:

```bash
docker compose -f stacks/brain/docker-compose.yml --profile monitoring up -d --no-deps prometheus grafana pgadmin
docker compose -f stacks/brain/docker-compose.yml --profile tracing up -d --no-deps jaeger
```
