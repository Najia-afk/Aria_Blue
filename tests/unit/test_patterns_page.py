"""Package 15-P: the patterns page is a ranked list read from the findings store.

Read from the source of the page: what it asks the API for and how it puts the answer into the
page. What a browser draws is not run here; that the page renders is test_web_navigation.py.
"""
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[2] / "src" / "web" / "templates" / "patterns.html").read_text(encoding="utf-8")


def test_the_page_reads_the_findings_store_and_no_semantic_memory():
    assert "/analysis/patterns/findings?" in PAGE and "/analysis/patterns/detect" in PAGE
    assert "/analysis/patterns/history" not in PAGE and "/memories/semantic" not in PAGE


def test_no_text_of_the_api_is_put_into_the_page_as_markup():
    assert not [word for word in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write") if word in PAGE]
    assert "element.textContent = text" in PAGE and PAGE.count("replaceChildren(") >= 3


def test_every_figure_is_the_api_s_or_not_available():
    assert "const NOT_AVAILABLE = 'not available';" in PAGE
    for figure in ("item.support", "item.period_days", "item.frequency_per_day", "item.recent", "item.earlier",
                   "item.confidence", "store.in_store", "store.min_support"):
        assert f"shown({figure})" in PAGE, figure
    # The page counts nothing itself and holds no number of its own for a figure.
    assert ".length || 0" not in PAGE and "Math.round" not in PAGE and "|| 1" not in PAGE


def test_a_chart_is_drawn_only_where_more_than_one_kind_has_data():
    assert PAGE.count("new Chart(") == 1 and 'id="kindChartCard" hidden' in PAGE
    assert "card.hidden = !(Object.keys(byKind).length > 1 && window.Chart);" in PAGE


def test_a_finding_links_to_the_tickets_and_the_lists_of_events_behind_it():
    assert "link: (id) => `/tickets/${encodeURIComponent(id)}`" in PAGE
    assert all(f"page: '{page}'" in PAGE for page in ("/cron", "/skill-stats", "/memory-search"))
