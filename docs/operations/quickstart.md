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
| `git` | to get the files. Nothing else for the installer; the way by hand also needs `make`, `bash` and `python3` |
| An OpenRouter key | free, see below. Not needed when a graphics card of your own does the thinking |

## The short way: the installer

It looks at your computer, says which models fit, asks what you want, and starts her. It needs only Docker.

**Windows**, in PowerShell:

```powershell
git clone https://github.com/Najia-afk/Aria_Blue.git aria
cd aria
powershell -ExecutionPolicy Bypass -File install.ps1
```

**macOS and Linux**, in a terminal:

```bash
git clone https://github.com/Najia-afk/Aria_Blue.git aria
cd aria
./install.sh
```

A page opens in your browser. It asks four things: which models she thinks with ([Local models](#local-models)), which extras you want, your OpenRouter key, and your name. What fits your computer is already chosen. Press *Install*: it writes the settings file `stacks/brain/.env`, builds, starts her, and shows a button to the chat when she is ready.

The page exists only while the installer waits for you. It answers on this computer only, and it never shows a key that is already saved. Without a screen, or if you like it better, the same questions come in the terminal: `install.ps1 -Terminal`, `./install.sh --terminal`. `install.ps1 -Check` and `./install.sh --check` only say what fits; they change nothing.

Run it again whenever you want other models or extras: the page then shows what you have. Your secrets, your ports and her memories stay.

Then go on with [your first chat](#your-first-chat). The rest of this page explains the same steps by hand.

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

## The path by hand

You need this only without the installer. On Windows, install WSL 2, switch on "WSL integration" in Docker Desktop, and type the commands in the Ubuntu window, with the folder inside Ubuntu (`~/aria`). Small tools: on a Mac `xcode-select --install`; on Ubuntu `sudo apt install git make python3 python3-venv`.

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

She needs one model to think and one small model to **search her memories by meaning**. What runs where is a *setup*. The installer offers the ones that fit your computer; by hand, write the name after `ARIA_MODEL_SETUP=` in `stacks/brain/.env`, and the containers it needs after `COMPOSE_PROFILES=`.

| Setup | She thinks with | Memory and mood | Needs | `COMPOSE_PROFILES` |
|---|---|---|---|---|
| `openrouter-mlx` | free cloud models | a small server on the Mac: [MLX_SETUP.md](../../deploy/mac/MLX_SETUP.md) | a Mac with an Apple chip, an OpenRouter key | none |
| `openrouter-ollama` | free cloud models | Ollama in a container | any computer, an OpenRouter key | `local-models` |
| `strata` | Qwen4 on your graphics card, no daily limit | the card, and Ollama in a container | an NVIDIA card with 12 GB (RTX 20 to 50), driver 580 or newer, 28 GB of memory for Docker, 60 GB of disk | `strata,local-models` |
| `openrouter-strata` | free cloud models; your card when they fail or the free requests of the day are used up | the card, and Ollama in a container | both of the above | `strata,local-models` |
| `own-server` | a model server you already run, on this computer or another one | your server, and Ollama in a container | its address; a model that supports tool calls | `local-models` |
| `openrouter-own-server` | free cloud models; your server when they fail or the free requests of the day are used up | your server, and Ollama in a container | both of the above | `local-models` |

With all but the first, set `OLLAMA_URL` and `OLLAMA_API_BASE` to `http://aria-ollama:11434`. The installer does all of this.

[Strata](https://github.com/Niko1221/Strata) is a free engine that shares a large model between the card and the memory of the computer. The first start downloads 28 GB: `docker logs -f aria-strata` shows how far it is. While she thinks, the card is busy; a game at the same time will be slow.

### A model server you already run

LM Studio, vLLM, llama.cpp, Ollama, a Strata of your own: whatever speaks the OpenAI protocol, on this computer, on a NAS or another machine in your network, or on a server you rent. Choose *A model server you already run* in the installer, write its address, and press *Find its models* and *Test the model*. The test asks a question that needs a tool, because Aria works with tools and a model that ignores them is of no use to her.

- **The address** ends with `/v1`: `http://my-nas.local:1234/v1`, or its number in your network. For this computer write `localhost`; the installer turns it into `host.docker.internal`, the name containers know it by.
- **It must listen on the network**, not only on `127.0.0.1`, when it runs on another machine or on Linux. In LM Studio that is *Serve on Local Network*; for Ollama `OLLAMA_HOST=0.0.0.0`. Give it a key then: everybody in your network could use it.
- **Its context** must be large: her own prompt and her tools take 45,000 to 70,000 tokens. 128k is good, less than 64k does not work well. Ollama starts models with far less; set `OLLAMA_CONTEXT_LENGTH`.
- **A slow machine** answers slowly: the first answer reads her whole prompt, about 60,000 tokens. She waits up to ten minutes for a machine of yours; give her more on the Settings page (*Seconds a model at home may take*) when it needs longer; the next answers are much quicker, because the server remembers the prompt.
- **A NAS or mini PC without a graphics card:** llama.cpp in Docker (`ghcr.io/ggml-org/llama.cpp`), with `--ctx-size 131072 --parallel 1` and a key in `LLAMA_API_KEY`. What counts is how fast it *reads*: Aria's prompt is long and her answers are short. On a Core Ultra 7 the graphics built into the processor read about 120 tokens a second and wrote 8 (image `server-intel`, `--n-gpu-layers 99`, and `/dev/dri` as a device); the processor alone read 66 and wrote 20 (`--device none`). Larger batches (`--ubatch-size 2048`) read faster and then hung after 50,000 tokens, while the server still said it was well. The Vulkan image was no faster than the processor there. Measure on yours, with a prompt of full length. Ollama has no key of its own: use it only where nobody else is in the network.
- **Let the server keep her prompt.** Its start is the same in every new chat. With `--cache-disk` and a folder that stays, llama.cpp reads it once and takes it from the disk after that, also after a restart. Add `--checkpoint-min-step 1024`, or a part is read again.

By hand these are `OWN_MODEL_API_BASE`, `OWN_MODEL_NAME`, `OWN_MODEL_API_KEY`, `OWN_MODEL_CONTEXT` and `OWN_MODEL_VISION` in `stacks/brain/.env`. A second and a third server can be added on the Models page at any time, without the installer.

### Pictures

With Strata or a server of yours the installer asks whether she can look at pictures: what you send her, a screenshot, a chart. What it costs, and how she can *make* pictures: [pictures.md](pictures.md).

**Docker sees too little memory on Windows?** It gets half of the computer. More is one file, `%UserProfile%\.wslconfig`, with `[wsl2]` and `memory=48GB`; then `wsl --shutdown` and start Docker Desktop again. That stops every container for a moment.

Choose before you use her for long. Ollama and MLX make different number codes from a text, and codes of one kind cannot be compared with the other: after a change of that model, `scripts/reembed_vectors.py` makes them again. The model she *thinks* with can be changed at any time on the Models page.

*How far this was tested:* `strata` was installed from nothing and used on 24 December 2026, on Windows with an NVIDIA card of 12 GB: chat, tools, a work cycle, a roundtable, memory search. `own-server` was used on the same day with a separate Strata server at a network address. A model on a NAS (Intel Core Ultra 7, 64 GB, Qwen4 35B, added on the Models page) needed 15 minutes to read her prompt once; after that a new chat answered in 12 to 15 seconds, tools included. `openrouter-*` was tested without a key: the refusal, and the card stepping in. `install.sh` was tested on Linux up to the build, not on a Mac.

## Extras

Role play, public channels, market data and making pictures are parts you can leave out. Switch them on the Modules page (Agents, Models, *Modules*). Off means: their agents, tools and jobs rest, and everything they made stays. The model that draws, charts of the machine, traces and Tor are containers of their own: run the installer again for them.

## Where a setting comes from

1. The files of the product hold the defaults: `aria_models/models.yaml`, `aria_mind/AGENTS.md`, `aria_mind/cron_jobs.yaml`.
2. The installer writes your choice into `stacks/brain/.env`.
3. What you change in the dashboard is kept in the database and wins. The page marks it *edited* and has a button to go back to the file. An update of Aria does not overwrite it.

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
2. Your computer now has a name like `my-computer.tail1234.ts.net`. The middle part is your network's name. Write `tail1234` on the Settings page, *Name of your tailnet*, or `TAILNET_NAME=tail1234` in `stacks/brain/.env`.
3. Tell the front door, and open it for your own devices:

   ```bash
   docker compose -f stacks/brain/docker-compose.yml up -d --no-deps traefik
   tailscale serve --bg http://127.0.0.1:8088
   ```

   `8088` is `TRAEFIK_HTTP_PORT`: the web entrance on the Settings page.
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
| `port is already allocated` or `address already in use` | Another program uses 8000, 5050, 8088, 8443 or 8081 | Change the port in `stacks/brain/.env`: `ARIA_API_PORT`, `ARIA_WEB_PORT`, `TRAEFIK_HTTP_PORT`, `TRAEFIK_HTTPS_PORT` or `TRAEFIK_DASH_PORT`. Then `make down`, `make up`, and use the new number in the addresses. Once she runs, ports are changed on the Settings page |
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
