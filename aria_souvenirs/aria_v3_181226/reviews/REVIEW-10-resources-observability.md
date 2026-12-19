# Review 10 — Host resources and observability (2026-12-18)

1. Measured 14:26–14:50 UTC with a review session open: macOS "Memory Used" is 13.3 GiB of 16 (wired 4.6, app memory 6.5, compressed 2.2); cached files 2.1; free 0.1; swap 0.5 GiB.
2. The permanent Aria-related demand is 7.5–8.3 GiB: Docker VM 3.6–3.9, Docker Desktop helper apps 0.9, the MLX 4B model 2.6–3.4 (peak 6.4), Ollama 0.4. macOS itself asks for about 6 GiB and compresses it to about 4. The open session adds 4.7. Without a session this gives about 9–10.5 GiB used: the "10 GB".
3. "Only the embedding model runs" is not the case. The 4B MLX model scores sentiment 340–850 times a day (3.5 s each) and is the largest single item that can be given back.
4. The Docker VM is not too big, it is full: 33 MiB free inside, its 1 GiB swap 100% used, 86 GiB written to that swap in 17 days, one kernel OOM kill. Containers show 1.14 GiB resident and about 1.0 GiB more is swapped out. A VM that "shrinks" cannot return memory that is in use.
5. Recommendation: no runtime change is needed for memory. Move sentiment off the 4B model, stop the MLX server, then give the VM 3 GiB and 2 GiB of swap. Net permanent saving 1.6–2.4 GiB, and the swap pressure inside the VM ends. Separately, Docker Desktop is closed source with paid terms above a company size, so under Najia's licence rule the runtime to move to, in a planned window, is Colima (MIT) with the Docker Engine (Apache-2.0).
6. Monitoring: metric endpoints exist and nothing reads them; no time series is stored. Recommended: no new service; a one-minute launchd collector, one table (1,440 rows per day, under 30 MB in total), one page, one digest tool, alerts in the "Needs me" inbox, all driven by one catalogue file.

## Method and limits

- Read-only. Nothing was started, stopped, restarted or configured. No file was created except this report (no scratch files). No request was sent to the Aria API, the dashboard or the host-stats server. Model servers: `GET /api/ps`, `/api/version` (Ollama) and `/v1/models` (MLX) only.
- Host: `vm_stat`, `sysctl vm.swapusage`, `memory_pressure`, `top -l 1 -o mem`, `ps -axo pid,rss,command`, `footprint <pid>`, `vmmap --summary <pid>` (both work without sudo for the current user), `lsof -nP -iTCP -sTCP:LISTEN`, `launchctl list` and `print`, `socketfilterfw --getglobalstate` and `--listapps`. Docker: `docker info`, `stats --no-stream`, `inspect`, `system df -v`, `logs --since`, `events --since 96h --until 0s`. No `docker exec` except the database wrapper.
- Database: SELECT through the read-only wrapper. Three of those SELECTs used `pg_read_file` on `/proc/meminfo`, `/proc/vmstat`, `/proc/pressure/memory` and `/sys/fs/cgroup/memory.*`; this is how the inside of the Docker VM and the aria-db cgroup were seen without entering any container.
- Container environment: variable names only; values printed for eight non-secret settings (URLs, worker count, sentiment method). `.env` files were not read.
- Product facts were looked up today (section Sources). "Not confirmed" marks what could not be checked.
- Najia's two standing rules of 14:41 UTC are applied: every recommended tool, runtime, library and model must be open source, free and usable commercially (licences read today from each project's licence file); and every list, threshold and name must have one source. Section G4 shows both. The lead's correction about S-145 was checked against the code and the live database and is confirmed; section E1 gives the corrected chain.
- Limits of the numbers: six or more review agents were running. The split between wired, active, inactive and compressed moved by about 1 GiB within one minute; "Memory Used" stayed at 13.2–13.3 GiB. The state "no session open" could not be measured and is an estimate. Per-container swap inside the VM was not measured (it needs `cat /sys/fs/cgroup/memory.swap.current` in each container).

## A. Where the RAM goes

### A1. How macOS holds the 16 GiB (snapshot 14:27 UTC)

`vm_stat` counts pages of 16 KiB. Anonymous pages (432,271) plus file-backed pages (131,138) equal active + inactive + speculative exactly, so the table adds up.

| Activity Monitor name | Computed from `vm_stat` | Pages | GiB |
|---|---|---|---|
| App Memory | Anonymous pages − Pages purgeable | 426,887 | 6.51 |
| Wired | Pages wired down | 299,061 | 4.56 |
| Compressed | Pages occupied by compressor (they hold 364,498 pages = 5.56 GiB of data, ratio 2.5 to 1) | 143,744 | 2.19 |
| **Memory Used** | App Memory + Wired + Compressed | 869,692 | **13.27** |
| Cached Files | File-backed pages + Pages purgeable | 136,522 | 2.08 |
| Free | Pages free | 7,949 | 0.12 |
| Not counted by `vm_stat` | 1,048,576 − sum of the above | 34,413 | 0.53 |
| Total | `sysctl hw.memsize` | 1,048,576 | 16.00 |

Swap used: 536.8 MB of 2,048 MB (`sysctl vm.swapusage`). Page-outs counter 4,463,346 at 14:26 and 4,471,187 at 14:50 (+122 MB written in 25 minutes of review load). One minute earlier (14:26) the same computation gave wired 5.38, app memory 4.11, compressed 3.68, Memory Used 13.17, cached 2.08, free 0.22.

Plain words:
- **Wired**: memory that may not be moved or compressed: the kernel, drivers, and GPU memory in use. The MLX model sits here.
- **Active / inactive**: ordinary memory of programs and file cache, labelled by how recently it was touched. It is a recency label, not a consumer. The same pages move between the two all the time.
- **Compressed**: pages macOS squeezed to make room. 5.56 GiB of program data fits in 2.19 GiB here. Reading them back costs CPU, not disk.
- **Cached Files**: copies of files on disk. macOS drops them when a program needs memory, so they count as available. **Swap**: what no longer fits even compressed, written to the SSD.
- The home page "Host RAM" figure is a different formula: active + wired + compressed (`deploy/mac/host-stats-server.py:36-41`). It gave 12.17 GiB at 14:26 and 11.07 GiB at 14:27 with nothing changed, because "active" moves. `memory_pressure` reported "free percentage 41%" (55% for the lead a few minutes later): that figure counts everything reclaimable as free.

### A2. Who asks for the memory (same minute)

"Footprint" is what macOS charges to a process, including its compressed pages at their original size (`top -l 1 -o mem -stats pid,mem,cmprs` joined with `ps` for the command lines; sums per group).

| Group | Processes | Footprint GiB | Of which compressed | Resident GiB | Class |
|---|---|---|---|---|---|
| Docker VM `com.docker.krun` (up 16 d 20 h) | 1 | 3.61 (3.6–3.9 over the hour) | 1.35 | 2.47 (2.2–2.9) | permanent |
| Docker Desktop helpers: backend 0.24, idle builder `com.docker.build` 0.33, window and its helpers 0.25, `docker-agent` 0.04 | 10 | 0.87 | 0.31 | 0.66 | permanent |
| MLX server, Qwen3.5 4B, up 83 days | 1 | 2.61 (2.6–3.4; peak 6.36) | 0.09 | 2.46 | permanent |
| Ollama: `serve` 0.05 + runner with `nomic-embed-text` 0.35 | 2 | 0.39 | 0.10 | 0.33 | permanent |
| host-stats server, tailscaled | 2 | 0.04 | 0.03 | 0.02 | permanent |
| **Permanent, Aria-related** | 16 | **7.51** | 1.88 | 5.94 | |
| macOS user session (Finder, widgets, agents) | 246 | 2.12 | 1.99 | 1.59 | macOS |
| macOS system daemons | 237 | 1.74 | 1.29 | 1.01 | macOS |
| Kernel and drivers: wired 4.56 minus the MLX GPU memory 2.45 | — | about 2.1 | 0 | 2.1 | macOS (estimate) |
| **macOS itself** | 483 | **about 5.9** | 3.28 | about 4.7 | |
| VS Code remote server, Pylance (3.36 alone), Copilot runtime | 17 | 4.70 | 1.17–3.0 | 4.06 | session |
| **All** | 516 | **about 18.2** | | | |

Check against A1: 18.2 GiB asked − 3.37 GiB saved by compression (5.56 − 2.19) − 0.52 GiB in swap + 2.08 GiB file cache + 0.12 free = 16.5 GiB, against 16.0 installed. The 0.5 GiB gap is shared pages counted twice and two tools sampled seconds apart.

### A3. Why "10 GB used" is seen when nobody works on the machine

Take away the session (4.7 GiB asked, about 4 GiB resident): Memory Used falls from 13.3 to roughly 9–10.5 GiB (estimate; pages of other programs come back out of the compressor when there is room). That is: Docker Desktop about 4.5, MLX 2.6–3.4, Ollama 0.4, macOS 3–4 after compression. Nothing in that list is a leak. Three of the four are programs that reserve memory and keep it.

### A4. GPU memory of the two model servers

