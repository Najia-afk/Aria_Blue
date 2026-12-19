"""S-283: the Proposals page: a note with every decision; the decision and the outcome shown as text.

No live service, no network. The page is rendered by Flask's test client; what it asks of the API goes
through the dashboard's proxy and is answered by the test. The tests that open the page in a headless
browser are skipped where Playwright is not installed.
"""
import asyncio
import importlib.util
import json
import re
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

pytest.importorskip("flask")
pytest.importorskip("flask_wtf")
requests = pytest.importorskip("requests")

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "src" / "web" / "static"
TEMPLATE = ROOT / "src" / "web" / "templates" / "proposals.html"
ORIGIN = "http://aria.test"
STANDARD, ADMIN = "standard-key-of-the-test", "admin-key-of-the-test"
BROWSER = {"X-API-Key": "sent-by-the-browser", "X-Operator-Key": "sent-by-the-browser"}
MARKUP = '<img src=x onerror="window.injected = 1"><b>bold</b>'
CREATED = "2026-12-17T08:00:00+00:00"


def _proposal(identifier, status, **fields):
    return {
        "id": identifier, "title": f"Title of {identifier}", "description": "What and why.", "category": "cron",
        "risk_level": "low", "file_path": None, "current_code": None, "proposed_code": None, "rationale": None,
        "status": status, "reviewed_by": None, "reviewed_at": None, "decision_note": None, "outcome_by": None,
        "outcome_at": None, "outcome_note": None, "created_at": CREATED, **fields,
    }


PROPOSALS = [
    _proposal("p-waiting", "proposed", category=MARKUP, risk_level=MARKUP),
    _proposal("p-approved", "approved", reviewed_by="operator", reviewed_at=CREATED, decision_note="Goes into batch 2."),
    _proposal("p-rejected", "rejected", reviewed_by=MARKUP, reviewed_at=CREATED, decision_note=MARKUP),
    _proposal("p-old", "rejected", reviewed_by="operator", reviewed_at=CREATED),
    _proposal("p-done", "implemented", reviewed_by="operator", reviewed_at=CREATED, decision_note="Yes.",
              outcome_by=MARKUP, outcome_at=CREATED, outcome_note=MARKUP),
]


@pytest.fixture
def dashboard(monkeypatch):
    """The dashboard's test client and the API behind its proxy.

    `api.sent` is every call the proxy sent upstream. A read is answered with `api.proposals`,
    a decision with `api.review` (status, body).
    """
    for name, value in {"SECRET_KEY": "session-of-the-test", "SERVICE_HOST": "localhost", "API_BASE_URL": "/api",
                        "ARIA_API_KEY": STANDARD, "ARIA_ADMIN_KEY": ADMIN}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("API_INTERNAL_URL", raising=False)
    specification = importlib.util.spec_from_file_location("aria_web_s283", ROOT / "src/web/app.py")
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    application = module.create_app()
    application.template_folder = str(ROOT / "src/web/templates")
    application.config.update(TESTING=True)
    api = SimpleNamespace(sent=[], proposals=list(PROPOSALS), review=(200, {"updated": True}))

    def upstream(method, url, params=None, headers=None, data=None, timeout=None):
        api.sent.append(SimpleNamespace(
            method=method, path=urlsplit(url).path, body=json.loads(data) if data else None,
            headers={name.lower(): value for name, value in dict(headers or {}).items()},
        ))
        status, answer = api.review if method != "GET" else (200, {"items": api.proposals})
        return SimpleNamespace(content=json.dumps(answer).encode(), status_code=status,
                               headers={"content-type": "application/json"})

    monkeypatch.setattr(module.http_requests, "request", upstream)
    client = application.test_client()
    client.environ_base["HTTP_ORIGIN"] = "http://localhost"   # Z-28: a write is sent by a page of the dashboard
    return SimpleNamespace(client=client, api=api)


def _decisions(dashboard):
    return [call for call in dashboard.api.sent if call.method != "GET"]


# ── What holds without a browser ─────────────────────────────────────────────

def test_a_value_of_a_proposal_reaches_the_page_only_through_the_escape_helper():
    script = TEMPLATE.read_text(encoding="utf-8").split("<script>", 1)[1]
    # No value is written as it came, and none in a way other than the three assignments the page had.
    assert re.findall(r"\$\{\s*p\.\w+\s*\}", script) == []
    assert script.count("innerHTML") == 3
    assert not re.search(r"insertAdjacentHTML|outerHTML|document\.write|createContextualFragment|srcdoc", script)
    for field in ("id", "status", "risk_level", "category", "reviewed_by", "decision_note", "outcome_by", "outcome_note"):
        assert f"escapeHtml(p.{field})" in script, field
    for date in ("reviewed_at", "outcome_at"):
        assert f"when(p.{date})" in script and "escapeHtml(new Date(value)" in script
    # The API's reason for a refusal is set as text.
    assert "message.textContent = " in script and "onclick=\"reviewProposal" not in script


