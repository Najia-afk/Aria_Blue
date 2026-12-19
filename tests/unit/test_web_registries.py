"""S-260: a template reads a registry, it does not type one.

The API base is written in base.html once, before any page script; the log filter of the
heartbeat page and the focus select of the agent page are filled from what the API returns.
The files as they are shipped: no browser, no server.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "src" / "web" / "templates"
PAGES = {path.name: path.read_text(encoding="utf-8") for path in sorted(TEMPLATES.rglob("*.html"))}
JOBS = re.findall(r"^  - name: (\w+)$", (ROOT / "aria_mind" / "cron_jobs.yaml").read_text(encoding="utf-8"), re.M)


def test_the_api_base_is_written_once_and_before_every_page_script():
    base = PAGES["base.html"]
    assert base.count("{{ api_base_url }}") == 1 and base.count("const API_BASE_URL") == 1
    assert base.index("const API_BASE_URL") < base.index("</head>") < base.index("{% block content %}")
    for name, page in PAGES.items():
        if name != "base.html":
            assert "api_base_url" not in page, f"{name} writes the API base itself"


def test_no_page_script_defines_a_base_of_its_own():
    own_base = re.compile(
        r"""(?:const|let|var)\s+\w+\s*=\s*(?:['"`]/api(?:/[\w/-]*)?['"`]|window\.location\.origin\s*\+|window\.API_BASE\b|[^;\n]*\|\|\s*['"]/api['"])"""
    )
    found = {name: own_base.findall(page) for name, page in PAGES.items() if own_base.search(page)}
    assert found == {}


def test_the_heartbeat_page_types_no_job_name():
    page = PAGES["heartbeat.html"]
    assert len(JOBS) > 10
    typed = [name for name in JOBS if re.search(rf"""['">]{name}['"<]""", page)]
    assert typed == []
    select = page[page.index('<select id="logFilter"'):]
    assert select[:select.index("</select>")].count("<option") == 1  # "All Jobs"; the rest is filled from the API
    assert "fillJobFilter()" in page and "job.next_run_at" in page and "Math.ceil(minutes / 5)" not in page


def test_the_focus_select_of_an_agent_is_filled_from_the_focus_profiles():
    page = PAGES["engine_agents_mgmt.html"]
    select = page[page.index('<select id="panelFocusType">'):]
    assert re.findall(r'<option value="([^"]*)"', select[:select.index("</select>")]) == [""]
    assert "fetch(`${API}/focus`)" in page
    filled = page[page.index("function addFocusOption"):page.index("async function loadFocusOptions")]
    assert "textContent" in filled and "innerHTML" not in filled