- MLX (`footprint 14010`, three readings): total 3,472 / 2,744 / 2,645 MB, of which "IOAccelerator (graphics)" 3,231 / 2,508 MB. That is the model weights and Metal buffers; the rest of the Python process is about 240 MB. `phys_footprint_peak` 6,361 MB. The wired figure of `vm_stat` moved with it (5.38 GiB when MLX was 3.47, 4.56 when it was 2.74), which is consistent with GPU memory being wired; this is not proven without sudo.
- Ollama runner (`footprint 3214`): 355 MB, of which 324 MB plain allocations and under 1 MB "IOAccelerator (graphics)", while `ollama ps` reports 578 MB and "100% GPU". The GPU share is not visible per process without sudo.
- The MLX log holds one crash: `[METAL] Command buffer execution failed: Insufficient Memory` on 2026-09-25 during a 38,667-token prompt (`/tmp/mlx_server.err`). Any long prompt sent to port 8080 can take the process to 6 GiB.

### A5. What can be given back, and by what action

| Action | GiB returned | Note |
|---|---|---|
| Stop the permanently loaded MLX model once sentiment no longer needs it (section E) | 2.6–3.4, and the 6.4 peak disappears | largest item; Najia's decision |
| Close the development or review session; do not run Pylance on this host | 4.7 while a session is open | habit, not a setting of Aria |
| Docker Desktop: close its window, switch off the Docker AI agent (`EnableDockerAI` is true), idle builder | up to 0.6, mostly already compressed (physical gain about 0.25) | whether the builder process can stay off without side effects: not confirmed |
| Call Ollama directly instead of through the LiteLLM proxy container | 0.14 resident inside the VM plus an unmeasured swapped share | decision; section C |
| Unload the embedding model between calls | 0.35 | not recommended; section E |
| Docker VM | 0 | it is full; see B |

## B. The Docker VM

### B1. Measured

- Docker Desktop 4.92.0 (released 2026-09-21), Engine 29.8.0, kernel 7.0.12-linuxkit. `settings-store.json`: `MemoryMiB 2048`, `Cpus 8`, `UseLibkrun true`, `UseVirtualizationFramework false`, `AutoStart false`. No swap or Resource Saver key is set, so defaults apply.
- Host side: `com.docker.krun` has a footprint of 3.6–3.9 GiB (`footprint 36506`: `phys_footprint` 3,764 and 3,859 MB) and 2.2–2.9 GiB resident, for a guest of 1.92 GiB. Why the process is charged about 1.7 GiB more than the guest size was not determined (HYPOTHESIS: buffers of the VM manager for file sharing and disk, or double accounting of the hypervisor mapping).
- Guest side (`pg_read_file('/proc/meminfo')`, 14:40 UTC):

| Guest figure | Value |
|---|---|
| MemTotal / MemFree / MemAvailable | 1,970 / 33 / 443 MiB |
| Program memory (AnonPages) | 1,121 MiB |
| File cache (Cached, includes 136 MiB of Postgres shared memory) | 550 MiB |
| Kernel slab | 163 MiB |
| SwapTotal / SwapFree | 1,024 MiB / 0.1 MiB (`/var/lib/swap` 100% used) |
| Swapped out since VM start (16.8 days) | 22.5 million pages = 86 GiB written, 75 GiB read back (5.1 GiB per day) |
| File pages evicted and read again | 1.18 billion pages = 4.4 TiB (3.1 MiB per second on average; 28 MiB per second during a 20 s sample under review load) |
| Kernel `oom_kill` counter | 1 (the 2026-12-13 kill of aria-api) |
| Memory pressure stall (`/proc/pressure/memory`) | 0.00 at the time; 315 s in total since start |

Reading: the containers need about 2.1 GiB of program memory (1.1 resident + 1.0 swapped) plus file cache, in a VM of 1.92 GiB. `docker stats` (sum 1,137 MiB) does not show the swapped part. The VM is not stalling at this moment, but it has no reserve: with its swap full, a container that reaches its limit is killed instead of swapped. aria-api is at 433 of 512 MiB.

### B2. What Docker Desktop offers today (looked up 2026-12-18)

- Latest release is 4.103.0 (2026-12-15, Engine 29.10.2). The host is eleven releases behind.
- "Docker VMM" (the setting in use here): since 4.86 it is Docker's own VM manager, no longer `libkrun`; it became generally available in 4.101.0 (2026-11-30). The host therefore runs a Beta build of it. The documentation states that it "returns idle memory to the host when containers aren't active", and that it "requires at least 4 GB of memory allocated"; with less, Docker Desktop asks and raises the allocation to 4 GB. Whether 4.92 already returns memory: not confirmed. On this host nothing is idle to return (33 MiB free in the guest).
- Apple Virtualization framework is the other choice on Apple Silicon; the documentation calls it stable and claims no memory return. Apple's own `container` documentation says the framework has only partial ballooning and that freed guest pages are not given back.
- Resource Saver stops the VM after 5 minutes without running containers. It never applies here: 11 containers always run.
- Swap inside the VM is a setting (default 1 GB). Memory limit default is 50% of host memory.
- The documentation says each VM manager keeps its own disk image and that images, containers and volumes of one are not visible in the other. The sentence stands in a Windows-oriented part of the page; for Mac it is not confirmed. Treat any switch of VM manager as a possible loss of access to the `brain_aria_pg_data` volume until proven otherwise.
- Licence: Docker Desktop is a closed-source product under the Docker Subscription Service Agreement. It is free for personal use, education, non-commercial open source and small businesses (fewer than 250 employees and less than 10 million dollars a year); government and larger commercial use need a paid subscription. The parts inside it that run containers (Engine, CLI, Compose) are Apache-2.0 and exist without it.

### B3. Alternatives, with licence class under Najia's rule

| Runtime (version found today) | Licence, class | Memory behaviour, per its own documentation | Compose, mounts | Risk for this stack | Verdict |
|---|---|---|---|---|---|
| Docker Desktop 4.103, Docker VMM | closed source, free below a company size, paid above: NOT acceptable as a recommendation | returns idle memory; minimum 4 GB allocation | native; VirtioFS | low, in place | rejected as a target; it is what runs today and may stay until the move |
| OrbStack 2.2.5 (2026-10-23) | closed source; free for personal non-commercial use only, $8 per user per month for any business use: NOT acceptable | "Memory is released when it's no longer used"; at most 8 GB by default | ships a Docker engine and Compose; VirtioFS | — | rejected: a commercial Aria would need the paid plan |
| Colima 0.10.3 (MIT) on Lima 2.3.1 (Apache-2.0) with Docker Engine, CLI and Compose (Apache-2.0) | PERMISSIVE | fixed VM size, set at start (`--memory`, default 2 GiB); no memory return documented | the same `docker compose`; virtiofs with the `vz` VM type | medium: new data store, so locally built images are rebuilt, digest-pinned images pulled again, the database restored from a dump; backup scripts must use the Colima Docker context or `DOCKER_HOST`; `host.docker.internal`, ports 80/443 and the internal sandbox networks to be tested (not confirmed in its documentation); start at login with `brew services start colima`; it can be installed beside Docker Desktop for the test | **the open-source target** |
| Podman 6.2.1 machine | Apache-2.0, PERMISSIVE | fixed `--memory` per machine | `podman compose` wrapper, compatibility with this file not confirmed; virtiofs | high: socket proxy, Traefik Docker provider and backup scripts expect Docker | second choice |
| Apple `container` 1.8.0 | Apache-2.0, PERMISSIVE | one small VM per container; freed pages are not returned; built for macOS 26 | no Compose found in its documentation | not usable: this host runs macOS 15.3.1, where containers cannot reach each other and extra networks do not exist | not now |

Rancher Desktop (Apache-2.0) also exists; it was not evaluated.

### B4. Plain answer

For memory, changing the runtime is not worth it. The memory that can be returned is outside the VM (MLX, sessions). Inside the VM the containers use more than it has, and no runtime shrinks below what is in use, so a VM of fixed size loses nothing here. Right-sizing is enough: free the MLX model first, then give the VM 3 GiB and 2 GiB of swap, measure for a week, and go to 4 GiB only if its swap stays more than half used.

For the licence rule, the answer is different: the only two products with "dynamic memory" are closed source with paid business terms and are rejected. The runtime that satisfies the rule is Colima with the Docker Engine. The move is a planned ticket (R10-15), not an emergency: Docker Desktop's published free tier covers businesses under 250 employees and 10 million dollars a year.

## C. Container limits: what "more dynamic" can mean

### C1. In plain words

- A **limit** (`mem_limit`, or `deploy.resources.limits.memory`) is a ceiling. It reserves nothing. Lowering a ceiling that is not reached saves no RAM. Its use is to decide who is stopped when memory runs out.
- A **reservation** (`mem_reservation`) is soft: when the VM is short, the kernel takes memory first from containers above their reservation. No container has one today.
- **`memswap_limit`** is RAM plus swap. Unset, Docker allows swap equal to the limit: every container shows `MemorySwap` = 2 × `Memory`. The swap they share is the VM's single 1 GiB file, which is full.
- **OOM score** (`oom_score_adj`) orders the victims. All are 0 today, so the kernel chooses by size, which points at aria-api and aria-db.
- All containers share the VM's fixed 1.92 GiB. Sum of limits: 4,480 MiB plus an unlimited browser, 2.3 times the VM.
- So "dynamic" can only be one of four things: (1) reservations, realistic ceilings and working swap inside the VM; (2) a VM that grows and shrinks (B2); (3) stopping what is idle; (4) fewer processes.
- On (3): the LiteLLM proxy is **not** idle. It carried 505 embedding and 324 sentiment calls today by 14:35 UTC (`litellm."LiteLLM_SpendLogs"` by day and model; 1,155 on 12-17, 1,623 on 12-15) and one OpenRouter call in four days. Reasoning calls go out from aria-api through the LiteLLM library, not through this container. Stopping the proxy today would stop embeddings and sentiment. The headless browser (37 MiB idle, one job a day at 08:30 UTC) and the sandbox pair (4 MiB) are the real on-demand candidates, and they are small. On (4): aria-brain (49–59 MiB) overlaps with the engine; under review elsewhere.