def test_the_page_names_no_key_and_no_address_and_calls_the_two_paths_it_called(dashboard):
    source = TEMPLATE.read_text(encoding="utf-8")
    assert not re.search(r"https?://|operator-key|api-key|api_key|admin", source, re.IGNORECASE)
    assert re.findall(r"fetch\(`([^`]*)`", source) == ["/api/proposals?${params}", "/api/proposals/${encodeURIComponent(id)}"]
    page = dashboard.client.get("/proposals").get_data(as_text=True)
    assert ADMIN not in page and "review-note" in page


def test_a_decision_from_the_page_is_the_operators_and_a_read_is_not(dashboard):
    """The page writes to the one path that already carried the operator key; the proxy is unchanged."""
    dashboard.client.get("/api/proposals?page=1&per_page=50", headers=BROWSER)
    dashboard.client.patch("/api/proposals/p-1", json={"status": "rejected", "note": "why"}, headers=BROWSER)

    read, decision = dashboard.api.sent
    assert "x-operator-key" not in read.headers and read.headers["x-api-key"] == STANDARD
    assert (decision.path, decision.body) == ("/proposals/p-1", {"status": "rejected", "note": "why"})
    assert decision.headers["x-operator-key"] == ADMIN and decision.headers["x-api-key"] == STANDARD
    assert "sent-by-the-browser" not in {*read.headers.values(), *decision.headers.values()}


# ── In a browser ─────────────────────────────────────────────────────────────

def _event_loop_is_open():
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


@pytest.fixture(scope="module")
def browser(request):
    """A browser of this module's own, closed when the module is done.

    The `page` fixture of pytest-playwright keeps an event loop open until the end of the run, and
    asyncio refuses to start one in every test that follows. This file runs with tests/unit, in
    front of many of them. Only where an earlier test has left that loop open is its Playwright used.
    """
    sync_api = pytest.importorskip("playwright.sync_api")
    shared = request.getfixturevalue("playwright") if _event_loop_is_open() else None
    playwright = shared or sync_api.sync_playwright().start()
    try:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()
    finally:
        if not shared:
            playwright.stop()


@pytest.fixture
def page(browser):
    page = browser.new_page()
    yield page
    page.close()


