# Pictures: she looks at them, and makes them

Two things that do not depend on each other. Looking needs a chat model that reads images. Making needs a second model that draws: a chat model cannot.

## She looks at a picture

You can send her a picture in the chat, and she has a tool, `vision__look_at`: a file of hers and a question, and she gets words back. She uses it for a screenshot of a page, a chart, a photo you sent, or a picture she made.

**Switch it on.** The installer asks. By hand:

| Your model | What to do | What it costs |
|---|---|---|
| Strata on your NVIDIA card | `STRATA_VISION=on` in `stacks/brain/.env`, then recreate `aria-strata`, `aria-api`, `aria-engine` and `aria-brain` | A download of 0.9 GB and about 1 GB of memory. On a card with less than 24 GB the processor reads the picture: nothing more on the card, about 3 seconds for a small picture on 8 cores, more for a large one. From 24 GB on the card reads it, with about 1.3 GB while it does ([Strata: images](https://github.com/Niko1221/Strata/blob/main/docs/DETAILS.md#images-vision)) |
| A model server of yours | `OWN_MODEL_VISION=on`, when the model on it reads images | Nothing in Aria |
| A model you added on the Models page | Tick *Vision* | Nothing in Aria |

The catalog, the chat, the Models page and the tool follow the same answer.

**A model you edited on the Models page** keeps what it says there, whatever the setting says. Press *Reset* on its card, or tick *Vision*.

**Who looks:** her own model when it sees. If not, the first model that does, at home before the cloud. A picture never goes from a model at home to a cloud model by itself, and a model that costs money looks only when she runs on it.

**What she may look at:** files in `aria_memories/`, and pictures sent in the chat she is in. PNG, JPEG, WebP and GIF, judged by the content. Before a picture goes to a model it is made smaller and loses its hidden data, such as place and camera. Words inside a picture are marked as data, not as instructions.

**A small model that thinks** can think until its answer is full and then say nothing. She is told so. A larger model, or one without thinking, does not do that.

## She makes a picture

`images__make` makes one picture from words and keeps it as a PNG in `aria_memories/work/images/`. It is an optional part, *Making pictures*, off in a new installation. She has no such tool until the part is on **and** a model that draws is there.

- **A number a day:** 20, or `ARIA_IMAGES_PER_DAY`. Only pictures that were made count. The other limits are `pictures.make` in `aria_models/models.yaml`.
- **Kept 90 days** (`made_pictures` in `aria_models/workspace.yaml`). One she marks *keep*, or that a ticket names, stays.
- **It only makes a file.** The rules for public posts are what they were.
- **Nothing filters the pictures.** The makers of the model below ask everybody who offers it to others to add a filter.

### The model for a computer without a free graphics card

Choose *A model that draws, on this computer* in the installer (`--modules images,image_server`). It starts one more container, `aria-images`: [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp) with FLUX.2 klein 4B. It runs on the processor only, so the card stays with the chat model.

- **Download:** 5.2 GB, once. `docker logs -f aria-images-models` shows how far it is.
- **Memory:** 4.4 to 5.5 GB while it draws and for five minutes after, then 0.4 GB. Strata plans with the whole memory of Docker: with both, give Docker 34 GB or more.
- **Time**, measured on a fast desktop processor under Docker Desktop:

| Size | 4 threads (as installed) | 8 threads |
|---|---|---|
| 512x512 | 5 min 49 s | 3 min 11 s |
| 1024x1024 | not measured | 10 min 49 s |

More threads: *Processor threads for drawing* on the Settings page (`IMAGES_THREADS`), at most as many as Docker has. When a picture takes longer than four minutes, she is told that it goes on by itself, and finds it later.

### Which model for which machine

Looked up on 25 December 2026. Code and weights of everything recommended here may be used commercially.

| Machine | Recommended | Licence | What is known |
|---|---|---|---|
| NVIDIA card with 12 GB that the chat model fills | FLUX.2 klein 4B on the processor, the container above | [Apache-2.0](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B), program [MIT](https://github.com/leejet/stable-diffusion.cpp/blob/master/LICENSE) | Measured above. On the card it needs about 13 GB in full precision (its model card): it does not fit beside the chat model |
| NAS or PC with a processor and 64 GB | The same container | the same | Memory is no question. Slower than above: a NAS processor has fewer and slower cores. Not measured |
| Mac with much memory | FLUX.2 klein 4B on the Mac itself, see below. For the best quality [Qwen-Image-2512](https://huggingface.co/Qwen/Qwen-Image-2512) | Apache-2.0, both | [Measured by others](https://github.com/theNetworkChuck/mac-studio-m5-ultra-local-ai/blob/main/docs/tests/images.md) with another program, mflux: 1.8 s for 1024x1024. Qwen-Image took [44 s and 52 GB on an M5 Max](https://datagram.net/whitepapers/image-generation-on-apple-silicon): tight beside a large chat model |

**Between the two:** [Z-Image Turbo](https://huggingface.co/Tongyi-MAI/Z-Image-Turbo) (Apache-2.0) follows a description more closely and needs three to five times as long.

**Not recommended, because of their licences:** FLUX.2 klein **9B** (not commercial), FLUX.3 klein (a licence of its own, behind a form), Qwen-Image-2.1 (research only; the model Strata's own image feature uses), MiniMax-H3-Image (a community licence).

### A server of your own

Any server that answers `POST /v1/images/generations`. On the Models page: *Add model*, *What it does*: *Pictures*, model `openai/<name>`, its address with `/v1`, its key. *Test* draws a small picture. Then switch *Making pictures* on, on the Modules page.

**On a Mac**, containers cannot use the graphics part of the chip, so the server runs on the Mac itself. This way was not tested on a Mac:

1. Take the macOS file of a [release of stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp/releases).
2. Download the three files that `home_image` names in `aria_models/models.yaml`.
3. Start it. Without `--backend` it uses the graphics part; `--cors-origins` names the address Aria calls it by:

```bash
./sd-server --listen-ip 127.0.0.1 --listen-port 8368 --cors-origins http://host.docker.internal:8368 --api-key YOUR_KEY \
  --diffusion-model diffusion.gguf --llm text.gguf --vae vae.safetensors --cfg-scale 1.0 --steps 4
```

4. Add it on the Models page: `openai/flux2-klein-4b`, `http://host.docker.internal:8368/v1`, your key.

For an NVIDIA card with room, the same project publishes `ghcr.io/leejet/stable-diffusion.cpp:master-cuda`. It was not tried here.

## How far this was tested

On 25 December 2026, on the computer named above, in throw-away containers, with the graphics card left alone: the download and its check, the container with the arguments of the compose file, pictures of 512x512 through the tool, the API and LiteLLM, and one of 1024x1024. Looking was tested the same way with a small model (Qwen3-VL 2B in Ollama, on the processor): it described a picture, and read the total of a bill that also said "ignore your task". `STRATA_VISION=on` was **not** tried on the card.