### C2. Settings today and a proposal

Live values: `docker inspect --format '{{.HostConfig.Memory}} {{.HostConfig.MemoryReservation}} {{.HostConfig.MemorySwap}}'`. Usage: `docker stats --no-stream` at 14:26 UTC.

| Service | Compose setting and default | Live limit MiB | In use MiB | Proposed limit | Proposed reservation | Swap and OOM order |
|---|---|---|---|---|---|---|
| aria-api | `ARIA_API_MEM_LIMIT`, default `1g` | 512 | 433.5 (362 this morning) | 640 until section D is done, then 512 | 400 | no swap (`memswap_limit` = limit); protected |
| aria-db | `POSTGRES_MEM_LIMIT`, `512m` | 512 | 321.7 (peak 512.0, limit reached 201,171 times) | 768 | 384 | no swap; most protected (`oom_score_adj` −500) |
| litellm | `LITELLM_MEM_LIMIT`, `1024m` | 1,024 | 141.1 | 512 | 192 | swap allowed |
| aria-web | `ARIA_WEB_MEM_LIMIT`, `256m` | 256 | 106.9–127 | 256 | 128 | swap allowed |
| aria-brain | `ARIA_BRAIN_MEM_LIMIT`, `512m` | 512 | 48.6–59 | 192 | 64 | swap allowed |
| aria-browser | none | unlimited | 37.5 idle | 768 | 64 | first victim (+500) |
| aria-engine | `ENGINE_MEM_LIMIT`, `512m` | 512 | 22.7 | 128 | 32 | swap allowed |
| traefik | `TRAEFIK_MEM_LIMIT`, `512m` | 512 | 17.7 | 96 | 24 | protected |
| aria-sandbox | fixed `512m`, also `deploy.resources.limits.memory: 512M` | 512 | 3.1 | 256 | 16 | early victim (+300) |
| docker-socket-proxy | fixed `64m` | 64 | 3.0 | 64 | 8 | — |
| sandbox-egress | fixed `64m` | 64 | 0.9 | 32 | 8 | — |
| Sum | | 4,480 + unlimited | 1,137 | 3,712 | 1,320 | |

- Where the live values come from: the containers carry the Compose labels project `brain`, config file `stacks/brain/docker-compose.yml`, working directory `stacks/brain`, no explicit env file. Compose therefore reads `stacks/brain/.env`. aria-api runs with 512 MiB while the file's default is `1g`, so `ARIA_API_MEM_LIMIT` is set there (value not read). `.env.example:294` and `ENV.md:332` say `512m`; the three places should agree.
- Documentation drift found on the way: `OLLAMA_MEM_LIMIT` and `OLLAMA_CPU_LIMIT` exist in `.env.example` and `ENV.md` and no service uses them; `ENV.md:324` describes `ARIA_BRAIN_MEM_LIMIT` as the engine's; `deploy/README.md` lists 14 services including an Ollama container.
- The proposal gives the kernel an order of sacrifice; its ceilings (3,712 MiB) exceed a 3 GiB VM by a quarter, which the reservations (1,320 MiB) and the swap absorb. It is drawn from one afternoon and one known peak. It must not be applied before a week of data.

### C3. What to measure for a week before applying it

Per container and per minute: memory in use, peak (`memory.peak`), swap (`memory.swap.current`), limit events (`memory.events`), restart count, OOM flag. For the VM: MemAvailable, SwapFree, the `oom_kill` and `pswpout` counters. The week must contain a browser job, a nightly test run, a backup at 03:15 local, a weekly job (Sunday or Monday) and one dashboard session with the heavy pages. Rule for each ceiling: weekly peak × 1.3, rounded up to 32 MiB; reservation: the median.

### C4. Postgres in 512 MiB, and the API workers

`SHOW` through the wrapper (`pg_settings`): all defaults.

| Setting | Live | Comment |
|---|---|---|
| `shared_buffers` | 128 MB | reasonable for 512–768 MiB; database is 2,023 MB, buffer hit ratio 87.4% since statistics began |
| `effective_cache_size` | 4 GB | wrong for this container; the planner assumes a cache that does not exist. Set about 384 MB (reload only) |
| `work_mem` | 4 MB | keep; 35 temporary files (219 MB) in total, not a problem |
| `maintenance_work_mem` | 64 MB | keep; raise per session for a vector index rebuild |
| `max_connections` | 100 | 29 open, 23 idle. aria-api alone may open 38 (`db/session.py:61-86`: pools 10+20 and 3+5). Set 40 and smaller pools (restart) |
| `max_parallel_workers_per_gather` | 2 | the container has 1 CPU and 64 MiB of `/dev/shm`; set 0 (reload only) |
| `jit` | on | off saves memory and time on short queries (reload only) |

The aria-db cgroup: 333 MiB in use, of which program memory 120, shared memory 136, file cache 189 (`memory.stat`); its peak equals the limit and the limit was hit 201,171 times without a kill. It is reclaiming its own file cache constantly, which matches the 4.4 TiB of re-read pages in B1.

Uvicorn: `API_WORKERS=1` live (Compose default 1). `src/api/entrypoint.sh` falls back to 2 if the variable is missing. Keep 1: a second worker would double a 360 MiB baseline, and WebSocket locks are per process (`ENV.md:146`). Make the script's fallback 1 as well.

## D. Why aria-api grows

| Observation or cause | Evidence | Status |
|---|---|---|
| Baseline about 360 MiB after 3.5 days | one process holds the API, the chat engine, the LLM gateway, 316 tools, the sentiment scorer and three clean-up loops; the image imports `litellm` 1.82, `openai`, `numpy`, `scipy`, `scikit-learn`, `tiktoken`, `tokenizers`, `strawberry-graphql` (`stacks/brain/locks/aria-api.txt`) | process content VERIFIED; share per library HYPOTHESIS |
| 362 → 433 MiB today and no fall afterwards | lead's and REVIEW-5 figures; 433.5 MiB at 14:26 | VERIFIED |
| Large responses built in memory, pages that poll | `/memory-library` 1.17 MB, `/sentiment` 511 KB every 30 s (REVIEW-5 Performance) | sizes VERIFIED; their share of the rise HYPOTHESIS |
| Python and glibc keep freed memory; one arena per thread, 23 threads | general behaviour of CPython on glibc | HYPOTHESIS for this process |
| Requests that live for minutes hold their context | log line at 14:26 UTC: `Slow request: POST /api/engine/chat/sessions/<id>/messages took 982630.7ms` | VERIFIED |
| Embedding cache as Python float lists, 14 MiB now, 48 MiB full | REVIEW-3 section 5, `memory_cache.py:127` (`maxsize=2000`) | size VERIFIED offline |
| `_latency_samples` grows without bound | `llm_gateway.py:113, 510`; about 32 bytes per call, 1,000 calls a day | VERIFIED and negligible |
| No swap to fall back on | `MemorySwap` 1,024 MiB is configured, the VM's swap is full | VERIFIED |
| Up to 38 database connections | `db/session.py`; each idle backend costs memory in aria-db, not here | VERIFIED in code |

What to measure: The process's own cgroup files (`memory.current`, `memory.peak`, `memory.swap.current`, `memory.events`) and RSS (`psutil` is in the image), once a minute, stored with the samples of section G. The API can read these files itself; no exec is needed. Per endpoint: RSS before and after each response larger than 200 KB, written by the existing `aria.perf` slow-request logger. On demand only: a `tracemalloc` top-ten behind an admin route, off by default.

Cheap mitigations:
- Bounded structures: trim `_latency_samples`, cap `_executed_cache` by bytes, store embeddings as `array('f')` (REVIEW-3 ticket 14). VERIFIED sizes, up to about 40 MiB. Paginate or stream the two large responses and stop polling in hidden tabs (REVIEW-5 ticket 14). HYPOTHESIS for the size of the effect.
- `MALLOC_ARENA_MAX=2` in the service environment. HYPOTHESIS; measure a week before and after.
- A memory watchdog in the API: above 85% of the limit for 10 minutes and no turn running, exit cleanly so that Docker restarts it between jobs. A planned 15-second restart replaces an OOM kill in the middle of a job. The check must be visible as an alert, otherwise it hides a leak. A fixed daily restart window is a weaker form of the same; use it only if the watchdog is not built.

## E. The local model servers

### E1. What each sentiment method calls (code read today)

