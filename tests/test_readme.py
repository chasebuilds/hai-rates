"""README claims are backed by real output: hand-worked numbers, sample block, links."""

import math
import re
from datetime import date
from pathlib import Path

import pytest
from helpers import denom, event, months, policy, predicted, run

from hai_rates import rates, spc
from hai_rates.analysis import analyze
from hai_rates.cli import build_parser
from hai_rates.loader import load_dataset
from hai_rates.model import Policy
from hai_rates.quality import LEFT_OUT_RULES, RULES
from hai_rates.reports import to_text
from hai_rates.stats import poisson_exact_ci

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
FLAT = " ".join(README.split())

ALLOWED_URLS: set[str] = set()
ALLOWED_PREFIXES = ("https://github.com/chasebuilds/", "https://img.shields.io/",
                    "https://chasebuilds.github.io/")


@pytest.fixture(scope="module")
def demo():
    ds = load_dataset(ROOT / "examples" / "demo")
    return analyze(ds, ds.policy.as_of)


def test_first_line():
    assert README.splitlines()[0] == "# hai-rates"


def test_badge_line_is_second_block():
    badge = README.split("\n\n")[1]
    assert badge.startswith("[![ci](https://github.com/chasebuilds/hai-rates/actions/workflows/"
                            "ci.yml/badge.svg)](https://github.com/chasebuilds/hai-rates/actions)")
    assert "python-3.11%2B-blue" in badge and "license-MIT-green" in badge


def test_top_section_order():
    order = ["**Who it's for:**", "**All data in this repository is synthetic.**",
             "![Overview of the HAI rates report, light theme](docs/overview-light.png)",
             "![u-charts for CLABSI, CAUTI and VAE, dark theme](docs/control-dark.png)",
             "[Live example report](https://chasebuilds.github.io/hai-rates/example-report.html)",
             "## What it answers"]
    at = [README.index(s) for s in order]
    assert at == sorted(at)


@pytest.mark.parametrize("heading", [
    "## What it answers", "## Quickstart", "## Input", "## Policy file",
    "## How the measures are built", "## Flags", "## Hand-worked examples", "## Sample output",
    "## Development", "## Honest limits", "## License"])
def test_sections_present(heading):
    assert f"\n{heading}\n" in README


@pytest.mark.parametrize("name", ["readmit-lab", "bed-census", "denial-lab"])
def test_related_line_links_sibling_repos(name):
    assert f"[{name}](https://github.com/chasebuilds/{name})" in FLAT
    assert "- Related: " in README


@pytest.mark.parametrize("png", ["docs/overview-light.png", "docs/control-dark.png"])
def test_screenshots_exist_and_are_real_images(png):
    data = (ROOT / png).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 50_000


def test_what_it_answers_has_four_to_six_questions():
    sec = README.split("## What it answers")[1].split("\n\n- Stdlib")[0]
    questions = [ln for ln in sec.splitlines() if ln.startswith("- ") and "?" in ln]
    assert 4 <= len(questions) <= 6


def test_rate_example():
    d = denom(cl=1500)
    ev = [event(f"E{i}", day=date(2026, 1, i + 1)) for i in range(3)]
    row = rates.rate_row(rates.Index([d], ev), "U", "CLABSI", Policy())
    assert row.rate == 2.0
    assert "3 / 1,500 x 1,000 = **2.00** per 1,000" in FLAT


def test_utilization_example():
    (cl, _, _) = rates.utilization(rates.Index([denom(pd=1000, cl=400)], []))
    assert cl.ratio == 0.4 and "ratio of **0.40**" in FLAT


def test_sir_example():
    d = [denom(cl=1000)]
    ev = [event(f"E{i}", day=date(2026, 1, i + 1)) for i in range(5)]
    (row, _total) = rates.sir_table(rates.Index(d, ev), [predicted("U1", "CLABSI", 2.5)],
                                  Policy())
    assert row.predicted == 2.5 and row.sir == 2.0
    assert (round(row.ci_low, 2), round(row.ci_high, 2)) == (0.65, 4.67)
    assert tuple(round(x, 2) for x in poisson_exact_ci(5)) == (1.62, 11.67)
    for s in ("is an SIR of **2.00**", "**0.65 to 4.67**", "1.62 to 11.67"):
        assert s in FLAT, s


def test_zero_event_example():
    assert round(poisson_exact_ci(0)[1], 2) == 3.69 and "= **3.69** events" in FLAT


