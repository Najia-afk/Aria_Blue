# aria_skills/browser/__init__.py
"""
Browser Skill — headless Chrome via aria-browser (browserless/chrome).

Provides Aria with web browsing capabilities through the internal
aria-browser service. All web access MUST go through this skill
(per AGENTS.md browser policy).

Endpoints used:
  POST /content    — full page HTML
  POST /scrape     — extract elements by CSS selector
  POST /screenshot — PNG screenshot (base64)
  WS   /chromium   — a browser that stays open between calls (hands.py)

The browser URL is resolved from env:
  BROWSERLESS_URL > config.browser_url > http://aria-browser:${BROWSERLESS_INTERNAL_PORT:-3000}
"""
import asyncio
import base64
import ipaddress
import os
import logging
import re
import socket
import time
from typing import Any
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

from aria_skills.base import BaseSkill, SkillConfig, SkillResult, SkillStatus, logged_method
from aria_engine.env import env
from aria_skills.registry import SkillRegistry

def _lan_networks() -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """Private ranges the browser may open: the operator's LAN and the Docker host.

    Docker's own bridge networks (172.16.0.0/12 by default) are deliberately not
    in the default, so other containers stay unreachable by address.
    """
    raw = os.environ.get("ARIA_BROWSER_LAN_CIDRS", "")
    networks = []
    for item in raw.split(","):
        try:
            networks.append(ipaddress.ip_network(item.strip(), strict=False))
        except ValueError:
            continue
    return networks


async def internal_url_reason(url: str) -> str | None:
    """Why *url* must not be fetched, or None if the browser may open it.

    Allowed: the public web, plus the dashboard and other LAN pages (page loads
    only, like a person reading them). Refused: Docker service names, loopback,
    link-local and Docker-internal addresses. The headless browser runs on the
    internal Docker network, so those would let the model read services its
    tools are not allowed to reach.
    """
    try:
        parts = urlparse(url)
        host = (parts.hostname or "").lower().rstrip(".")
    except ValueError:
        return "Invalid URL"
    if parts.scheme not in ("http", "https") or not host:
        return "Only http(s) URLs with a host name can be browsed"
    refusal = (
        f"Refusing to browse '{host}': it is an internal container address. "
        "Open the dashboard through the host's LAN address instead, "
        "and use your API tools for Aria's own data."
    )
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        # Single-label names are Docker service names (aria-api, litellm, ...).
        if "." not in host or host == "localhost" or host.endswith(".localhost"):
            return refusal
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, None)
        except OSError:
            return None  # does not resolve here; the browser reports that itself
        addresses = [ipaddress.ip_address(info[4][0]) for info in infos]
    lan = _lan_networks()
    for address in addresses:
        address = getattr(address, "ipv4_mapped", None) or address
        if address.is_global:
            continue
        if address.is_loopback or address.is_link_local or not any(address in net for net in lan):
            return refusal
    return None


try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    HAS_HTTPX = False

logger = logging.getLogger("aria.skills.browser")


TEXT_CHARS = 6000
STORIES = 40
STORY_CHARS = 20  # a shorter link is a menu entry
# What a page says when it does not serve an automated reader.
REFUSALS = re.compile(
    r"(?i)just a moment|attention required|access denied|blocked by network security|verify you are (a )?human|"
    r"are you a robot|prove your humanity|enable javascript and cookies|request blocked|captcha")