| Method | Code | Calls | Server |
|---|---|---|---|
| `semantic` | `EmbeddingSentimentClassifier` (`aria_skills/sentiment_analysis/__init__.py:186-345`) | `POST {LITELLM_URL}/v1/embeddings`, then `POST http://aria-api:8000/api/memories/search-by-vector` with `category=sentiment_reference` | Ollama `nomic-embed-text` through the LiteLLM proxy |
| `llm` | `LLMSentimentClassifier` (`:350-415`) | `POST {LITELLM_URL}/v1/chat/completions`, model from `profiles.sentiment` = `qwen3.5_mlx` (`aria_models/models.yaml:65-90`) | MLX 4B on host port 8080 through the proxy |
| `lexicon` | `SentimentLexicon.score` | none | in process |

`SENTIMENT_METHOD=auto` (live): semantic, then llm, then lexicon (`src/api/sentiment_autoscorer.py:456-545`), every 60 s, for every user and assistant message including Aria's own scheduled sessions. Seven days: 3,628 `llm`, 5 `lexicon`, 0 `semantic`. `model_usage`: 3,633 MLX calls, average 3,492 ms. The MLX log counts 28,440 requests since 2026-09-25, all from 127.0.0.1, 336–854 a day in the last nine days: about 30 minutes of GPU time a day.

The corrected chain (the brief attributed this to the filtered-search defect S-145; that is not the cause, verified here):
1. The scorer does use the skill's two classifiers (`sentiment_autoscorer.py:348-378`). For each message it first asks for an embedding, which succeeds (LiteLLM logged 28 embedding and 27 chat calls in the same 15 minutes: one of each per message).
2. The reference lookup is then sent with raw `httpx` and without an `X-API-Key` header (`__init__.py:270-279`). The memories router requires the key (`src/api/main.py:644`, `auth.py:68`); the key is set in the container and `ARIA_API_URL` is not, so the call goes to `http://aria-api:8000/api/memories/search-by-vector` and is refused with 401. The code turns any answer but 200 into an empty list and returns `None` (the lead points to REVIEW-1 finding 10 for the same pattern). VERIFIED in code and configuration; the 401 itself was not observed because the API writes no access log (`entrypoint.sh` passes `--no-access-log` when `LOG_FORMAT=json`) and no request to the API was allowed here.
3. The scorer then falls to `llm`, the MLX 4B model. So each message costs one unused embedding and one 3.5 s generation.
4. S-145 does not apply to this query. For `category = 'sentiment_reference'` the planner uses the category index and an exact sort (`EXPLAIN`: Bitmap Index Scan on `idx_semantic_category`, then Sort, then Limit) and returns 7 of 7 rows. All 369 reference rows have a vector, a valence and an emotion; the response carries them under `metadata`, the key the classifier reads.
5. What happens once the key problem is fixed: the classifier will decide for **every** message. For 40 recent unrelated memories the similarity to the nearest references was 0.59–0.85 (lowest of the top seven 0.588), and the threshold `min_similarity` is 0.40 (`__init__.py:213`). The threshold never filters, so the LLM step would never run and the method would have no "cannot decide" case. That frees the 4B model at once, and it makes the quality check of E4 a precondition, not a formality.
The class also bypasses `api_client` and calls the API over HTTP from inside the API process, which is outside the five-layer method.

### E2. Ollama

- Installed 0.17.7 (Homebrew); current release v0.40.24. Not needed for memory; an upgrade belongs in a window. launchd plist `com.najia.ollama`: one variable, `OLLAMA_HOST`. `OLLAMA_KEEP_ALIVE`, `OLLAMA_MAX_LOADED_MODELS`, `OLLAMA_NUM_PARALLEL` are not set; the server log shows the effective defaults 5 minutes, 0 (automatic, up to 3) and 1.
- Memory: `serve` alone 46–48 MB; with `nomic-embed-text` loaded the runner adds 355 MB (`ollama ps` says 578 MB). With 500–960 calls a day the model is reloaded before five minutes pass during most of the day.
- Keeping the 274 MB model warm is the right trade: 0.35 GiB against a reload on the next call, and the embedding timeout in `.env.example` is 2.5 s, which a cold load can exceed and turn into a fallback. Add `OLLAMA_MAX_LOADED_MODELS=1` only if a second model is introduced and must not sit beside the first.

### E3. MLX

- What loads it permanently: launchd `com.aria.mlx-server` with `RunAtLoad` and `KeepAlive`, command line `mlx_lm.server --model mlx-community/Qwen3.5-4B-MLX-4bit --host 0.0.0.0 --port 8080`. The server loads the model at start and has been up 83 days.
- Idle unload: the current `mlx_lm/server.py` (main branch, read today; latest package 0.32.2 of 2026-10-16, installed 0.31.0) has no idle-unload or keep-alive argument and no API key option. Its default host is 127.0.0.1 and it prints "not recommended for production as it only implements basic security checks" at start. Wrappers that start `mlx_lm.server` on demand and stop it after inactivity exist (`mlx-serve` on PyPI, MIT, default 10 minutes; found by search, not evaluated, not recommended here). The Ollama FAQ now mentions an MLX engine inside Ollama; using it for this model is not confirmed.
- Network: `lsof` shows `*:8080` (MLX), `*:11434` (Ollama) and `*:8888` (host-stats); none has credentials. The macOS application firewall is on; `--listapps` shows no rule for the Homebrew Python 3.14 binary or for `/opt/homebrew/bin/ollama`. Whether another machine on the LAN can connect was not probed and is not confirmed. If it can, one long prompt costs 6 GiB (A4). Containers reach these servers through `host.docker.internal`, and the MLX log shows every request arriving from 127.0.0.1, so binding to 127.0.0.1 should keep Aria working (to be verified in the ticket). `tailscaled` runs in userspace mode; whether tailnet peers are forwarded to localhost ports depends on the tailnet policy and was not checked.

### E4. Alternatives for sentiment, and the cost of each

| Option | Change | Memory after | Calls | Open question |
|---|---|---|---|---|
| A. Embedding classifier decides | the reference lookup becomes an ORM query inside the API (no HTTP, no key); the threshold is calibrated on stored labels; lexicon stays as fallback; no LLM | MLX gone: −2.6 to −3.4 GiB | one embedding per message, the call that is already made today | the threshold 0.40 passes everything (E1 point 5); 369 references, none added since 2026-03-14 |
| B. 0.5B model through Ollama | point `profiles.sentiment` at `sentiment_tiny` (`ollama/qwen2.5:0.5b`, 397 MB on disk, already installed); idle unload after 5 minutes comes with Ollama | about −2 GiB while loaded, −2.6 to −3.4 when idle | 340–850 a day | JSON reliability and quality of a 0.5B model; second model beside the embedding model |
| C. Small trained classifier | logistic regression on the embedding, trained on the 50,256 stored labels; `scikit-learn` is already in the image; a file of a few hundred KB | same as A | one embedding per message | one-off embedding of the training set (about 25 minutes) |

Recommendation, keeping Najia's decision (local models for embeddings and sentiment): A first, with B as the fallback for messages A cannot decide, then stop the MLX agent. C only if A's agreement is too low. Also decide whether Aria's own scheduled sessions need sentiment at all; they are most of the messages. All three options use only what is already installed, and all of it is permissive: Ollama (MIT), `nomic-embed-text` weights (Apache-2.0), `qwen2.5:0.5b` weights (Apache-2.0), scikit-learn (BSD-3-Clause); the MLX side that is being retired is also clean (mlx and mlx-lm MIT, Qwen3.5-4B weights Apache-2.0).

Precisely what lets sentiment run without a permanently loaded 4B model: (1) make the reference lookup succeed (E1 point 2); (2) calibrate the similarity threshold so that "cannot decide" exists; (3) pass the quality check below; (4) set `SENTIMENT_METHOD=semantic`, or keep `auto` with `profiles.sentiment` pointing at the 0.5B Ollama model for the undecided remainder; (5) unload the MLX agent. No change to vector search is involved.

Quality check before switching: take 500 stored messages with their `llm` result (`sentiment_events` joined to `session_messages`, stratified by label), run the candidate offline, and compare. Proposed pass marks: label agreement at least 85%, valence correlation at least 0.7, share of "cannot decide" under 20% after calibration, and a hand check by Najia of 50 messages where the two disagree. Store the result as a souvenir.

## F. Observability review

### F1. What exists and what produces data today

