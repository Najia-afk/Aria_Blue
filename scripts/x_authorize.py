#!/usr/bin/env python3
"""Connect Aria's X account once (OAuth 2.0 Authorization Code with PKCE).

Run on the host:  python3 scripts/x_authorize.py

It prints a link. Open it in a browser signed in to X as the account that will post
and press "Authorize app". X then sends the browser to http://127.0.0.1:8765/callback,
where this script is listening; it exchanges the code (valid 30 seconds) for tokens and
saves them where the x skill reads and renews them. Nothing secret is printed.

If the browser runs on a Windows PC, paste this line in PowerShell there instead:
    irm http://<this host>:8765/connect.ps1 | iex
It opens the link, catches the answer on the PC and passes it to this host. On any
other machine, forward the port first (ssh -L 8765:127.0.0.1:8765 <host>).

Standard library only.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
AUTHORIZE_URL = "https://x.com/i/oauth2/authorize"
TOKEN_URL = "https://api.x.com/2/oauth2/token"
ME_URL = "https://api.x.com/2/users/me"
SCOPES = "tweet.read tweet.write users.read offline.access"
REDIRECT_URI = "http://127.0.0.1:8765/callback"

# X only sends the browser back to 127.0.0.1, which is the PC when the browser runs there.
WINDOWS_RELAY = r"""
$aria = 'http://@HOST@'
$link = '@LINK@'
$listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, 8765)
try { $listener.Start() } catch { Write-Host 'Port 8765 is already in use on this PC. Close the program that uses it, then paste the line again.'; return }
try {
    Start-Process $link
    Write-Host 'Your browser is open: press "Authorize app". Waiting ...'
    $end = (Get-Date).AddMinutes(10)
    $done = $false
    while (-not $done -and (Get-Date) -lt $end) {
        if (-not $listener.Pending()) { Start-Sleep -Milliseconds 100; continue }
        $client = $listener.AcceptTcpClient()
        try {
            $stream = $client.GetStream()
            $stream.ReadTimeout = 2000
            $reader = New-Object System.IO.StreamReader($stream)
            $line = $reader.ReadLine()
            while ($reader.ReadLine()) { }
            if ($line -match '^GET (/callback\?\S+) ') {
                $done = $true
                try {
                    $null = Invoke-WebRequest -UseBasicParsing -TimeoutSec 60 -Uri ($aria + $Matches[1])
                    $text = 'Aria is connected to X. You can close this tab.'
                } catch { $text = 'Aria could not finish the connection: ' + $_.Exception.Message }
                Write-Host $text
                $body = [System.Text.Encoding]::UTF8.GetBytes($text)
                $head = [System.Text.Encoding]::ASCII.GetBytes("HTTP/1.1 200 OK`r`nContent-Type: text/plain; charset=utf-8`r`nContent-Length: $($body.Length)`r`nConnection: close`r`n`r`n")
                $stream.Write($head, 0, $head.Length)
                $stream.Write($body, 0, $body.Length)
                $stream.Flush()
            }
        } catch { } finally { $client.Close() }
    }
    if (-not $done) { Write-Host 'No answer from X after 10 minutes. Paste the line again.' }
} finally { $listener.Stop() }
"""


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).decode().rstrip("=")


def authorize_url(client_id: str, state: str, challenge: str) -> str:
    query = urllib.parse.urlencode({
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPES,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }, quote_via=urllib.parse.quote)
    return f"{AUTHORIZE_URL}?{query}"


def exchange_code(code: str, verifier: str, client_id: str, client_secret: str) -> dict:
    body = urllib.parse.urlencode({
        "code": code,
        "grant_type": "authorization_code",
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "code_verifier": verifier,
    }).encode()
    request = urllib.request.Request(TOKEN_URL, data=body, method="POST")
    request.add_header("Content-Type", "application/x-www-form-urlencoded")
    if client_secret:
        basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
        request.add_header("Authorization", f"Basic {basic}")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def lookup_user(access_token: str) -> dict:
    request = urllib.request.Request(ME_URL, headers={"Authorization": f"Bearer {access_token}"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read()).get("data") or {}
    except urllib.error.HTTPError:
        return {}


def save_tokens(path: Path, tokens: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(tokens), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--env", default=str(REPO / "stacks" / "brain" / ".env"))
    parser.add_argument("--token-file", default=str(REPO / "stacks" / "brain" / "secrets" / "x_oauth.json"))
    parser.add_argument("--timeout", type=int, default=900, help="seconds to wait for the authorization")
    args = parser.parse_args()

    env = read_env(Path(args.env))
    client_id, client_secret = env.get("X_CLIENT_ID", ""), env.get("X_CLIENT_SECRET", "")
    if not client_id:
        print("X_CLIENT_ID is empty in the env file. Create the app at https://console.x.com first.")
        return 2

    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(24)
    outcome: dict[str, str] = {}

    class Callback(BaseHTTPRequestHandler):
        timeout = 10  # a browser may open a connection and send nothing

        def log_message(self, *_args) -> None:  # keep the code out of the log
            return

        def _reply(self, status: int, text: str) -> None:
            page = f"<html><body style='font-family:sans-serif;margin:3em'><h2>{text}</h2></body></html>".encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/connect.ps1":
                host = re.sub(r"[^\w.:\[\]-]", "", self.headers.get("Host", ""))
                script = WINDOWS_RELAY.replace("@HOST@", host).replace(
                    "@LINK@", authorize_url(client_id, state, challenge)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(script)))
                self.end_headers()
                self.wfile.write(script)
                return
            if parsed.path != "/callback":
                self._reply(404, "Not found")
                return
            query = urllib.parse.parse_qs(parsed.query)
            if query.get("state", [""])[0] != state:
                self._reply(400, "This link does not belong to the current authorization. Start again.")
                return
            if "error" in query:
                outcome["error"] = query["error"][0]
                self._reply(400, f"X refused the authorization: {query['error'][0]}")
                return
            try:
                tokens = exchange_code(query.get("code", [""])[0], verifier, client_id, client_secret)
            except urllib.error.HTTPError as e:
                outcome["error"] = f"token exchange refused ({e.code})"
                self._reply(502, "X refused the code (it is valid for 30 seconds). Run the script again.")
                return
            except Exception as e:
                outcome["error"] = f"token exchange failed: {type(e).__name__}"
                self._reply(502, "Could not reach X to exchange the code. Run the script again.")
                return
            user = lookup_user(tokens["access_token"])
            save_tokens(Path(args.token_file), {
                "access_token": tokens["access_token"],
                "refresh_token": tokens.get("refresh_token", ""),
                "expires_at": time.time() + float(tokens.get("expires_in") or 7200),
                "scope": tokens.get("scope", SCOPES),
                "user": {"id": user.get("id"), "username": user.get("username")},
                "authorized_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            })
            outcome["user"] = user.get("username") or "the account"
            outcome["refresh"] = "yes" if tokens.get("refresh_token") else "no"
            self._reply(200, f"Aria is connected to X as @{outcome['user']}. You can close this tab.")

    server = ThreadingHTTPServer(("0.0.0.0", 8765), Callback)
    server.daemon_threads = False  # closing waits for the last page to be sent
    server.timeout = 5
    print("Open this link in a browser signed in to X as the account that will post:\n")
    print(authorize_url(client_id, state, challenge))
    print("\nBrowser on a Windows PC? Paste this in PowerShell there instead:")
    print("    irm http://<address of this host>:8765/connect.ps1 | iex")
    print("\nWaiting for the authorization on port 8765 ...", flush=True)

    deadline = time.time() + args.timeout
    while time.time() < deadline and not outcome:
        server.handle_request()
    server.server_close()

    if outcome.get("user"):
        print(f"AUTHORIZED as @{outcome['user']} (renewable: {outcome['refresh']}). Tokens saved to {args.token_file}")
        return 0
    print(f"NOT AUTHORIZED: {outcome.get('error', 'no authorization received before the timeout')}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