class _Page(HTMLParser):
    """The readable part of a page: title, headings, text and the links that carry a sentence."""

    SKIPPED = {"script", "style", "noscript", "svg", "nav", "footer", "template", "form"}
    BLOCKS = {"p", "li", "h1", "h2", "h3", "h4", "div", "article", "section", "tr", "br", "item", "entry"}
    HEADINGS = {"h1", "h2", "h3"}

    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base, self.title, self.words, self.headings, self.links = base, "", [], [], []
        self._skip, self._in_title, self._heading, self._href, self._anchor = 0, False, None, None, []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIPPED:
            self._skip += 1
        elif tag == "title" and not self.title:
            self._in_title = True
        elif tag == "a":
            self._href, self._anchor = dict(attrs).get("href"), []
        if tag in self.HEADINGS:
            self._heading = []
        if tag in self.BLOCKS:
            self.words.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIPPED:
            self._skip = max(0, self._skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag == "a" and self._href:
            text = _squeezed(" ".join(self._anchor))
            if len(text) >= STORY_CHARS and self._href.lower().startswith(("http", "/")):
                self.links.append({"text": text[:200], "url": urljoin(self.base, self._href)})
            self._href = None
        if tag in self.HEADINGS and self._heading is not None:
            if text := _squeezed(" ".join(self._heading)):
                self.headings.append(text[:200])
            self._heading = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.words.append(data)
            if self._href is not None:
                self._anchor.append(data)
            if self._heading is not None:
                self._heading.append(data)


def _squeezed(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def read_page(html: str, url: str) -> dict[str, Any]:
    """What a reader sees of a page, without its menus and scripts."""
    page = _Page(url)
    page.feed(html or "")
    lines = [line for part in "".join(page.words).split("\n") if (line := _squeezed(part))]
    stories = list({link["url"]: link for link in page.links}.values())
    text = "\n".join(lines)
    return {"title": _squeezed(page.title), "headings": list(dict.fromkeys(page.headings))[:STORIES], "stories": stories[:STORIES],
            "text": text[:TEXT_CHARS], "text_length": len(text)}


@SkillRegistry.register
class BrowserSkill(BaseSkill):
    """
    Headless browser for web access via browserless/chrome REST API.

    Methods:
        navigate(url)    — fetch full page HTML + title + status
        snapshot(url)    — structured page summary (title, headings, links, text)
        screenshot(url)  — PNG screenshot as base64
        scrape(url, elements) — extract elements by CSS selector
        open_tab, act, look, close_tab — a page that stays open, to click and type in (hands.py)
    """

    def __init__(self, config: SkillConfig):
        super().__init__(config)
        self._client: "httpx.AsyncClient" | None = None
        self._browser_url: str = ""

    @property
    def name(self) -> str:
        return "browser"

    @property
    def canonical_name(self) -> str:
        return "aria-browser"

    def _build_goto_options(self, url: str, timeout: int = 30000) -> dict[str, Any]:
        """Build browserless goto options resilient to consent/long-poll pages."""
        normalized = (url or "").lower()

        # Consent/interstitial pages (Google, some news sites) often never reach
        # network idle due to ongoing scripts/polling; use DOM ready instead.
        if "google." in normalized or "news.google." in normalized or "consent.google." in normalized:
            return {"waitUntil": "domcontentloaded", "timeout": min(timeout, 20000)}

        return {"waitUntil": "networkidle2", "timeout": timeout}

    def _downgrade_https_url(self, url: str) -> str:
        try:
            parsed = urlparse(url)
            if parsed.scheme == "https" and parsed.hostname and parsed.hostname.startswith(("192.168.", "10.", "172.")):
                return url.replace("https://", "http://", 1)
        except Exception:
            pass
        return url

    def _extract_from_html(self, html: str, selectors: list[str]) -> dict[str, list[dict[str, Any]]]:
        out: dict[str, list[dict[str, Any]]] = {}
        low_html = html or ""

        for sel in selectors:
            sel_low = (sel or "").lower().strip()
            hits: list[dict[str, Any]] = []

            if sel_low == "title":
                m = re.search(r"<title[^>]*>(.*?)</title>", low_html, flags=re.IGNORECASE | re.DOTALL)
                if m:
                    hits.append({"text": re.sub(r"\s+", " ", m.group(1)).strip()})
            elif sel_low in {"h1", "h2", "h3", "p"}:
                for m in re.finditer(rf"<{sel_low}[^>]*>(.*?)</{sel_low}>", low_html, flags=re.IGNORECASE | re.DOTALL):
                    txt = re.sub(r"<[^>]+>", "", m.group(1))
                    txt = re.sub(r"\s+", " ", txt).strip()
                    if txt:
                        hits.append({"text": txt})
                        if len(hits) >= 20:
                            break
            elif sel_low in {"a[href]", "a"}:
                for m in re.finditer(r"<a\s+[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", low_html, flags=re.IGNORECASE | re.DOTALL):
                    txt = re.sub(r"<[^>]+>", "", m.group(2))
                    txt = re.sub(r"\s+", " ", txt).strip()
                    hits.append({"text": txt, "attributes": {"href": m.group(1)}})
                    if len(hits) >= 20:
                        break
            elif sel_low == ".column-title":
                for m in re.finditer(r'<[^>]*class=[\"\'][^\"\']*column-title[^\"\']*[\"\'][^>]*>(.*?)</[^>]+>', low_html, flags=re.IGNORECASE | re.DOTALL):
                    txt = re.sub(r"<[^>]+>", "", m.group(1))
                    txt = re.sub(r"\s+", " ", txt).strip()
                    if txt:
                        hits.append({"text": txt})
                        if len(hits) >= 20:
                            break

            if hits:
                out[sel] = hits

        return out

    # ── Lifecycle ───────────────────────────────────────────────────────

    async def initialize(self) -> bool:
        if not HAS_HTTPX:
            self.logger.error("httpx not installed — browser skill unavailable")
            self._status = SkillStatus.UNAVAILABLE
            return False

        # Resolve browser URL: env > skill config > default
        port = os.environ.get("BROWSERLESS_INTERNAL_PORT", "3000")
        default_url = f"http://aria-browser:{port}"
        self._browser_url = (
            env("BROWSERLESS_URL")
            or self.config.config.get("browser_url")
            or default_url
        )

        # Token auth — browserless uses ?token= query param, not headers
        token = os.environ.get("BROWSERLESS_TOKEN", "")
        params: dict[str, str] = {}
        if token:
            params["token"] = token

        self._client = httpx.AsyncClient(
            base_url=self._browser_url,
            timeout=httpx.Timeout(60.0, connect=10.0),
            params=params,
        )

        # Quick connectivity check
        try:
            resp = await self._client.get("/")
            if resp.status_code < 500:
                self._status = SkillStatus.AVAILABLE
                self.logger.info(
                    "Browser skill ready → %s (status %d)",
                    self._browser_url, resp.status_code,
                )
                return True
        except Exception as e:
            self.logger.warning("Browser connectivity check failed: %s", e)

        # Service might not be up yet — mark available anyway (lazy check)
        self._status = SkillStatus.AVAILABLE
        self.logger.info("Browser skill initialized (connectivity check deferred)")
        return True

    async def health_check(self) -> SkillStatus:
        if not self._client:
            return SkillStatus.UNAVAILABLE
        try:
            resp = await self._client.get("/")
            if resp.status_code < 500:
                self._status = SkillStatus.AVAILABLE
            else:
                self._status = SkillStatus.ERROR
        except Exception:
            self._status = SkillStatus.ERROR
        return self._status

    async def cleanup(self) -> None:
        from . import hands

        await hands.close_all()
        if self._client:
            await self._client.aclose()
            self._client = None

    # ── Tools ──────────────────────────────────────────────────────────

    @logged_method()
    async def navigate(self, url: str, wait_for: str | None = None, timeout: int = 30000) -> SkillResult:
        """
        Navigate to a URL and return the full page HTML, title, and status.

        Uses the browserless /content endpoint which renders the page with
        headless Chrome and returns the resulting HTML.
        """
        if blocked := await internal_url_reason(url):
            return SkillResult.fail(blocked)
        if not self._client:
            return SkillResult.fail("Browser skill not initialized")

        payload: dict[str, Any] = {"url": url}
        if wait_for:
            payload["waitForSelector"] = {"selector": wait_for, "timeout": timeout}
        else:
            payload["gotoOptions"] = self._build_goto_options(url, timeout)

        try:
            resp = await self._client.post("/content", json=payload)
            html = resp.text

            # Extract title from HTML
            title = ""
            if "<title>" in html.lower():
                start = html.lower().index("<title>") + 7
                end = html.lower().index("</title>", start) if "</title>" in html.lower() else start + 200
                title = html[start:end].strip()

            # Truncate if very large (keep useful portion)
            max_len = 8000
            truncated = len(html) > max_len
            content_preview = html[:max_len] if truncated else html

            return SkillResult.ok({
                "url": url,
                "title": title,
                "status_code": resp.status_code,
                "html": content_preview,
                "total_length": len(html),
                "truncated": truncated,
            })
        except httpx.TimeoutException:
            return SkillResult.fail(f"Timeout navigating to {url} (>{timeout}ms)")
        except httpx.ConnectError as e:
            return SkillResult.fail(f"Cannot reach browser service at {self._browser_url}: {e}")
        except Exception as e:
            return SkillResult.fail(f"Navigation failed: {e}")

    async def _read(self, url: str) -> SkillResult:
        try:
            # The page as it stands once its document is there: waiting for the last tracker costs half a minute.
            resp = await self._client.post("/content", json={
                "url": url, "gotoOptions": {"waitUntil": "domcontentloaded", "timeout": 20000},
                "waitForTimeout": 1500, "bestAttempt": True,
            })
        except httpx.TimeoutException:
            return SkillResult.fail(f"Timeout reading {url}")
        except httpx.ConnectError as e:
            return SkillResult.fail(f"Cannot reach browser service: {e}")
        if resp.status_code != 200:
            return SkillResult.fail(f"The browser answered HTTP {resp.status_code} for {url}: {resp.text[:300]}")
        served = resp.headers.get("X-Response-Code", "")
        page = read_page(resp.text, url)
        if served.isdigit() and int(served) >= 400:
            return SkillResult.fail(f"{url} answered HTTP {served}: {page['title'] or page['text'][:120]}")
        if page["text_length"] < 1500 and REFUSALS.search(f"{page['title']} {page['text']}"):
            return SkillResult.fail(f"{url} does not serve automated readers: {page['title'] or page['text'][:120]}")
        if not page["text"] and not page["stories"]:
            return SkillResult.fail(f"{url} gave no readable text")
        return SkillResult.ok({"url": url, **page})

    async def search(self, query: str, where: str = "all", lang: str = "en", limit: int = 5) -> SkillResult:
        """Find pages on the web over open interfaces (open_search.py)."""
        from . import open_search

        if not (query or "").strip():
            return SkillResult.fail("query is required: a few plain words.")
        try:
            return SkillResult.ok(await open_search.search(query.strip()[:300], where, lang, max(1, min(int(limit or 5), 10))))
        except ValueError as exc:
            return SkillResult.fail(str(exc))

    @logged_method()
    async def snapshot(self, url: str, selectors: list[str] | None = None) -> SkillResult:
        """
        Take a structured snapshot of a web page.

        Without ``selectors``: title, headings, the links that carry a sentence (``stories``) and the
        readable text. A page that refuses automated readers is a failure that says so. With
        ``selectors``, the elements of those selectors, from the browserless /scrape endpoint.
        """
        if blocked := await internal_url_reason(url):
            return SkillResult.fail(blocked)
        if not self._client:
            return SkillResult.fail("Browser skill not initialized")

        if not selectors:
            return await self._read(url)

        elements = [{"selector": s} for s in selectors]

        target_url = url

        try:
            resp = await self._client.post("/scrape", json={
                "url": target_url,
                "elements": elements,
                "gotoOptions": self._build_goto_options(target_url, 30000),
            })

            if resp.status_code == 500 and "ERR_CERT_AUTHORITY_INVALID" in (resp.text or ""):
                downgraded = self._downgrade_https_url(target_url)
                if downgraded != target_url:
                    target_url = downgraded
                    resp = await self._client.post("/scrape", json={
                        "url": target_url,
                        "elements": elements,
                        "gotoOptions": self._build_goto_options(target_url, 30000),
                    })

            if resp.status_code in (408,):
                content_resp = await self._client.post("/content", json={
                    "url": target_url,
                    "gotoOptions": self._build_goto_options(target_url, 30000),
                })
                html = content_resp.text if content_resp.status_code == 200 else ""
                fallback = self._extract_from_html(html, selectors)
                total_items = sum(len(v) for v in fallback.values())
                return SkillResult.ok({
                    "url": target_url,
                    "elements": fallback,
                    "total_elements": total_items,
                    "fallback": "content_extraction",
                })

            if resp.status_code != 200:
                return SkillResult.fail(
                    f"Scrape returned HTTP {resp.status_code}: {resp.text[:500]}"
                )

            data = resp.json()

            # Build a structured summary
            snapshot: dict[str, Any] = {"url": target_url, "elements": {}}
            for item in data.get("data", []):
                sel = item.get("selector", "?")
                results = item.get("results", [])
                elements_data = []
                for r in results[:20]:  # Cap to avoid massive payloads
                    entry: dict[str, str] = {}
                    if r.get("text"):
                        entry["text"] = r["text"][:500]
                    if r.get("html") and r["html"] != r.get("text"):
                        entry["html"] = r["html"][:500]
                    if r.get("attributes"):
                        attrs = {a["name"]: a["value"] for a in r["attributes"] if a.get("value")}
                        if attrs:
                            entry["attributes"] = attrs
                    if entry:
                        elements_data.append(entry)
                if elements_data:
                    snapshot["elements"][sel] = elements_data

            # Count visible content
            total_items = sum(len(v) for v in snapshot["elements"].values())
            snapshot["total_elements"] = total_items

            return SkillResult.ok(snapshot)

        except httpx.TimeoutException:
            return SkillResult.fail(f"Timeout snapshotting {url}")
        except httpx.ConnectError as e:
            return SkillResult.fail(f"Cannot reach browser service: {e}")
        except Exception as e:
            return SkillResult.fail(f"Snapshot failed: {e}")

    @logged_method()
    async def screenshot(self, url: str, full_page: bool = False) -> SkillResult:
        """
        Capture a PNG screenshot of a web page.

        Returns base64-encoded image data. The frontend or other skills
        can decode and display/save it.
        """
        if blocked := await internal_url_reason(url):
            return SkillResult.fail(blocked)
        if not self._client:
            return SkillResult.fail("Browser skill not initialized")

        try:
            payload: dict[str, Any] = {
                "url": url,
                "options": {
                    "fullPage": full_page,
                    "type": "png",
                },
                "gotoOptions": self._build_goto_options(url, 30000),
            }

            resp = await self._client.post("/screenshot", json=payload)

            if resp.status_code != 200:
                return SkillResult.fail(
                    f"Screenshot returned HTTP {resp.status_code}: {resp.text[:500]}"
                )

            img_b64 = base64.b64encode(resp.content).decode("utf-8")
            return SkillResult.ok({
                "url": url,
                "image_base64": img_b64,
                "size_bytes": len(resp.content),
                "format": "png",
                "full_page": full_page,
            })

        except httpx.TimeoutException:
            return SkillResult.fail(f"Timeout taking screenshot of {url}")
        except httpx.ConnectError as e:
            return SkillResult.fail(f"Cannot reach browser service: {e}")
        except Exception as e:
            return SkillResult.fail(f"Screenshot failed: {e}")

    @logged_method()
    async def scrape(self, url: str, elements: list[dict[str, str]] | None = None) -> SkillResult:
        """
        Extract specific elements from a web page by CSS selector.

        Args:
            url: Page URL to scrape
            elements: List of dicts with 'selector' key, e.g.
                      [{"selector": "h1"}, {"selector": ".price"}]
        """
        if blocked := await internal_url_reason(url):
            return SkillResult.fail(blocked)
        if not self._client:
            return SkillResult.fail("Browser skill not initialized")

        if not elements:
            return SkillResult.fail("No elements/selectors provided")

        target_url = url

        try:
            resp = await self._client.post("/scrape", json={
                "url": target_url,
                "elements": elements,
                "gotoOptions": self._build_goto_options(target_url, 30000),
            })

            if resp.status_code == 500 and "ERR_CERT_AUTHORITY_INVALID" in (resp.text or ""):
                downgraded = self._downgrade_https_url(target_url)
                if downgraded != target_url:
                    target_url = downgraded
                    resp = await self._client.post("/scrape", json={
                        "url": target_url,
                        "elements": elements,
                        "gotoOptions": self._build_goto_options(target_url, 30000),
                    })

            if resp.status_code in (408,):
                content_resp = await self._client.post("/content", json={
                    "url": target_url,
                    "gotoOptions": self._build_goto_options(target_url, 30000),
                })
                if content_resp.status_code != 200:
                    return SkillResult.fail(
                        f"Scrape timeout and content fallback failed: HTTP {content_resp.status_code}"
                    )
                selector_list = [e.get("selector", "") for e in elements if isinstance(e, dict)]
                fallback = self._extract_from_html(content_resp.text, selector_list)
                total = sum(len(v) for v in fallback.values())
                return SkillResult.ok({
                    "url": target_url,
                    "results": fallback,
                    "total_matches": total,
                    "fallback": "content_extraction",
                })

            if resp.status_code != 200:
                return SkillResult.fail(
                    f"Scrape returned HTTP {resp.status_code}: {resp.text[:500]}"
                )

            data = resp.json()
            results: dict[str, list] = {}
            for item in data.get("data", []):
                sel = item.get("selector", "?")
                sel_results = []
                for r in item.get("results", [])[:50]:
                    entry: dict[str, Any] = {}
                    if r.get("text"):
                        entry["text"] = r["text"][:1000]
                    if r.get("html"):
                        entry["html"] = r["html"][:1000]
                    if r.get("attributes"):
                        entry["attributes"] = {
                            a["name"]: a["value"]
                            for a in r["attributes"]
                            if a.get("value")
                        }
                    if entry:
                        sel_results.append(entry)
                results[sel] = sel_results

            total = sum(len(v) for v in results.values())
            return SkillResult.ok({
                "url": target_url,
                "results": results,
                "total_matches": total,
            })

        except httpx.TimeoutException:
            return SkillResult.fail(f"Timeout scraping {url}")
        except httpx.ConnectError as e:
            return SkillResult.fail(f"Cannot reach browser service: {e}")
        except Exception as e:
            return SkillResult.fail(f"Scrape failed: {e}")

    # ── Her own hands: a page that stays open between calls ────────────

    async def _with_hands(self, work, *, opens: bool = False) -> SkillResult:
        """``work`` with the browser of this agent in this chat, one call after the other."""
        from aria_skills.turn_identity import acting_agent, acting_session

        from . import cdp, hands, route

        who = (acting_agent(), acting_session())
        try:
            if opens:
                mine = await hands.open_for(who, lambda: cdp.Cdp.open(
                    self._browser_url, os.environ.get("BROWSERLESS_TOKEN", ""), route.launch(_lan_networks()),
                    hands.LIFETIME_SECONDS,
                ), internal_url_reason)
            else:
                mine = hands.of(who)
            async with mine.lock:
                try:
                    return SkillResult.ok(await work(mine))
                finally:
                    mine.used = time.monotonic()
                    if not mine.pages:
                        await mine.close()
        except (hands.Refused, cdp.CdpError) as exc:
            return SkillResult.fail(str(exc))

    @logged_method()
    async def open_tab(self, url: str) -> SkillResult:
        """Open a page that stays open, and say what is on it."""
        if blocked := await internal_url_reason(url):
            return SkillResult.fail(blocked)
        return await self._with_hands(lambda mine: mine.open(url), opens=True)

    @logged_method()
    async def act(self, page: str, action: str, target: str = "", value: str = "", say_yes: bool = False) -> SkillResult:
        """One thing a person does on an open page, and what is on it afterwards."""
        return await self._with_hands(lambda mine: mine.act(
            mine.page(page), str(action).strip().lower(), str(target or ""), str("" if value is None else value), bool(say_yes)))

    @logged_method()
    async def look(self, page: str, part: int = 1, screenshot: bool = False) -> SkillResult:
        """What is on an open page now; with ``screenshot`` also a picture in her files."""
        async def work(mine):
            seen = mine.page(page)
            return await mine.look(seen, part) | (await mine.picture(seen) if screenshot else {})

        return await self._with_hands(work)

    @logged_method()
    async def close_tab(self, page: str) -> SkillResult:
        """Close an open page; the last one takes the browser and its cookies with it."""
        async def work(mine):
            await mine.shut(mine.page(page))
            return {"closed": page, "open": [{"page": one.id, "url": one.url} for one in mine.pages.values()]}

        return await self._with_hands(work)
