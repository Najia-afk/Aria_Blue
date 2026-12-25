"""The installer's page: the same questions as in the terminal, asked in the browser.

It runs once, in the installer's container, before Aria exists; the wrapper publishes it on 127.0.0.1
only. Every call needs the token the wrapper made, which stands in the address it opens. A key that is
already in the settings file is never sent to the page, only that there is one. When the choice is
written the server stops and the wrapper goes on: build, start.

The dashboard has no such page on purpose. The settings file holds every secret, and nothing that runs
all day may write it.
"""
import hmac
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import aria_install as installer
import own_server

PAGE = Path(__file__).with_name("aria_setup.html")
CANCELLED = 4
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; "
       "connect-src 'self' http://127.0.0.1:*; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def state(seen, found):
    """Everything the page shows. No secret: of a key only whether there is one."""
    env, facts = seen["env"], seen["facts"]
    return {
        "new": seen["new"], "proposed": seen["proposed"], "facts": {k: facts.get(k) for k in ("os", "docker_ram_gb", "disk_gb", "gpu")},
        "setups": [{"id": name, "title": s["title"], "about": s["about"], "misfits": installer.misfits(s, facts),
                    "needs_key": (s.get("needs") or {}).get("key") == installer.KEY, "needs_server": bool((s.get("needs") or {}).get("server")),
                    "pictures": {"about": s["pictures"]["about"], "on": installer.looks_at_pictures(s, env)} if s.get("pictures") else None,
                    "can_use_key": installer.KEY == (s.get("needs") or {}).get("key") or "openrouter_free" in (s.get("fallbacks") or [])}
                   for name, s in seen["setups"].items()],
        "modules": [{"id": name, "title": m["title"], "about": m["about"], "on": name in seen["on"]} for name, m in seen["modules"].items()],
        "has_key": seen["has_key"], "found": found,
        "server": {"base": env.get("OWN_MODEL_API_BASE", ""), "name": env.get("OWN_MODEL_NAME", ""),
                   "context": env.get("OWN_MODEL_CONTEXT", ""), "has_key": env.get("OWN_MODEL_API_KEY", "") not in ("", own_server.NO_KEY)},
        "name": env.get("ARIA_OPERATOR_NAME", ""),
        "timezone": (facts.get("timezone") or "") if seen["new"] else env.get("ARIA_OPERATOR_TIMEZONE", ""),
    }


def serve(seen, port, token, host="0.0.0.0"):
    """Ask on the page until the owner saves or cancels. Returns the exit code of the installer."""
    found = own_server.found(seen["facts"].get("busy_ports"))
    result = {"code": CANCELLED}

    def server_key(asked):
        """The key typed, else the stored one, but that one only for the address it was given for."""
        base = own_server.address(asked.get("base"))
        same = base and base == seen["env"].get("OWN_MODEL_API_BASE")
        return base, asked.get("key") or (seen["env"].get("OWN_MODEL_API_KEY", "") if same else "")

    def list_models(asked):
        base, key = server_key(asked)
        return {"base": base, "models": own_server.models(base, key)}

    def try_model(asked):
        base, key = server_key(asked)
        return own_server.try_out(base, str(asked.get("name") or ""), key)

    def save(asked):
        answers = {"setup": asked.get("setup"), "modules": [str(m) for m in asked.get("modules") or []], "server": asked.get("server"),
                   **{name: str(asked.get(name) or "").strip() for name in ("key", "name", "timezone")},
                   "pictures": asked.get("pictures"),
                   "jobs": asked.get("jobs") if seen["new"] and asked.get("jobs") in ("on", "off") else None}
        values = installer.decide(seen, answers)
        lines = installer.summary(seen, answers, values)
        if asked.get("preview"):
            return {"lines": lines}
        installer.write(seen, values)
        result["code"] = 0
        print("\n".join(lines))
        port_of = lambda name: values.get(name) or seen["env"].get(name)  # noqa: E731
        return {"lines": lines, "web": f"http://127.0.0.1:{port_of('ARIA_WEB_PORT')}", "api": f"http://127.0.0.1:{port_of('ARIA_API_PORT')}",
                "strata": "strata" in values["COMPOSE_PROFILES"].split(","), "draws": "images" in values["COMPOSE_PROFILES"].split(",")}

    calls = {"/api/models": list_models, "/api/try": try_model, "/api/save": save, "/api/cancel": lambda _: {}}

    class Page(BaseHTTPRequestHandler):
        def answer(self, status, body, kind="application/json"):
            self.send_response(status)
            for name, value in (("Content-Type", f"{kind}; charset=utf-8"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                                ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff"), ("Content-Security-Policy", CSP)):
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def allowed(self):
            if hmac.compare_digest(self.headers.get("X-Setup-Token", "").encode(), token.encode()):
                return True
            self.answer(403, b'{"error": "Open the address the installer shows."}')
            return False

        def do_GET(self):
            if self.path.split("?")[0] == "/":  # holds nothing secret: the token is in the part of the address a browser keeps to itself
                self.answer(200, PAGE.read_bytes(), "text/html")
            elif self.path == "/api/state":
                if self.allowed():
                    self.answer(200, json.dumps(state(seen, found)).encode())
            else:
                self.answer(404, b"{}")

        def do_POST(self):
            call = calls.get(self.path)
            if call is None:
                return self.answer(404, b"{}")
            if not self.allowed():
                return None
            try:
                size = min(int(self.headers.get("Content-Length") or 0), 100_000)
                said = call(json.loads(self.rfile.read(size) or b"{}"))
            except (installer.CannotInstall, own_server.NoAnswer) as exc:
                return self.answer(422, json.dumps({"error": str(exc)}).encode())
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                return self.answer(400, json.dumps({"error": f"The page sent something unexpected ({type(exc).__name__})."}).encode())
            self.answer(200, json.dumps(said).encode())
            if self.path == "/api/cancel" or (self.path == "/api/save" and result["code"] == 0):
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            return None

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer((host, port), Page) as server:
        server.serve_forever(poll_interval=0.2)
    if result["code"]:
        print("Cancelled. Nothing was written.", file=sys.stderr)
    return result["code"]
