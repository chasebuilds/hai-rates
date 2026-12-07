import re
from datetime import date

import pytest
from helpers import denom, event, policy, predicted, run, year_denoms

from hai_rates.html_report import control_chart, headline_charts, sir_chart, to_html
from hai_rates.quality import RULES


def build():
    ds = year_denoms("MICU", 14) + year_denoms("3W", 14, utype="MEDSURG", vent=0)
    evs = [event(f"E{i}", unit="MICU", day=date(2026, 1 + i % 12, 3 + i // 12), patient=f"P{i}")
           for i in range(15)]
    evs += [event("X<1>", unit="NOPE"), event("D1", unit="3W", etype="CDIFF",
                                               day=date(2026, 2, 5))]
    preds = [predicted("MICU", "CLABSI", 1.5), predicted("3W", "CLABSI", 0.1)]
    return run(ds, evs, preds, policy(org_name="Test <b>&Co"))


@pytest.fixture(scope="module")
def an():
    return build()


@pytest.fixture(scope="module")
def html(an):
    return to_html(an)


def test_document_shell(html):
    assert html.startswith("<!doctype html>") and '<html lang="en">' in html
    assert "<title>HAI rates: " in html and 'name="viewport"' in html


def test_self_contained_no_external_references(html):
    assert not re.search(r"<script[^>]+src=", html)
    assert "<link" not in html and "@import" not in html
    assert not re.search(r"""(src|href)\s*=\s*["']https?:""", html)
    assert "url(http" not in html
    assert set(re.findall(r"https?://[^\s\"'<>)]+", html)) <= {"http://www.w3.org/2000/svg"}


def test_text_is_escaped(html):
    assert "Test &lt;b&gt;&amp;Co" in html and "<b>&Co" not in html
    assert "X<1>" not in html and "X&lt;1&gt;" in html


@pytest.mark.parametrize("section", ["overview", "rates", "sir", "spc", "flags"])
def test_sections_and_nav(html, section):
    assert f'<section id="{section}"' in html and f'href="#{section}"' in html


@pytest.mark.parametrize("rule", list(RULES))
def test_rule_table_lists_every_rule(html, rule):
    assert rule in html


def test_measures_are_labelled(html):
    assert "NHSN-style" in html and "not NHSN baselines" in html


def test_theme_toggle_and_dark_mode(html):
    assert 'id="theme"' in html and "prefers-color-scheme:dark" in html
    assert "backdrop-filter" in html


def test_footer_names_the_tool(html):
    assert "<footer>hai-rates 0.1.0." in html


def test_charts_have_labels(html):
    assert 'aria-label="MICU CLABSI u-chart, ' in html or 'aria-label="All units CLABSI u-chart, ' \
        in html
    assert 'aria-label="SIR with interval by unit and event"' in html


def test_every_header_cell_has_col_scope(html):
    assert "<th" in html and not re.search(r"<th(?![^>]*scope=\"col\")[ >]", html)


def test_charts_sit_in_their_own_horizontal_scroller(html):
    assert html.count("<svg") == html.count('<div class="scroll"><svg')


def test_control_chart_marks_baseline_and_signals(an):
    chart = next(c for c in an.u_charts if c.computed and c.monitoring_signals)
    svg = control_chart(chart)
    assert "baseline period" in svg and 'class="dot sig"' in svg and "<svg" in svg
    # every signal after the baseline is named in text, not only coloured red
    note = svg.split('<p class="note">')[1]
    assert all(p.label in note for p in chart.monitoring_signals)


def test_rate_header_follows_confidence():
    an90 = run(year_denoms("MICU", 14), [event("E1", unit="MICU")], [],
               policy(confidence=0.9))
    assert ">90% CI<" in to_html(an90) and ">95% CI<" not in to_html(an90)


def test_control_chart_uncomputed_is_a_note(an):
    chart = next(c for c in an.u_charts + an.g_charts if not c.computed)
    out = control_chart(chart)
    assert "<svg" not in out and "not computed" in out


def test_headline_charts_prefer_signals(an):
    charts = headline_charts(an)
    assert 0 < len(charts) <= 2
    if any(c.monitoring_signals for c in an.u_charts if c.computed):
        assert charts[0].monitoring_signals


def test_sir_chart_skips_unreliable_rows(an):
    svg = sir_chart(an.sir)
    assert "3W CLABSI" not in svg and "MICU CLABSI" in svg


def test_sir_chart_empty_message():
    assert "No SIR" in sir_chart([])


def test_flag_filter_buttons_only_for_rules_that_fired(html):
    assert 'data-k="HR001"' in html and 'data-k="HR003"' not in html


def test_empty_input_renders():
    out = to_html(run([]))
    assert "no usable months" in out and out.count("<svg") == 0


def test_denominator_free_events_still_render():
    out = to_html(run([denom()], [event("E1")]))
    assert out.startswith("<!doctype html>")
