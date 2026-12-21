"""Stored and cached swarm outcomes in the two rendered dashboard consumers."""
import pytest

from tests.unit.test_soul_and_swarm_pages import browser, dashboard, open_page, page  # noqa: F401


@pytest.mark.parametrize("kind", ["legacy", "zero", "cached"])
@pytest.mark.parametrize("iteration", [1, 2])
def test_swarm_history_in_both_pages(page, dashboard, kind, iteration):
    unavailable = kind == "legacy"
    cached = kind == "cached"
    vote = {
        "agent_id": "analyst", "iteration": iteration, "content": "vote text",
        "vote": "extend" if unavailable else "disagree",
        "confidence": 0.5 if unavailable else (0.8 if cached else 0.0),
        "duration_ms": 14 if cached else 0,
    }
    data = {
        "session_id": "s-1", "topic": "topic", "participants": ["analyst"],
        "iterations": 0 if kind == "zero" else 1, "vote_count": 1, "consensus": "consensus text",
        "consensus_score": 0.8 if cached else 0.0,
        "converged": cached, "total_duration_ms": 1500 if cached else 0,
        "votes": [vote],
    }
    if not cached:
        vote["outcome_available"] = data["outcome_available"] = not unavailable
    dashboard.api["/engine/roundtable/swarm/s-1"] = data
    dashboard.api["/engine/roundtable"] = {"items": [], "total": 0}

    seen = open_page(page, dashboard, "/swarm-recap/s-1", "dark")
    page.wait_for_selector(".vote-card", timeout=5000)
    assert page.locator(".iteration-header").text_content() == f"Iteration {iteration}"
    assert page.locator("#converged-badge").inner_text() == (
        "Outcome: Unknown" if unavailable else ("✓ Converged" if cached else "✗ Diverged")
    )
    stats = page.locator("#recap-stats .stat-value").all_inner_texts()
    assert stats[0] == ("—" if unavailable else ("0" if kind == "zero" else "1"))
    assert stats[3:] == (["—", "—"] if unavailable else (["80%", "1.5s"] if cached else ["0%", "0.0s"]))
    assert page.locator(".vote-badge").inner_text() == ("unknown" if unavailable else "disagree")
    assert page.locator(".vote-detail").inner_text().split() == (
        ["Confidence:", "—", "Duration:", "—"] if unavailable else
        ["Confidence:", "80%" if cached else "0%", "Duration:", "14ms" if cached else "0ms"]
    )
    assert seen.errors == []
    page.unroute_all()

    seen = open_page(page, dashboard, "/roundtable", "dark")
    page.evaluate("viewRoundtable('s-1', 'swarm')")
    page.wait_for_selector("#turn-timeline .turn-card", state="attached", timeout=5000)
    timeline = page.locator("#turn-timeline").inner_text()
    assert page.locator("#turn-timeline .round-divider").first.text_content() == f"Iteration {iteration}"
    assert ("? unknown" if unavailable else "✗ disagree") in timeline
    assert ("Score: Unknown" if unavailable else ("Score: 80%" if cached else "Score: 0%")) in timeline
    assert ("Outcome: Unknown" if unavailable else ("Converged ✓" if cached else "Not converged")) in timeline
    vote_text = page.locator("#turn-timeline .turn-card").first.inner_text()
    assert ("—" if unavailable else ("80%" if cached else "0%")) in vote_text
    if unavailable:
        assert "0ms" not in vote_text
    else:
        assert ("14ms" if cached else "0ms") in vote_text
    assert page.locator("#swarm-consensus-box").is_visible()
    if unavailable:
        assert page.locator("#consensus-score").inner_text() == "Unknown"
    if kind == "zero":
        assert page.locator("#swarm-iters").inner_text() == "0"
    assert page.evaluate("charts['chart-duration'].data.datasets[0].data[0]") == (
        None if unavailable else (14 if cached else 0)
    )
    assert seen.errors == []


@pytest.mark.parametrize("count_available", [True, False])
def test_empty_swarm_distinguishes_zero_from_unknown_total(page, dashboard, count_available):
    dashboard.api["/engine/roundtable"] = {"items": [], "total": 0}
    dashboard.api["/engine/roundtable/swarm/s-1"] = {
        "session_id": "s-1", "topic": "empty", "participants": [],
        "iterations": 0, "vote_count": 0, "vote_count_available": count_available,
        "consensus_score": 0, "converged": False, "total_duration_ms": 0,
        "outcome_available": True, "votes": [],
    }
    seen = open_page(page, dashboard, "/roundtable", "dark")
    page.evaluate("viewRoundtable('s-1', 'swarm')")
    page.wait_for_function("document.querySelector('#rt-detail-title').textContent === 'empty'")
    notice = page.locator("#turns-notice").text_content()
    assert notice == ("No votes were recorded." if count_available else
                      "No vote rows are available; the recorded total is unknown.")
    assert "not kept" not in notice
    assert seen.errors == []


def test_swarm_invalid_iteration_and_unknown_total_in_both_pages(page, dashboard):
    dashboard.api["/engine/roundtable"] = {"items": [], "total": 0}
    dashboard.api["/engine/roundtable/swarm/s-1"] = {
        "session_id": "s-1", "topic": "malformed", "participants": ["analyst"],
        "iterations": 1, "vote_count": 1, "vote_count_available": False,
        "consensus_score": 0.5, "converged": False, "total_duration_ms": 0,
        "outcome_available": True,
        "votes": [{"agent_id": "analyst", "iteration": 0, "iteration_available": False,
                   "content": "vote text", "vote": "agree", "confidence": 0.5,
                   "duration_ms": 0, "outcome_available": False}],
    }
    seen = open_page(page, dashboard, "/swarm-recap/s-1", "dark")
    page.wait_for_selector(".vote-card", timeout=5000)
    assert page.locator(".iteration-header").text_content() == "Iteration unknown"
    assert "recorded total unknown" in page.locator("#recap-stats").text_content()
    assert seen.errors == []
    page.unroute_all()
    seen = open_page(page, dashboard, "/roundtable", "dark")
    page.evaluate("viewRoundtable('s-1', 'swarm')")
    page.wait_for_selector("#turn-timeline .turn-card", state="attached", timeout=5000)
    assert "Iteration unknown" in page.locator("#turn-timeline").inner_text()
    assert "vote count not available" in page.locator("#rt-detail-summary").inner_text()
    assert seen.errors == []
