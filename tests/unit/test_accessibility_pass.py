"""S-191: light-theme contrast, phone overflow, keyboard reach and names of fields, read from the files. No browser.

The colours are computed with the WCAG formula from the tokens of the light theme; the pages are
read as text. tests/unit/test_dashboard_numbers.py measures rendered pages where a browser is installed.
"""
import re
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[2] / "src" / "web"
TEMPLATES, CSS = WEB / "templates", WEB / "static" / "css"
PAGES = sorted(path.name for path in TEMPLATES.glob("*.html"))
# Text colours that only read on a dark surface: pastels and light greys.
DARK_ONLY = ("c7d2fe a5b4fc 67e8f9 c4b5fd a78bfa 6ee7b7 93c5fd 60a5fa fbbf24 ffc107 ffd93d ffd27d cbd5e1 9ca3af 00d26a "
             "f59e0b 22c55e 10b981 4ade80 34d399 86efac fde047 facc15 f87171 fca5a5 ef4444 a855f7 8b5cf6 06b6d4 94a3b8 e0e0e0").split()
FIELDS = ["engine_chat.html", "memories.html", "thoughts.html", "working_memory.html", "memory_explorer.html", "memory_search.html"]


def luminance(colour):
    channels = [int(colour.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(one, other):
    light, dark = sorted((luminance(one), luminance(other)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def light_theme():
    block = (CSS / "variables.css").read_text().split('[data-theme="light"]', 1)[1].split("}", 1)[0]
    return dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]{6})\b", block))


def test_every_text_colour_of_the_light_theme_reads_at_4_5_to_1_on_each_light_surface():
    theme = light_theme()
    text = [name for name in theme if name.startswith(("--text-", "--on-light-"))
            or name in ("--accent-primary", "--accent-secondary", "--accent-pink", "--accent-cyan",
                        "--success", "--warning", "--danger", "--info")]
    assert len(text) == 21  # four text tokens, four accents, four status colours, nine counterparts
    for surface in ("--bg-primary", "--bg-secondary", "--bg-tertiary"):
        low = {name: round(contrast(theme[name], theme[surface]), 2) for name in text if contrast(theme[name], theme[surface]) < 4.5}
        assert low == {}, surface
    solid = re.search(r"--accent-solid:\s*(#[0-9a-fA-F]{6})", (CSS / "variables.css").read_text()).group(1)
    assert contrast("#ffffff", solid) >= 4.5 and contrast("#ffffff", theme["--accent-primary"]) >= 4.5


def test_a_label_on_a_tint_and_the_data_of_a_chart_are_seen_in_the_light_theme():
    theme = light_theme()
    tints = [name.removeprefix("--light-tint-") for name in theme if name.startswith("--light-tint-")]
    assert len(tints) == 7
    assert [one for one in tints if contrast(theme[f"--light-tint-{one}"], theme[f"--on-light-{one}"]) < 4.5] == []
    assert [n for n in range(1, 9) if contrast(theme[f"--chart-{n}"], theme["--bg-secondary"]) < 3] == []


def test_light_surfaces_reduce_glare_without_sacrificing_contrast():
    theme = light_theme()
    for surface in ("--bg-primary", "--bg-secondary", "--bg-tertiary", "--bg-elevated"):
        assert 0.75 <= luminance(theme[surface]) <= 0.92, surface


@pytest.mark.parametrize("name", PAGES)
def test_a_text_colour_drawn_for_the_dark_theme_has_its_counterpart_for_the_light_one(name):
    page = (TEMPLATES / name).read_text()
    bare = re.findall(r"(?<![-\w])color:\s*#(?:%s)\b" % "|".join(DARK_ONLY), page, re.I)
    assert bare == []


def test_a_chip_whose_hue_is_computed_takes_the_lightness_of_its_text_from_the_theme():
    assert "var(--tint-text-l, ${textL}%)" in (TEMPLATES / "memory_explorer.html").read_text()
    assert re.search(r"--tint-text-l:\s*20%", (CSS / "variables.css").read_text())


@pytest.mark.parametrize("name", FIELDS)
def test_every_field_of_the_page_has_a_name(name):
    page = (TEMPLATES / name).read_text()
    labelled = set(re.findall(r'<label[^>]*\bfor="([^"]+)"', page))
    unnamed = []
    for tag in re.findall(r"<(?:input|select|textarea)\b[^>]*>", page):
        identifier = re.search(r'\bid="([^"]+)"', tag)
        named = "aria-label=" in tag or (identifier and identifier.group(1) in labelled)
        if not named and not re.search(r'type="(?:hidden|checkbox|file)"', tag):
            unnamed.append(tag[:70])
    assert unnamed == []


def test_rows_and_chips_that_act_as_buttons_are_reached_and_pressed_from_the_keyboard():
    assert '<div role="button" tabindex="0" class="session-item ' in (TEMPLATES / "engine_chat.html").read_text()
    assert (TEMPLATES / "memory_explorer.html").read_text().count('<span role="button" tabindex="0" class="cat-chip ') == 2
    handler = (WEB / "static" / "js" / "utils.js").read_text()
    assert """target.matches('[role="button"][tabindex]:not(button)')""" in handler and "target.click();" in handler
    assert re.search(r":focus-visible\s*\{[^}]*outline", (CSS / "base.css").read_text())


def test_on_a_phone_a_wide_table_scrolls_inside_itself_and_long_words_break():
    phone = (CSS / "base.css").read_text().split("@media (max-width: 768px) {", 1)[1].split("\n}\n", 1)[0]
    assert "main table { display: block; max-width: 100%; overflow-x: auto; }" in phone
    assert "main { overflow-wrap: anywhere; }" in phone