def test_u_chart_example():
    ds = [denom("A", m, cl=1000) for m in months(14)]
    ev = []
    for m in months(12):
        ev += [event(f"{m:%m}-{i}", unit="A", day=m.replace(day=1 + i)) for i in range(2)]
    ev += [event(f"X{i}", unit="A", day=date(2027, 1, 1 + i)) for i in range(7)]
    c = spc.u_chart(rates.Index(ds, ev), "A", ["A"], "CLABSI", Policy())
    assert c.center == pytest.approx(2.0)
    assert round(c.points[0].ucl, 2) == 6.24 and round(3 * math.sqrt(0.002 / 1000) * 1000, 3) \
        == 4.243
    assert ("R1", "high") in c.points[12].signals
    assert "= **6.24** per 1,000" in FLAT and "a month with 7 events signals" in FLAT


def test_g_chart_example():
    limit = math.log(0.5 * math.erfc(3 / math.sqrt(2))) / math.log(0.9) - 1
    assert round(limit, 1) == 61.7 and "about **61.7** days" in FLAT


@pytest.mark.parametrize("gap,counted", [(13, 1), (14, 2)])
def test_repeat_window_example(gap, counted):
    d2 = date(2026, 1, 10).fromordinal(date(2026, 1, 10).toordinal() + gap)
    an = run([denom(), denom(month=date(2026, 2, 1))],
             [event("E1", patient="P"), event("E2", patient="P", day=d2)])
    assert an.totals["events_counted"] == counted
    assert "13 days apart count once" in FLAT and "14 days apart both count" in FLAT


def test_demo_totals(demo):
    by = {r.etype: r for r in demo.hospital}
    r = by["CLABSI"]
    assert (r.events, round(r.exposure), round(r.rate, 2)) == (43, 31146, 1.38)
    assert (round(r.ci_low, 2), round(r.ci_high, 2)) == (1.00, 1.86)
    sir = {(s.key, s.etype): s for s in demo.sir}
    h, m = sir[(rates.ALL_UNITS, "CLABSI")], sir[("MICU", "CLABSI")]
    assert (h.observed, round(h.predicted, 2), round(h.sir, 2)) == (29, 15.04, 1.93)
    assert (round(h.ci_low, 2), round(h.ci_high, 2)) == (1.29, 2.77)
    assert (m.observed, round(m.predicted, 2), round(m.sir, 2)) == (19, 6.03, 3.15)
    for s in ("1.38 per 1,000 central line days (43 events over 31,146 line days",
              "interval 1.00 to 1.86", "hospital SIR is 1.93 (29 observed, 15.04 predicted",
              "interval 1.29 to 2.77", "MICU SIR is 3.15 (19 observed, 6.03 predicted"):
        assert s in FLAT, s


def test_demo_control_chart_numbers(demo):
    c = next(c for c in demo.u_charts if c.scope == rates.ALL_UNITS and c.etype == "CLABSI")
    sig = c.monitoring_signals
    assert [p.label for p in sig] == ["2026-08", "2026-09", "2026-10"]
    assert [round(p.value, 2) for p in sig] == [4.07, 4.98, 4.07]
    assert all(3.3 <= p.ucl < 3.4 for p in sig)
    assert "(4.07, 4.98 and 4.07 per 1,000 line days against limits near 3.3)" in FLAT


def test_demo_utilization_numbers(demo):
    by = {(d.key, d.device): d.ratio for d in demo.utilization}
    assert round(by[("MICU", "central_line_days")], 3) == 0.610
    assert round(by[("MICU", "urinary_catheter_days")], 3) == 0.722
    assert round(by[(rates.ALL_UNITS, "central_line_days")], 3) == 0.224
    assert "ratio of 0.610 (the hospital as a whole is 0.224)" in FLAT
    assert "urinary catheter ratio of 0.722" in FLAT


def test_demo_unreliable_sir_numbers(demo):
    bad = [r for r in demo.sir if r.key != rates.ALL_UNITS and not r.reliable]
    assert len(bad) == 6
    rehab = next(r for r in bad if (r.key, r.etype) == ("REHAB", "CLABSI"))
    assert round(rehab.predicted, 2) == 0.17
    assert "Six unit rows have a predicted count under 1" in FLAT
    assert "REHAB CLABSI at 0.17 predicted" in FLAT