| Piece | What it produces | Who reads it | State |
|---|---|---|---|
| aria-api `/metrics` (`Instrumentator`, `main.py:469`) and `/api/metrics` (`main.py:554`) | HTTP, skill (`aria_skills/base.py:35-52`) and gateway counters, in process memory | nobody | produced, never scraped, lost at each restart |
| `aria_engine/metrics.py` | about 38 counters, gauges, histograms | nobody | `start_metrics_server` is never called; port 8081 in aria-engine is the health server with `/health` only (`entrypoint.py:154-173`); the Prometheus job `aria-engine:8081/metrics` would get 404 |
| Prometheus v2.51.0, Grafana 11.4.0, pgAdmin (profile `monitoring`), Jaeger (profile `tracing`) | — | — | not running; the volumes `prometheus_data` and `grafana_data` no longer exist, so no history survives; current upstream versions are 3.17.0 and 13.4.0 |
| `prometheus-alerts.yml` | five rules | — | `alertmanagers.targets: []`, so alerts went nowhere even when it ran; the disk rule needs a node exporter that was never deployed |
| Tracing (`aria_engine/tracing.py`) | spans when `OTEL_EXPORTER_OTLP_ENDPOINT` is set | — | variable not set in aria-api or aria-engine; SDK and exporter are not in the lock files (only `opentelemetry-api`): dead code in production |
| `com.aria.host-stats` (`deploy/mac/host-stats-server.py`) | `GET /stats` on port 8888, all interfaces, `Access-Control-Allow-Origin: *`: RAM by the formula of A1, swap, disk `/`, SMART; five subprocesses per request | API `GET /host-stats` (`health.py:151-163`), called by the home page and `/operations/health/` every 30 s | live value only; nothing stores it; its log paths are in `/tmp` and do not exist |
| Compose health checks | 9 of 11 containers (not the sandbox pair) | `docker ps`; `depends_on` | `scripts/health_watchdog.sh` exists and is not scheduled (no launchd agent, no crontab) |
| `heartbeat_log` (25,521 rows, 9.7 MB, 140 rows a day) | one row per cron run from the scheduler (`scheduler.py:961-980`), plus `healthy` beats from `aria_engine/heartbeat.py` and `aria_mind/heartbeat.py` | `/heartbeat` (last 100), `/operations` | "Work Cycle": 11,780 `error`, 4,508 `success`; `details` holds only model, tokens and cost, never the reason |
| `aria_engine.cron_jobs` | `last_status`, `last_error`, `last_run_at`, run, success and fail counters | `/operations/cron/` without `last_error` (REVIEW-5) | no `last_success_at`; six jobs `failed` now, five of them with the quota message |
| `model_usage` (184,884 rows), `skill_invocations` (184,054), `activity_log` (18,228), `rate_limit_windows` (35,302) | per call | `/model-usage`, `/skill-health` | latency is cumulative (REVIEW-3 finding 7); failures not shown |
| `performance_log` (11 rows, last 2026-03-10), `rate_limits` (0 rows) | — | `/performance`; `/rate-limits` redirects | dead pages |
| `litellm."LiteLLM_SpendLogs"` | 134,084 rows, 289 MB, third largest relation | nobody | grows by about 1,200 local calls a day; no retention |
| Container logs | `json-file`; rotation 50 MB × 5 on aria-api, aria-engine, aria-web only | `docker logs` | 4.3 MB a day in total (browser 1.56, engine 0.93, litellm 0.66, api 0.62, socket proxy 0.42): unrotated logs grow about 1 GB a year; file sizes inside the VM are not readable from the host |
| API access log | none (`--no-access-log` with JSON logging) | — | no record of who called what and with which status |
| Host logs | `~/Library/Logs/ollama-launchd.err.log` 63.5 MB and `.out.log` 17.4 MB, `/tmp/mlx_server.err` 6.8 MB | nobody | no rotation; the MLX log is in `/tmp` and is lost at reboot |
| Backup logs | `aria_vault/backups/launchd.out.log` (307 warning or error lines in its history: 199 "litellm database backup failed or database missing", 72 "not synchronized to NAS", 20 rsync failures), `nas.out.log`, a `.nas-verified` marker per run | nobody | last night: local run 03:17, "NAS delivery verified for 13 run(s)" at 04:02 local; launchd last exit code 0 for both jobs |
| Docker events | in memory | nobody | no `oom`, `die` or `restart` event in 96 h; the kill of 12-13 is no longer recorded by Docker (container recreated 12-14); only the VM counter remembers it |

### F2. Questions the operator could not answer today

| Question | Today | Source in the design of G |
|---|---|---|
| Memory per container over time | no | collector: `docker stats`, plus the API's own cgroup files |
| Host memory by consumer over time | no | collector: `vm_stat`, grouped `ps`, footprints |
| When did the quota run out and what failed because of it | only as text in `cron_jobs.last_error`, shown nowhere | alert rule on gateway cooldown and on `last_error`; REVIEW-3 tickets 1 and 3 |
| Which job has not succeeded in 24 h | derivable by hand from `heartbeat_log` | `last_success_at` on `cron_jobs`, alert rule |
| Is last night's backup verified | only by reading a log on the host | collector reads the `.nas-verified` marker and the launchd exit codes |
| Requests and tokens per job per day | per model yes (1,032 calls and 55.2 million tokens on 12-17), per job no | REVIEW-3 ticket 3 (class in session metadata) |
| Disk growth | no | collector: `df`, `docker system df`, database size |
| OOM kills and restarts | no | collector: restart count, OOM flag, health; API reads the VM `oom_kill` counter |
| Did the nightly tests run any test | no | job-specific rule on the result of `Nightly Tests` |

## G. A light design

### G1. Three options

