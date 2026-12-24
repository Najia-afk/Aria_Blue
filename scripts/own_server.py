"""A model server the owner already runs: where it is, which models it has, whether Aria can work with one.

Used by the installer. Anything that speaks the OpenAI protocol: LM Studio, vLLM, llama.cpp, Ollama, Strata.
The installer runs in a container, as Aria does: what answers here answers her too.
"""
import json
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit, urlunsplit

HERE = "host.docker.internal"  # this computer, as a container sees it
USUAL_PORTS = (1234, 8080, 11434, 8001, 5001)  # LM Studio, llama.cpp and Strata, Ollama, vLLM beside Aria, others
NEEDED = 65536  # tokens: her own prompt and her tools take 45,000 to 70,000


NO_KEY = "not-needed"  # what stands in the settings for a server without one: LiteLLM refuses an empty key


class NoAnswer(Exception):
    """Why a server cannot be used, in words for the owner."""


def address(text):
    """What the owner typed as the address a container uses: "localhost:1234" -> "http://host.docker.internal:1234/v1"."""
    text = (text or "").strip().rstrip("/")
    if not text:
        return ""
    parts = urlsplit(text if "://" in text else f"http://{text}")
    host = parts.netloc
    if parts.hostname in ("localhost", "127.0.0.1", "0.0.0.0", "::1"):
        host = HERE + (f":{parts.port}" if parts.port else "")
    path = parts.path.removesuffix("/chat/completions").removesuffix("/models").rstrip("/")
    return urlunsplit((parts.scheme, host, path or "/v1", "", ""))


def tokens(text):
    """131072 for "131072" and for "128k"; 0 when it is no such number."""
    found = re.fullmatch(r"(\d+)(k?)", str(text or "").strip().lower())
    return int(found[1]) * (1024 if found[2] else 1) if found else 0


def _ask(url, key, body=None, timeout=6.0):
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if key and key != NO_KEY:
        headers["Authorization"] = f"Bearer {key}"
    try:
        request = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, headers=headers)
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise NoAnswer(f"The server asks for a key, or refuses this one (HTTP {exc.code}).") from exc
        said = exc.read(400).decode("utf-8", "replace").strip()
        raise NoAnswer(f"The server answered HTTP {exc.code}{f': {said}' if said else ''}") from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise NoAnswer("Something answers there, but it does not speak the OpenAI protocol. Is /v1 missing in the address?") from exc
    except (OSError, ValueError) as exc:
        reason = getattr(exc, "reason", None) or exc
        raise NoAnswer(f"No answer from {url.split('?')[0]} ({reason}). Does the server run, and does it listen on the network "
                       "and not only on 127.0.0.1?") from exc


def _context(model):
    """How many tokens a model holds, where its server says so (vLLM, LM Studio, llama.cpp name it differently)."""
    meta = model.get("meta") if isinstance(model.get("meta"), dict) else {}
    for value in (model.get("max_model_len"), model.get("loaded_context_length"), model.get("context_length"),
                  model.get("max_context_length"), meta.get("n_ctx")):
        if isinstance(value, int) and value > 0:
            return value
    return None


def models(base, key="", timeout=6.0):
    """[{id, context}] of a server, without the embedding models. Raises NoAnswer."""
    answer = _ask(f"{base}/models", key, timeout=timeout)
    listed = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(listed, list):
        raise NoAnswer("Something answers there, but it lists no models the OpenAI way. Is /v1 missing in the address?")
    return [{"id": str(m["id"]), "context": _context(m)} for m in listed
            if isinstance(m, dict) and m.get("id") and "embed" not in str(m["id"]).lower()]


def found(busy_ports):
    """[{base, models}] of the servers that answer on this computer now."""
    busy = set(busy_ports or [])
    ports = [port for port in USUAL_PORTS if port in busy]

    def look(port):
        base = f"http://{HERE}:{port}/v1"
        try:
            return {"base": base, "models": models(base, timeout=2.0)}
        except NoAnswer:
            return None

    if not ports:
        return []
    with ThreadPoolExecutor(len(ports)) as pool:
        return [server for server in pool.map(look, ports) if server and server["models"]]


def try_out(base, name, key="", timeout=180.0):
    """One question that needs a tool. {ok, seconds, detail}: a model that never calls a tool cannot be Aria's."""
    started = time.monotonic()
    answer = _ask(f"{base}/chat/completions", key, {
        "model": name, "max_tokens": 1000,
        "messages": [{"role": "user", "content": "What time is it in Paris? Use the tool."}],
        "tools": [{"type": "function", "function": {
            "name": "get_time", "description": "The time in a city",
            "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}}}],
    }, timeout=timeout)
    took = round(time.monotonic() - started, 1)
    try:
        message = answer["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as exc:
        raise NoAnswer(f"The server answered without a message: {str(answer)[:200]}") from exc
    if message.get("tool_calls"):
        return {"ok": True, "seconds": took, "detail": f"It answered in {took} s and it uses tools."}
    return {"ok": False, "seconds": took, "detail": f"It answered in {took} s but did not use the tool it was given. Aria works with tools: "
            "choose a model that supports them, or switch tool calls on in the server."}