def test_demo_flag_numbers(demo):
    t = demo.totals
    assert (t["events_read"], t["events_counted"], t["events_poa_excluded"],
            t["events_left_out"]) == (244, 200, 19, 25)
    assert (t["flags"], t["errors"], t["warnings"]) == (45, 26, 19)
    assert "244 events were read, 200 counted, 19 were present on admission and 25 were left out" \
        in FLAT
    assert "45 flags (26 error, 19 warning)" in FLAT


def test_sample_output_matches_real_report(demo):
    m = re.search(r"<!-- sample-start -->\n```text\n(.*?)```\n<!-- sample-end -->", README, re.S)
    assert m, "sample block missing"
    assert to_text(demo).startswith(m.group(1))


def test_policy_block_matches_demo_policy():
    text = (ROOT / "examples" / "demo" / "policy.toml").read_text(encoding="utf-8")
    block = re.search(r"## Policy file\n\n```toml\n(.*?)```", README, re.S).group(1)
    assert block == text


@pytest.mark.parametrize("rule", list(RULES))
def test_flag_table_lists_every_rule_with_the_right_severity(rule):
    title, sev = RULES[rule]
    m = re.search(rf"\| {rule} \| (.*?) \| (error|warning) \| (yes|no) \|", README)
    assert m and m.group(1) == title and m.group(2) == sev
    assert m.group(3) == ("yes" if rule in LEFT_OUT_RULES else "no")


def test_rule_range_stated():
    assert "`HR001` to `HR012`" in README and len(RULES) == 12


def test_urls_are_allowlisted():
    urls = re.findall(r"https?://[^\s)\]>\"'`]+", README)
    assert urls
    for url in urls:
        assert url in ALLOWED_URLS or url.startswith(ALLOWED_PREFIXES), url


def test_quickstart_commands_exist():
    parser = build_parser()
    cmds = set(parser._subparsers._group_actions[0].choices)
    used = set(re.findall(r"^hai-rates (\w+)", README, re.M))
    assert used and used <= cmds and {"report", "flags", "rates", "sir", "spc", "events",
                                      "demo"} <= used


@pytest.mark.parametrize("phrase", [
    "synthetic data only", "not an official", "not nhsn baselines", "not a reporting or compliance",
    "not affiliated", "not medical, legal or compliance advice", "do not interpret",
    "does no case finding"])
def test_honest_limits_content(phrase):
    limits = " ".join(README.split("## Honest limits")[1].split("## License")[0].lower().split())
    assert phrase in limits or phrase in FLAT.lower()


def test_synthetic_and_no_phi_stated():
    assert "All data in this repository is synthetic" in FLAT
    assert "no real patient" in FLAT.lower() and "protected health information (PHI)" in FLAT


def test_modeled_on_nhsn_style_not_official():
    assert "modeled on NHSN-style surveillance definitions" in FLAT.lower() or \
        "Modeled on NHSN-style surveillance definitions" in FLAT
    assert "predicted values in the demo are illustrative, not NHSN baselines" in FLAT


@pytest.mark.parametrize("word", ["hometown", "my school", "university", "college", "my family",
                                  "athlet", "varsity"])
def test_no_personal_context_in_readme(word):
    assert word not in README.lower()


def test_relative_links_resolve():
    for target in re.findall(r"\]\(([^)#:]+)\)", README):
        assert (ROOT / target).exists(), target


def test_readme_defaults_match_policy_defaults():
    d = Policy()
    assert (d.repeat_window_days, d.poa_days, d.run_length, d.trend_length, d.limit_sigma,
            d.warn_sigma, d.g_min_events, d.u_min_events, d.confidence, d.min_predicted) == (
        14, 2, 8, 6, 3.0, 2.0, 6, 10, 0.95, 1.0)
    for s in ("repeat_window_days = 14", "poa_days = 2", "count_poa = false", "run_length = 8",
              "trend_length = 6", "limit_sigma = 3.0", "warn_sigma = 2.0", "g_min_events = 6",
              "u_min_events = 10", "confidence = 0.95", 'method = "exact"',
              "min_predicted = 1.0"):
        assert s in README
    assert "at least 10 events" in FLAT and "at least 6 events" in FLAT


def test_wording_uses_flags_and_review():
    assert "flag" in README.lower() and "review" in README.lower()


def test_policy_override_changes_hand_example():
    an = run([denom(), denom(month=date(2026, 2, 1))],
             [event("E1", patient="P"), event("E2", patient="P", day=date(2026, 1, 20))],
             pol=policy(repeat_window_days=7))
    assert an.totals["events_counted"] == 2