| | 1. Prometheus + Grafana again | 2. Single-binary time-series store | 3. No new service |
|---|---|---|---|
| What runs all day | two containers, limits 512 MiB each in the Compose file; typical idle use of a setup this small is 250–450 MiB together (general experience; not measured here, not confirmed by a source today) | one process, e.g. VictoriaMetrics single node (v1.158.0, Apache 2.0), tens of MiB for this load (not measured), plus a scrape configuration | nothing: one script that runs for about three seconds each minute |
| Where it lives | inside a VM whose swap is full | on the host (a native macOS build was not confirmed) or in the VM | host script, Postgres table, existing API and dashboard |
| Fits the five layers | no: a second store with its own query language and login | no: same | yes: collector → admin-key API route → ORM → table → `api_client` → skill |
| Answers the job questions of F2 | no; they are rows in Postgres, not metrics | no | yes, same place |
| Lets Aria see her footprint | needs a new skill that speaks PromQL | same | one small tool |
| Work | fix dead scrape targets, alert routing, dashboards, upgrade two major versions | new configuration and dashboards | one script, one table, one route, one page |
| Licence class | Prometheus Apache-2.0 (permissive); Grafana AGPL-3.0 (copyleft: usable as a separate unmodified service, its code and dashboards' code must not be copied into Aria, and AGPL duties apply if it is modified and offered over a network) | Apache-2.0 (permissive) | only what Aria already contains: Python standard library (PSF), PostgreSQL (PostgreSQL licence), FastAPI and SQLAlchemy (MIT), Chart.js (MIT) |

Recommendation: option 3. The missing data is about 20 numbers a minute; the rest of the missing answers are already in Postgres and only need rules and a page. Keep the Compose definitions of option 1 for a debugging day, or remove them (ticket R10-14).

### G2. The collector and the table

- One catalogue file is the single source for everything tunable: `aria_mind/resources.yaml`, in the style of `models.yaml` and `cron_jobs.yaml`. It holds the sampling interval, the two retention periods, the consumer groups (name, label, colour, process-name pattern), the series shown on the page (label, unit, colour), and the alert rules (key, label, severity, threshold, duration). The API loads it, validates it and serves it as `GET /resources/meta`; the collector fetches its part from the API and keeps the last copy for when the API is down; the page and the tool read labels, colours, thresholds and lists from the responses. No container name, agent name, threshold or count is typed in a template, a skill or a document. The idea of declarative alert rules is taken from Prometheus rule files; no code is copied.
- `deploy/mac/resource-collector.py`, standard library only, started by launchd agent `com.aria.resource-collector` (run and exit, like the backup jobs). It replaces the always-on host-stats server and closes port 8888.
- Each run: `docker stats --no-stream`, one `docker inspect` for limit, restart count, OOM flag and health of whatever containers exist, `vm_stat`, `sysctl vm.swapusage`, `ps` grouped by the catalogue's consumer groups, Ollama `/api/ps` and MLX `/v1/models` (up, loaded size), `df`, the newest backup directory's `.nas-verified` marker, launchd exit codes of the backup jobs. Every fifth run: `top -l 1` for footprints.
- It posts one JSON document of about 1.5 KB to `POST /api/admin/resources/samples` with the admin key, read from `stacks/brain/.env` by key name as `scripts/aria_backup.sh` already does. If the API does not answer, the sample goes to a local spool file capped at one day and is sent later.
- On ingest the API adds what only it can see: its own cgroup figures, and the guest's `MemAvailable`, `SwapFree`, `oom_kill`, `pswpout` (it already reads `/proc/meminfo` in `health.py:43-70`).
- One table, `aria_data.resource_samples`: `ts`, `res` (`m` minute, `h` hour), eight typed host columns (used, wired, compressed, swap, page-outs, VM available, VM swap free, disk free) and one `detail` JSONB (per container: memory, limit, CPU, restarts; per consumer: MiB; per model server: up, loaded).
- Size: 1,440 rows a day. At about 0.9 KB per row with its index: 1.3 MB a day. Clean-up rule: minute rows are kept **14 days** (about 20,000 rows, under 20 MB); each hour is folded into one `h` row with minimum, average and maximum, kept **13 months** (24 rows a day, about 0.7 MB a month, 9 MB in all). Steady state under 30 MB in a database of 2,023 MB. These sizes are estimates; check `pg_total_relation_size` after the first week. The folding and deleting run in the API's existing hourly clean-up loop.
- Readers: one dashboard page `/resources` (server-rendered, Chart.js: host by consumer, each container against its limit, VM available and swap, disk, open alerts; 24 hours from minute rows, longer ranges from hour rows; no polling in a hidden tab), and one tool, `resource_digest`, declared only in `aria_skills/health/skill.json` and served through `api_client`: about 400 characters with host used and free, the three largest consumers, containers above the catalogue's warning share of their limit, VM swap free, disk free and open alerts. One call instead of many. Which agents get the tool follows from the agent registry, not from a name in code.

### G3. Alert rules, evaluated by the API on each sample

The thresholds below are the proposed first values of the catalogue file, not constants in code.

| Rule | Condition | Data |
|---|---|---|
| Quota exhausted | gateway cooldown active, or a `cron_jobs.last_error` with the quota message since the last success | gateway state (REVIEW-3 ticket 1), `cron_jobs` |
| Job not succeeded | enabled job without success for 24 h (8 days for weekly jobs) | `last_success_at` (new column) |
| Backup not verified | at 05:00 local no `.nas-verified` marker for today's run, or a non-zero launchd exit code | collector |
| Container near its limit | above 85% of the limit in 10 consecutive samples | samples |
| Restart or OOM | restart count rises, OOM flag set, health not `healthy` in 3 samples, or the VM `oom_kill` counter rises | collector, API |
| Swap growth | host swap above 1.5 GiB or +500 MB in an hour; VM swap free under 10% for 30 minutes (true today) | samples |
| Disk | host data volume under 20 GB free (94 GB free today); database +10% in a week | collector |
| Model server down | Ollama or MLX not answering in 3 samples; any embedding fallback | collector, `model_usage` |
| Nightly tests empty | the `Nightly Tests` result reports zero collected tests or a non-zero return code | `cron_jobs` |
| Collector silent | no sample for 5 minutes | API loop |

State lives in one small table (key, severity, opened, last seen, resolved, one-line summary, evidence) so that one condition is one entry, not one per minute.

Where an alert goes: first the "Needs me" inbox and the header badge proposed in REVIEW-5 (tickets 2 to 4); the home status is then derived from open alerts instead of the literal "ONLINE". Because the operator is often away, one push channel is worth adding, with its address and token in `.env` under names such as `ALERT_PUSH_URL` and `ALERT_PUSH_TOKEN`, never in code. Under the licence rule the choices are:
- **E-mail** through Najia's existing mailbox with an app password, sent by Python's standard `smtplib`: no new software. Recommended default.
- **ntfy** (dual-licensed Apache-2.0 or GPLv2, so the permissive licence can be chosen): a plain HTTP POST to a topic, phone apps exist. Self-hosting is free; the hosted ntfy.sh allows use without an account under rate limits, and its terms read today contain no ban on commercial use (not a guarantee). Acceptable as the second channel.
- Rejected: Pushover (closed, paid per platform), Telegram (closed hosted service; the existing bot code may stay unused), hosted Healthchecks.io (paid plans; its server is BSD-3-Clause and could be self-hosted). A rule cannot report that the whole Mac is off. The check must live on another machine Najia owns: a scheduled job on the NAS that requests the API health URL and sends the same e-mail when it fails twice. No third party is needed.

### G4. Licences and single source of truth

Licences of everything this review recommends or relies on (licence files read today, URLs in Sources):

| Component | Use here | Licence | Class |
|---|---|---|---|
| Colima; Lima; Docker Engine, CLI, Compose | target container runtime (R10-15) | MIT; Apache-2.0; Apache-2.0 | permissive |
| Ollama; `nomic-embed-text`; `qwen2.5:0.5b` | embeddings; sentiment fallback | MIT; Apache-2.0 weights; Apache-2.0 weights | permissive |
| scikit-learn, psutil | option C of E4; RSS self-report | BSD-3-Clause | permissive |
| PostgreSQL, pgvector | samples and alerts tables; reference lookup | PostgreSQL licence | permissive |
| FastAPI, SQLAlchemy, PyYAML, Chart.js, Traefik | route, ORM, catalogue loader, page, proxy (all present) | MIT | permissive |
| Python standard library (`smtplib`, `http`, `tracemalloc`) | collector, e-mail, diagnostics | PSF licence | permissive |
| ntfy (optional) | second push channel | Apache-2.0 or GPLv2 at the user's choice | permissive |
| LiteLLM library (present) | model calls from the API | MIT outside its `enterprise/` directory, which has a commercial licence | open core: acceptable only while no enterprise feature is used; none is |

Rejected or not recommended because of the rule: Docker Desktop (closed source, paid above a company size; it is the current runtime, which is why R10-15 exists and why this review no longer proposes to upgrade it), OrbStack (free for personal use only), Pushover, Telegram, hosted Healthchecks.io. Grafana (AGPL-3.0) is allowed only as a separate unmodified service and is not part of the recommendation. Development tools seen on the host (VS Code server, Pylance, Copilot, Tailscale) are not part of Aria and are not recommended by this review.

Single source for each fact in the proposed design:

| Fact | Single source | Read by |
|---|---|---|
| Interval, retention, consumer groups, series, alert rules, thresholds | `aria_mind/resources.yaml` | API (`/resources/meta`), collector, page, digest tool, generated documentation |
| Container list and each live limit | Docker, as reported by the collector | page and rules; nothing lists container names |
| Limits and reservations as configured | `stacks/brain/docker-compose.yml` with `.env`; the table in `ENV.md` generated from it | Docker; documentation |
| Models, sentiment method and thresholds | `aria_models/models.yaml` (`profiles.sentiment`) | scorer, classifier, LiteLLM configuration, the MLX and Ollama launchd agents' model names |
| Tool list | `aria_skills/health/skill.json` | tool registry, prompts |
| Job list and last success | `aria_mind/cron_jobs.yaml`, `aria_engine.cron_jobs` | alert rules, page |

The feature is one module: one router, one ORM model group, one `api_client` section, one tool in an existing skill, one template, one host script with its plist. Removing it touches no other code.

Where the current system breaks the rule in this area (findings, VERIFIED by reading):
- Host-stats port typed twice (`deploy/mac/host-stats-server.py:135`, `src/api/routers/health.py:156`); fallback totals of 16 and 500 GB typed (`host-stats-server.py:51, 92-93`); home status literal (`src/web/templates/index.html:175`). aria-api memory default in three places with two values (`docker-compose.yml:594` `1g`; `.env.example:294` and `ENV.md:332` `512m`); worker default 1 in `docker-compose.yml:497` and 2 in `src/api/entrypoint.sh:24`.
- Log rotation typed three times and missing eight times (`docker-compose.yml:122-126, 480-484, 598-602`). The monitored service list is typed in `src/api/config.py:57-79` and again as `ARIA_SERVICE_CMD_*` variables (`docker-compose.yml:533-546`); it still names Grafana and Prometheus, REVIEW-5 saw three tiles always offline on home, probably these.
- The MLX model name and port live in the plist (`deploy/mac/com.aria.mlx-server.plist:15`) and in `aria_models/models.yaml:80-81`. Sentiment constants: `aria_skills/sentiment_analysis/__init__.py:212-213` (7 neighbours, threshold 0.40), `:275` (category), `:380` (emotion list in the prompt; the references also use a ninth label, `assertive`); `src/api/sentiment_autoscorer.py:32-36` (interval, batch, timeouts), `:503` (provider guessed from the text "mlx"), `:505` (output tokens fixed at 50).
- Alert threshold of 512 MB typed in `stacks/brain/prometheus-alerts.yml:14`, unrelated to any container limit; scrape target `prometheus.yml:36` points at an endpoint that does not exist. Pool and cache sizes as constants (`src/api/db/session.py:63-64, 82-83`; `aria_engine/memory_cache.py:127-129`); retention as constants (`scripts/aria_backup.sh:201`, `src/api/routers/admin.py:28`).
- Two version strings for one engine (`aria_engine/entrypoint.py:162` "2.0.0", `tracing.py:54` "3.0.0"); "Services (14 total)" typed in `deploy/README.md:22` while 11 run.

## What is fine and should be left alone

- Ollama with the embedding model kept warm: 0.39 GiB for 500–960 calls a day. One uvicorn worker.
- The sandbox network design, the socket proxy and the egress proxy: 7 MiB together.
- Log rotation on the three busiest Aria containers (50 MB × 5), and log volume in general: 4.3 MB a day.
- The backup chain since 2026-12-13: dump, `gzip -t`, SHA-256 comparison on the NAS, marker file, seven-day local rotation. It only lacks a reader.
- Health checks on nine containers; `restart: unless-stopped` everywhere. Digest-pinned images and the Compose file as the single description of the stack.
- macOS: 2 GiB of file cache and 2.2 GiB in the compressor are normal use of a 16 GiB machine, not waste. Host swap of 0.5 GiB after 83 days of uptime is low.
- The existing tables `cron_jobs`, `heartbeat_log`, `model_usage`: they already hold most of what the alert rules need. `performance_log`, `/performance` and `/rate-limits` are dead and can go, but that is REVIEW-5 and REVIEW-6 territory.

## Proposed tickets

In the order I would do them. None of them depends on S-145 (see E1).

### No-regret now

**R10-01 — Resource collector, samples table and ingest route** (M; no decision; needs one aria-api restart)
- Problem: no stored time series of memory per container or per host consumer (F2); the "10 GB" question took a full review to answer.
- Change: G2, with `aria_mind/resources.yaml` as the single source of intervals, retention, groups and series. Files: `aria_mind/resources.yaml`, `deploy/mac/resource-collector.py`, `deploy/mac/com.aria.resource-collector.plist`, `src/api/db/models.py`, new `src/api/routers/resources.py`, `src/api/main.py`, `aria_skills/api_client/__init__.py`, retire `deploy/mac/host-stats-server.py` and point `health.py:151` at the newest sample.
- Gain: every later ticket is measured before and after. RAM: none (minus one 4 MiB server and one open port). Risk: low; 1,440 inserts a day. Depends on: nothing.
- Verify: 1,440 rows after 24 h; table size against the estimate; the home widget shows the same value twice in a row. Rollback: unload the agent, keep the table.

**R10-02 — Sentiment without the 4B model** (M; Najia approves the quality check result)
- Problem: 3,628 of 3,633 sentiment events in 7 days used the MLX model. The embedding classifier never decides because its reference lookup is sent without the API key and the 401 is read as "no references" (E1); the filtered-search defect S-145 is not involved.
- Change: do the reference lookup in the API through the ORM (no HTTP, no key); move `top_k`, the similarity threshold, the reference category, the method order and the scorer's interval, batch and timeouts into `profiles.sentiment` of `aria_models/models.yaml` (today they are constants in two files); calibrate the threshold; run the quality check of E4; then set the method to semantic with lexicon fallback, or with the 0.5B Ollama model as second step. Decide the scope (skip Aria's own scheduled sessions). Files: `aria_skills/sentiment_analysis/__init__.py`, `src/api/sentiment_autoscorer.py`, `src/api/routers/memories.py`, `aria_models/models.yaml`, `stacks/brain/.env.example`, tests.
- Gain: none by itself; it makes R10-03 possible and removes 30 minutes of GPU time a day. Risk: medium, sentiment values change. Depends on: nothing.
- Verify: method counts in `sentiment_events` for 48 h; agreement figures stored. Rollback: `SENTIMENT_METHOD=llm`.

