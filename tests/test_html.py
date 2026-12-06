"""The HTML report: tabs by query string, themes, accessible tables and charts, no assets."""

import re
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path

import pytest
from helpers import lease, rent_months, run

from rent_roll.html_report import TABS, columns, hbar, lines, to_html

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "examples" / "demo" / "out" / "report.html").read_text(encoding="utf-8")
TAB_IDS = [k for k, _ in TABS]


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.svgs, self.ths, self.sections = [], [], [], []
        self.ok = True

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "svg":
            self.svgs.append((list(self.stack), a))
        if tag == "th":
            self.ths.append(a)
        if tag == "section":
            self.sections.append(a)
        if tag not in ("meta", "line", "rect", "circle", "path", "br", "input"):
            self.stack.append((tag, a.get("class", "")))

    def handle_endtag(self, tag):
        if tag in ("meta", "line", "rect", "circle", "path", "br", "input"):
            return
        while self.stack:
            t, _ = self.stack.pop()
            if t == tag:
                return
        self.ok = False


@lru_cache(maxsize=1)
def parsed():
    p = Tags()
    p.feed(HTML)
    return p


def test_doctype_and_title():
    assert HTML.startswith("<!doctype html>") and "<title>rent-roll report</title>" in HTML


@pytest.mark.parametrize("tab", TAB_IDS)
def test_every_tab_has_a_section_and_a_query_link(tab):
    assert f'<section id="{tab}"' in HTML and f'href="?tab={tab}"' in HTML


def test_only_overview_is_shown_by_default():
    secs = {s["id"]: s for s in parsed().sections}
    assert "hidden" not in secs["overview"] and all("hidden" in secs[t] for t in TAB_IDS[1:])


def test_tabs_use_query_string_not_hash():
    assert "location.hash" not in HTML and "URLSearchParams" in HTML and "p.get('tab')" in HTML


def test_theme_query_and_toggle():
    assert "p.get('theme')" in HTML and 'id="theme"' in HTML
    assert ":root[data-theme=dark]" in HTML and "prefers-color-scheme:dark" in HTML


def test_every_th_has_scope_col():
    assert parsed().ths and all(t.get("scope") == "col" for t in parsed().ths)


def test_every_svg_sits_in_its_own_horizontal_scroller():
    svgs = parsed().svgs
    assert len(svgs) >= 10
    for stack, attrs in svgs:
        assert stack[-1] == ("div", "chart"), stack[-1]
        assert attrs.get("role") == "img" and attrs.get("aria-label")
    assert ".chart{overflow-x:auto}.chart svg{display:block;min-width:640px" in HTML


def test_html_is_well_nested():
    assert parsed().ok


def test_no_external_assets():
    assert not re.search(r"""(src|href)=["']https?://""", HTML)
    assert "@import" not in HTML and "<link" not in HTML


def test_body_has_background_and_dark_tokens():
    assert "html{background:var(--bg)" in HTML and "--panel:rgba(40,24,22,.55)" in HTML


def test_numbers_print_beside_bars():
    for m in re.finditer(r'<rect class="bar[^"]*"[^>]*><title>([^<]*)</title></rect><text[^>]*>'
                         r"([^<]+)</text>", HTML):
        assert m.group(2).strip() and m.group(2) in m.group(1)


def test_lines_use_shapes_and_styles_not_only_colour():
    assert "<circle" in HTML and 'class="ln l1 dash"' in HTML and "<rect class=\"mk1\"" in HTML


def test_over_limit_months_are_marked_in_text():
    assert ">12 over</text>" in HTML


def test_story_callout():
    assert "<b>Story found.</b>" in HTML and "Alder Court" in HTML


def test_tile_note_explains_overlapping_counts():
    assert "never added together" in HTML and "different counts that overlap" in HTML


def test_footer_note():
    assert "not legal or accounting advice" in HTML and "Synthetic Property Co. (fictional)" in HTML


def test_findings_filter_and_rows():
    assert 'id="rfilter"' in HTML and 'id="findtable"' in HTML
    assert len(re.findall(r'<tr data-rule="RR\d{3}"', HTML)) == 22


def test_no_em_dash_in_report():
    assert chr(0x2014) not in HTML


def test_hbar_empty_and_values():
    assert "Nothing to show" in hbar([], "x")
    assert "Nothing to show" in hbar([("a", 0, 0, "0")], "x")
    out = hbar([("a", 2, 0, "two"), ("b", 1, 1, "one")], "x")
    assert ">two</text>" in out and ">one</text>" in out and 'aria-label="x"' in out


def test_columns_and_lines():
    assert "Nothing to show" in columns([], "x")
    out = columns([("a", 3, "3", 1), ("b", 1, "1 over", 4)], "cols")
    assert ">1 over</text>" in out and 'class="bar b4"' in out
    assert "Nothing to show" in lines([], [], "x")
    out = lines(["2026-01", "2026-02"], [("One", [90.0, 91.0]), ("Two", [80.0, 70.0])], "l")
    assert "One 91.0%" in out and "Two 70.0%" in out and "<rect" in out


def test_escaping():
    out = hbar([("<b>", 1, 0, "&")], "a<b")
    assert "<b>" not in out and "&lt;b&gt;" in out and "&amp;" in out


def test_small_report_renders():
    an = run([lease()], rent_months())
    h = to_html(an)
    assert h.endswith("</html>\n") and "Test Place has 1 lease (" in h
    an.story = None
    assert "No story found" in to_html(an)