def open_proposals(page, dashboard):
    """Open the rendered page. Its /api calls, with their bodies, go through the dashboard's proxy."""
    html = dashboard.client.get("/proposals").get_data(as_text=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def serve(route):
        url = urlsplit(route.request.url)
        if f"{url.scheme}://{url.netloc}" != ORIGIN:
            route.fulfill(status=200, content_type="application/javascript", body="")
        elif url.path == "/proposals":
            route.fulfill(status=200, content_type="text/html", body=html)
        elif url.path.startswith("/static/") and (STATIC / url.path[len("/static/"):]).is_file():
            route.fulfill(path=str(STATIC / url.path[len("/static/"):]))
        else:
            answer = dashboard.client.open(
                url.path + (f"?{url.query}" if url.query else ""), base_url=ORIGIN, method=route.request.method,
                headers=route.request.headers, data=route.request.post_data,
            )
            route.fulfill(status=answer.status_code, content_type=answer.content_type, body=answer.get_data())

    page.route("**/*", serve)
    page.goto(f"{ORIGIN}/proposals")
    page.wait_for_selector(".proposal-card", timeout=5000)
    return errors


def _card(page, identifier):
    return page.locator(f'.proposal-card[data-id="{identifier}"]')


def test_the_decision_who_when_and_the_outcome_are_shown_and_markup_in_them_stays_text(page, dashboard):
    errors = open_proposals(page, dashboard)

    approved, rejected, old, done = (_card(page, name) for name in ("p-approved", "p-rejected", "p-old", "p-done"))
    assert approved.locator(".proposal-decision").inner_text().startswith("Decision by operator · ")
    assert approved.locator(".proposal-decision .proposal-note").inner_text() == "Goes into batch 2."
    assert rejected.locator(".proposal-decision .proposal-note").inner_text() == MARKUP
    assert f"by {MARKUP} · " in rejected.locator(".proposal-decision").inner_text()
    assert old.locator(".proposal-decision .proposal-note").inner_text() == "No reason was recorded."
    assert done.locator(".proposal-outcome").inner_text().startswith(f"Carried out by {MARKUP} · ")
    assert done.locator(".proposal-outcome .proposal-note").inner_text() == MARKUP
    assert _card(page, "p-waiting").locator(".proposal-decision, .proposal-outcome").count() == 0
    # The folded forms hold what is stored, to be changed: whole, and as a value.
    assert rejected.locator(".review-note").input_value() == MARKUP
    assert done.locator(".review-done-by").input_value() == MARKUP
    assert done.locator("details .review-note").first.input_value() == MARKUP
    # Nothing a proposal holds became an element, an attribute or ran.
    assert page.locator(".proposal-card img, .proposal-card b, .proposal-card [onerror]").count() == 0
    assert page.evaluate("window.injected") is None and errors == []


def test_a_refused_rejection_shows_the_reason_of_the_api_and_the_card_stays(page, dashboard):
    reason = "A rejection needs a note: <b>say why</b>. Nothing was stored."
    dashboard.api.review = (422, {"detail": reason})
    errors = open_proposals(page, dashboard)
    reads = len(dashboard.api.sent)
    card = _card(page, "p-waiting")

    card.locator('button[data-review="rejected"]').click()
    card.locator(".review-message").wait_for(state="visible", timeout=5000)

    assert card.locator(".review-message").inner_text() == reason and card.locator(".review-message b").count() == 0
    (decision,) = _decisions(dashboard)
    assert (decision.path, decision.body) == ("/proposals/p-waiting", {"status": "rejected", "note": ""})
    assert len(dashboard.api.sent) == reads + 1 and errors == []  # no reload: the page does not pretend


def test_approving_with_a_note_sends_the_note_and_names_nobody(page, dashboard):
    errors = open_proposals(page, dashboard)
    card = _card(page, "p-waiting")
    # What the API holds once the decision is stored: the page reads the list again and shows it.
    dashboard.api.proposals = [_proposal("p-waiting", "approved", reviewed_by="operator", reviewed_at=CREATED,
                                         decision_note="Goes into batch 2.")]

    card.locator(".review-note").fill("Goes into batch 2.")
    card.locator('button[data-review="approved"]').click()
    page.wait_for_selector('.proposal-card[data-id="p-waiting"] .badge-approved', timeout=5000)

    (decision,) = _decisions(dashboard)
    assert decision.body == {"status": "approved", "note": "Goes into batch 2."}  # who decided is not the page's to say
    assert decision.headers["x-operator-key"] == ADMIN  # added by the proxy, on the path it had before
    assert _card(page, "p-waiting").locator(".proposal-decision .proposal-note").inner_text() == "Goes into batch 2."
    assert page.locator(".proposal-card").count() == 1 and errors == []


def test_an_approved_proposal_can_be_marked_as_carried_out_and_a_decided_one_changed(page, dashboard):
    errors = open_proposals(page, dashboard)
    approved = _card(page, "p-approved")
    done = _proposal("p-approved", "implemented", reviewed_by="operator", reviewed_at=CREATED,
                     outcome_by="developer session", outcome_at=CREATED, outcome_note="Shipped with batch 2.")
    dashboard.api.proposals = [done, PROPOSALS[3]]

    approved.locator(".review-done-by").fill("developer session")
    approved.locator("div.review-form .review-note").fill("Shipped with batch 2.")
    approved.locator('button[data-review="implemented"]').click()
    page.wait_for_selector('.proposal-card[data-id="p-approved"] .proposal-outcome', timeout=5000)

    old = _card(page, "p-old")
    dashboard.api.proposals = [done, _proposal("p-old", "rejected", reviewed_by="operator", reviewed_at=CREATED,
                                               decision_note="Duplicate of the proposal of 12-14.")]
    old.locator("summary").click()  # the form of a decided card is folded
    old.locator(".review-note").fill("Duplicate of the proposal of 12-14.")
    old.locator('button[data-review="rejected"]').click()
    page.wait_for_function(
        "() => !document.querySelector('.proposal-card[data-id=\"p-old\"] .proposal-note-missing')", timeout=5000)

    outcome, reason = _decisions(dashboard)
    assert (outcome.path, outcome.body) == ("/proposals/p-approved", {
        "status": "implemented", "note": "Shipped with batch 2.", "done_by": "developer session"})
    assert (reason.path, reason.body) == ("/proposals/p-old", {
        "status": "rejected", "note": "Duplicate of the proposal of 12-14."})
    assert errors == []