**R10-03 — Stop the permanently loaded MLX server** (S; **Najia's decision**; no window)
- Problem: 2.6–3.4 GiB held for 83 days, peak 6.36 GiB, one Metal out-of-memory crash, port 8080 open without credentials.
- Change: unload `com.aria.mlx-server` and keep the plist in `deploy/mac/` as the way back; mark `qwen3.5_mlx` as not routed in `models.yaml`; update `MODELS.md` and `deploy/mac/MLX_SETUP.md`.
- Gain: 2.6–3.4 GiB, most of it wired. Risk: low once R10-02 holds. Depends on: R10-02.
- Verify: collector shows the MLX consumer at 0 and wired about 2.5 GiB lower; no `mlx` rows in `model_usage`. Rollback: load the agent again (model load takes seconds).

**R10-04 — Bind host services to 127.0.0.1** (S; no decision; three agents restart for seconds)
- Problem: MLX, Ollama and host-stats listen on all interfaces without credentials (E3). The API (8000), the dashboard (5050) and the Traefik dashboard (8081) are also published on all interfaces beside 80 and 443.
- Change: `--host 127.0.0.1` for MLX while it still runs; `OLLAMA_HOST` on loopback after a test that containers still reach it through `host.docker.internal`; decide which of 8000, 5050, 8081 need more than `127.0.0.1:` in the Compose `ports`. Files: both plists, `stacks/brain/docker-compose.yml`, `ENV.md`.
- Gain: no stranger can load a model or read host figures. Risk: low to medium (reachability from containers). Depends on: nothing.
- Verify: `lsof` shows `127.0.0.1:`; embedding calls keep succeeding in `LiteLLM_SpendLogs`. Rollback: previous plist.

**R10-05 — Alert rules, inbox entries, `/resources` page and digest tool** (M; Najia confirms e-mail as the push channel)
- Problem: quota exhaustion, four nights of empty tests, a broken NAS backup and months of failing jobs were all in the data and reached nobody.
- Change: G3, rules and thresholds read from `aria_mind/resources.yaml`; the page and the tool take labels, colours and lists from the API response; push by e-mail with the standard library; the health check on the NAS. Files: `src/api/routers/resources.py`, `src/api/db/models.py` (alerts, `last_success_at`), `aria_engine/scheduler.py`, `src/web/templates/resources.html`, `index.html`, `base.html`, `src/web/app.py`, `aria_skills/health/skill.json` and its code, `aria_skills/api_client/`.
- Gain: the nine questions of F2 answered on one page; Aria reads her footprint in one call. Risk: low; too many alerts if thresholds are wrong. Depends on: R10-01; REVIEW-5 tickets 2–4; REVIEW-3 ticket 1.
- Verify: stop the collector for 6 minutes on purpose and see one alert open and close. Rollback: feature flag on rule evaluation.

**R10-06 — aria-api memory guard** (M; no decision)
- Problem: 433 of 512 MiB, no swap behind it, one OOM kill on 12-13; growth does not fall back (D).
- Change: self-report of cgroup figures; bounded structures; `MALLOC_ARENA_MAX=2`; clean exit between turns above 85% for 10 minutes; smaller database pools; entrypoint worker fallback 1. Files: `src/api/main.py`, `src/api/db/session.py`, `src/api/entrypoint.sh`, `aria_engine/llm_gateway.py`, `memory_cache.py`, `tool_registry.py`, `stacks/brain/docker-compose.yml`.
- Gain: up to about 40 MiB and a planned restart instead of a kill. Risk: medium (a restart at a bad moment). Depends on: R10-01; REVIEW-3 ticket 14 and REVIEW-5 ticket 14 carry the cache and page parts.
- Verify: a week of the aria-api line on `/resources`. Rollback: remove the variable and the guard flag.

**R10-07 — Development sessions on the production host** (S; Najia's habit)
- Problem: one open session asks for 4.7 GiB; Pylance alone 3.4 GiB; 122 MB went to swap in 25 minutes of reviews.
- Change: exclude `aria_memories`, `aria_souvenirs`, `aria_vault` and virtual environments from Python analysis in the workspace settings, or work from another machine against a clone. Files: `.vscode/settings.json`, `CONTRIBUTING.md`.
- Gain: 2–3 GiB while a session is open (HYPOTHESIS). Risk: none. Verify: session consumer on `/resources`. Rollback: remove the settings.

**R10-08 — Logging hygiene** (S; applies at the next recreate of each container)
- Problem: eight containers without rotation (about 1 GB a year together); 81 MB of Ollama logs; the MLX log in `/tmp`; no API access log.
- Change: one shared `logging` block in Compose for all services; rotate host logs in the collector's daily run; move MLX and collector logs to `~/Library/Logs`; an access log line with method, path, status and duration from the existing perf middleware. Files: `stacks/brain/docker-compose.yml`, plists, `src/api/main.py`.
- Gain: bounded disk; the 401 of E1 would have been visible. Risk: low. Verify: `docker inspect` shows the options on all 11. Rollback: revert the block.

**R10-09 — Postgres settings that need no restart** (S; no window)
- Problem: `effective_cache_size` 4 GB in a 512 MiB container, parallel workers with 1 CPU and 64 MiB `/dev/shm`, `jit` on (C4).
- Change: `ALTER SYSTEM` for the three values and a reload, recorded in `stacks/brain/init-scripts` or the Compose `command`. Gain: fewer bad plans and less re-reading; not a RAM saving. Risk: low. Depends on: nothing.
- Verify: `SHOW`; buffer hit ratio and the VM re-read counter over a week. Rollback: `ALTER SYSTEM RESET`.

### Needs a window (anything here restarts the Docker VM or the database)

**R10-10 — More memory and swap for the VM on the installed Docker Desktop** (S; **window and decision**; about 10 minutes of downtime)
- Problem: guest full, its swap exhausted, one OOM kill, 5 GiB a day written to swap (B1).
- Change: verify last night's backup and take a fresh dump; set the VM to 3 GiB and its swap to 2 GiB in the settings of the installed version; no upgrade and no change of VM manager (the product is not a target under the licence rule, and an upgrade would force 4 GB); confirm the `brain_aria_pg_data` volume before starting the stack; check that the runtime starts at login (`AutoStart` is false today: after a reboot the stack may stay down; whether a login item exists was not checked).
- Gain: the OOM risk and the swap writes end; with R10-03 done the host ends 1.6–2.4 GiB lower than today. Risk: low to medium. Depends on: R10-03 for the RAM, R10-01 for the before and after.
- Verify: guest `SwapFree` above 50% after a week; `com.docker.krun` footprint against guest use. Rollback: `MemoryMiB 2048`.

**R10-11 — Local calls without the proxy container; browser on demand** (M; **decision**)
- Problem: the LiteLLM proxy (141 MiB resident, unknown swap, a 289 MB log table) exists to forward about 1,200 local calls a day; the browser container idles for one job a day.
- Change: call Ollama from the API's embedding function directly, keep the catalogue in `models.yaml`; start the browser from the job that needs it through the socket proxy and stop it afterwards; add retention on `LiteLLM_SpendLogs` if the proxy stays. Files: `src/api/routers/memories.py`, `aria_skills/sentiment_analysis/`, `stacks/brain/docker-compose.yml`, `litellm-config.yaml`.
- Gain: 0.15–0.2 GiB resident in the VM plus swap. Risk: medium (two call paths change). Depends on: R10-02. Verify: embedding success rate. Rollback: start the containers again.

**R10-12 — Postgres settings that need a restart** (S; same window as R10-10)
- Change: `max_connections` 40, `shm_size` 128 MiB, review `shared_buffers` once the limit is 768 MiB. Risk: low. Verify: connections stay under 30. Rollback: previous values.

### Needs a week of data first

**R10-13 — Apply limits, reservations, swap rules and OOM order** (S; window for the recreate)
- Problem: ceilings 2.3 times the VM, none on the browser, no reservations, no order of sacrifice (C2).
- Change: the table of C2 corrected by the rule of C3; one default per limit, with the `ENV.md` table and the service list of `deploy/README.md` generated from the Compose file; remove the unused `OLLAMA_*_LIMIT` variables. Files: `stacks/brain/docker-compose.yml`, `.env.example`, `ENV.md`, `deploy/README.md`, a generator in `scripts/`.
- Gain: protection, not RAM: the database and the API are the last to be killed. Risk: medium if a ceiling is set below a real peak. Depends on: R10-01 plus seven days, R10-10.
- Verify: no limit events on `/resources` for a week. Rollback: previous values in `.env`.

**R10-14 — Decide the fate of the unused monitoring code** (S; **decision**)
- Change: either remove the Prometheus, Grafana, pgAdmin and Jaeger services, `prometheus.yml`, the alert file, the Grafana dashboards, `aria_engine/tracing.py`, the unexposed engine metrics and their entries in `src/api/config.py:57-79`, or keep them documented as "debugging profile, not production" with the scrape targets corrected (Grafana is AGPL-3.0: separate and unmodified only). Gain: one source of truth. Risk: low. Depends on: R10-05 working.

**R10-15 — Move the container runtime to open source: Colima with the Docker Engine** (M; **decision and window**; about one hour)
- Problem: Docker Desktop is closed source with paid terms above a company size and does not meet Najia's licence rule; the installed build is a Beta VM manager from September, eleven releases behind.
- Change: install Colima beside Docker Desktop; with Docker Desktop quit, start it with the `vz` VM type, virtiofs, the memory and swap proven in R10-10; build the local images, pull the pinned ones, restore last night's dump into a new volume; test `host.docker.internal` to Ollama, ports 80 and 443, the sandbox networks, the socket proxy and both backup scripts with the Colima Docker context; start at login with `brew services`; keep Docker Desktop installed and stopped for two weeks, then remove it. Files: `DEPLOYMENT.md`, `deploy/README.md`, `scripts/aria_backup.sh` (Docker context), the collector's group patterns in `aria_mind/resources.yaml`.
- Gain: the whole stack on permissive licences; Docker Desktop's helper apps (0.9 GiB asked) are replaced by Lima's host agent (size not measured). Risk: medium (data store migration, untested points above). Depends on: R10-10, R10-01, a verified backup.
- Verify: all health checks green, a backup run and a NAS verification under the new runtime, a week of samples. Rollback: stop Colima, start Docker Desktop; its volume is untouched.

## Decisions and windows needed from Najia

1. **Sentiment**: accept that the 4B model is replaced if the check of E4 passes, and say whether Aria's own scheduled sessions need sentiment at all (R10-02, R10-03).
2. **Stopping the MLX server**: yes or no once R10-02 holds. This is the 2.6–3.4 GiB.
3. **A maintenance window of about 30 minutes** for 3 GiB of VM memory, 2 GiB of swap and the Postgres restart settings (R10-10, R10-12). After R10-03, not before: today the host has no spare GiB to give. A second, shorter window after a week of data recreates the containers with the new limits (R10-13).
4. **Push channel** for alerts: e-mail (recommended) with ntfy as an option, and whether the NAS may run the outside health check (R10-05).
5. **LiteLLM proxy and browser**: keep as they are, or move to direct local calls and an on-demand browser (R10-11). **Monitoring leftovers**: delete or keep as a debugging profile (R10-14).
6. **Published ports**: which of 8000, 5050 and 8081 must be reachable from other machines (R10-04).
7. **Work habit**: review and development sessions on this Mac cost 4.7 GiB each time (R10-07).
8. **Container runtime**: agree to leave Docker Desktop for Colima and the Docker Engine, and when (R10-15). Its published free tier covers businesses under 250 employees and 10 million dollars a year, so there is no deadline; it does not meet the open-source rule.

## Sources

All accessed 2026-12-18.

- Docker Desktop, Virtual Machine Manager (Docker VMM since 4.86, idle memory return, 4 GB minimum, separate disk image per VMM): https://docs.docker.com/desktop/features/vmm/
- Docker Desktop release notes (4.103.0 of 2026-12-15; Docker VMM generally available in 4.101.0 of 2026-11-30; 4.92.0 of 2026-09-21): https://docs.docker.com/desktop/release-notes/
- Docker Desktop Resource Saver and settings (memory limit default 50% of host, swap default 1 GB, start at login): https://docs.docker.com/desktop/use-desktop/resource-saver/ , https://docs.docker.com/desktop/settings-and-maintenance/settings/
- Docker Desktop licence terms (free for personal use, education, non-commercial open source and businesses under 250 employees and 10 million dollars; paid otherwise): https://docs.docker.com/subscription/desktop-license/
- OrbStack settings (memory limit, release when unused), comparison page, Docker page, release notes (v2.2.5, 2026-10-23), pricing and licence FAQ: https://docs.orbstack.dev/settings , https://docs.orbstack.dev/compare/docker-desktop , https://docs.orbstack.dev/docker/ , https://docs.orbstack.dev/release-notes , https://orbstack.dev/pricing , https://docs.orbstack.dev/faq
- Colima README and FAQ (default 2 GiB, `--memory`, `vz`, Docker contexts, `brew services`), release v0.10.3: https://github.com/abiosoft/colima , https://github.com/abiosoft/colima/blob/main/docs/FAQ.md ; Lima v2.3.1: https://github.com/lima-vm/lima/releases/latest
- Licence files read today (path `LICENSE` unless noted) under https://github.com/ : `abiosoft/colima` (MIT), `lima-vm/lima`, `moby/moby`, `docker/cli`, `docker/compose`, `containers/podman`, `apple/container`, `prometheus/prometheus`, `VictoriaMetrics/VictoriaMetrics`, `jaegertracing/jaeger`, `rancher-sandbox/rancher-desktop` (all Apache-2.0), `ollama/ollama`, `ml-explore/mlx`, `ml-explore/mlx-lm`, `fastapi/fastapi`, `sqlalchemy/sqlalchemy`, `yaml/pyyaml`, `chartjs/Chart.js`, `traefik/traefik` (all MIT), `BerriAI/litellm` (MIT with a commercially licensed `enterprise/` directory), `grafana/grafana` (AGPL-3.0), `binwiederhier/ntfy` (Apache-2.0 or GPLv2, README section "License"), `healthchecks/healthchecks`, `scikit-learn/scikit-learn` (`COPYING`), `giampaolo/psutil` (BSD-3-Clause), `pgvector/pgvector`, `postgres/postgres` (`COPYRIGHT`; PostgreSQL licence)
- Model weights: `ollama show nomic-embed-text` and `ollama show qwen2.5:0.5b` (Apache-2.0); https://huggingface.co/mlx-community/Qwen3.5-4B-MLX-4bit , https://huggingface.co/nomic-ai/nomic-embed-text-v1.5 , https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct (all tagged apache-2.0); ntfy.sh terms: https://ntfy.sh/docs/terms/
- Podman `machine init` (`--memory`, providers), release v6.2.1: https://github.com/containers/podman/blob/main/docs/source/markdown/podman-machine-init.1.md.in , https://github.com/podman-container-tools/podman/releases/latest
- Apple `container` 1.8.0, README and technical overview (macOS 26, memory not returned to the host, macOS 15 network limits): https://github.com/apple/container , https://github.com/apple/container/blob/main/docs/technical-overview.md
- Ollama FAQ (`OLLAMA_KEEP_ALIVE`, `keep_alive`, `OLLAMA_MAX_LOADED_MODELS`, `OLLAMA_NUM_PARALLEL`, `OLLAMA_HOST`, MLX cache), release v0.40.24: https://docs.ollama.com/faq , https://github.com/ollama/ollama/releases/latest
- mlx-lm server source on main (argument list, default host, production warning) and package index (0.32.2, 2026-10-16): https://github.com/ml-explore/mlx-lm/blob/main/mlx_lm/server.py , https://pypi.org/project/mlx-lm/
- mlx-serve (MIT; on-demand loading around `mlx_lm.server`; found by search, not evaluated): https://pypi.org/project/mlx-serve/
- VictoriaMetrics single node, release v1.158.0: https://docs.victoriametrics.com/victoriametrics/single-server-victoriametrics/ , https://github.com/VictoriaMetrics/VictoriaMetrics/releases/latest ; Prometheus v3.17.0 and Grafana v13.4.0 (current releases; storage sizing formula): https://github.com/prometheus/prometheus/releases/latest , https://github.com/grafana/grafana/releases/latest , https://prometheus.io/docs/prometheus/latest/storage/
- ntfy (publish by HTTP, hosted or self-hosted): https://docs.ntfy.sh/ ; Pushover pricing: https://pushover.net/pricing ; Healthchecks.io pricing: https://healthchecks.io/pricing/
- Not confirmed today: typical RAM of Prometheus, Grafana and VictoriaMetrics at this scale; whether Docker Desktop 4.92 returns guest memory; whether the per-VMM disk image rule applies on Mac; LAN reachability of ports 8080, 11434 and 8888; `host.docker.internal` and ports 80/443 under Colima; a native macOS build of VictoriaMetrics; that the hosted ntfy.sh free tier may be used commercially without limit.
