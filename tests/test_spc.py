"""Control charts and the special-cause rules."""

import math
from datetime import date, timedelta

import pytest
from helpers import denom, event, months, policy, year_denoms

from hai_rates import rates, spc
from hai_rates.model import Policy


def ev(zs, **kw):
    return spc.evaluate(list(zs), list(zs), **kw)


def fired(out, rule, side=None):
    return [i for i, s in enumerate(out) if any(r == rule and (side is None or sd == side)
                                                  for r, sd in s)]


# --- the four rules on bare z-scores ---

def test_r1_flags_points_past_the_limit_only():
    out = ev([0, 3.0, 3.01, -3.0, -3.01])
    assert fired(out, "R1", "high") == [2] and fired(out, "R1", "low") == [4]


@pytest.mark.parametrize("limit,idx", [(2.0, [1, 2]), (3.0, [2]), (4.0, [])])
def test_r1_respects_the_limit(limit, idx):
    assert fired(ev([0, 2.5, 3.5], limit=limit), "R1", "high") == idx


def test_r2_run_of_eight_above():
    out = ev([1] * 8)
    assert fired(out, "R2", "high") == [7]


def test_r2_seven_is_not_enough():
    assert fired(ev([1] * 7), "R2") == []


def test_r2_run_keeps_flagging_after_it_starts():
    assert fired(ev([1] * 10), "R2", "high") == [7, 8, 9]


def test_r2_run_below_the_center():
    assert fired(ev([-0.5] * 8), "R2", "low") == [7]


def test_r2_point_on_the_center_line_breaks_the_run():
    assert fired(ev([1] * 4 + [0] + [1] * 4), "R2") == []


def test_r2_switching_sides_resets_the_run():
    assert fired(ev([1] * 5 + [-1] * 5), "R2") == []


@pytest.mark.parametrize("n", [3, 5, 8, 12])
def test_r2_run_length_is_configurable(n):
    assert fired(ev([1] * n, run_length=n), "R2", "high") == [n - 1]
    assert fired(ev([1] * (n - 1), run_length=n), "R2") == []


def test_r3_six_rising_points():
    vals = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]
    out = spc.evaluate(vals, [0] * 6)
    assert fired(out, "R3", "high") == [5]


def test_r3_five_rising_is_not_enough():
    assert fired(spc.evaluate([0.1, 0.2, 0.3, 0.4, 0.5], [0] * 5), "R3") == []


def test_r3_six_falling_points():
    out = spc.evaluate([6, 5, 4, 3, 2, 1], [0] * 6)
    assert fired(out, "R3", "low") == [5]


def test_r3_a_tie_breaks_the_trend():
    assert fired(spc.evaluate([1, 2, 3, 3, 4, 5, 6], [0] * 7), "R3") == []


@pytest.mark.parametrize("n", [3, 4, 6, 9])
def test_r3_trend_length_is_configurable(n):
    vals = list(range(n))
    assert fired(spc.evaluate(vals, [0] * n, trend_length=n), "R3", "high") == [n - 1]


def test_r4_two_of_three_beyond_warning():
    out = ev([0, 2.5, 0, 2.5])
    assert fired(out, "R4", "high") == [1, 3]


def test_r4_two_in_a_row():
    assert fired(ev([2.1, 2.2, 0]), "R4", "high") == [0, 1]


def test_r4_needs_the_same_side():
    assert fired(ev([2.5, 0, -2.5]), "R4") == []


def test_r4_two_of_four_apart_does_not_fire():
    assert fired(ev([2.5, 0, 0, 2.5]), "R4") == []


def test_r4_on_the_low_side():
    assert fired(ev([-2.5, -2.4, 0]), "R4", "low") == [0, 1]


def test_quiet_series_fires_nothing():
    assert all(not s for s in ev([0.3, -0.4, 0.8, -1.2, 0.1, 1.5, -0.7]))


def test_empty_series():
    assert spc.evaluate([], []) == []


def test_run_zs_overrides_the_sides_for_the_run_rule_only():
    values = [1.0] * 8
    out = spc.evaluate(values, [5.0] * 8, run_zs=[-1.0] * 8)
    assert fired(out, "R2", "low") == [7] and fired(out, "R2", "high") == []
    assert fired(out, "R1", "high") == list(range(8))


@pytest.mark.parametrize("kind,side,word", [("u", "high", "adverse"), ("u", "low", "favorable"),
                                            ("g", "high", "favorable"), ("g", "low", "adverse")])
def test_meaning_of_a_signal(kind, side, word):
    assert spc.meaning(kind, side) == word


# --- u-chart ---

def u_dataset(counts, n=1000):
    ds = [denom("A", m, cl=n) for m in months(len(counts))]
    evs = []
    for m, c in zip(months(len(counts)), counts, strict=True):
        evs += [event(f"{m:%m}-{i}", unit="A", day=m.replace(day=1 + i)) for i in range(c)]
    return rates.Index(ds, evs)


def test_u_chart_hand_worked_limits():
    ix = u_dataset([2] * 12 + [7, 2])
    c = spc.u_chart(ix, "A", ["A"], "CLABSI", Policy())
    ubar = 24 / 12000
    sigma = math.sqrt(ubar / 1000)
    assert c.computed and c.center == pytest.approx(ubar * 1000)
    p = c.points[0]
    assert p.ucl == pytest.approx((ubar + 3 * sigma) * 1000)
    assert p.ucl == pytest.approx(6.2426, abs=1e-3) and p.lcl == pytest.approx(0.0)
    assert p.sigma == pytest.approx(sigma * 1000)


def test_u_chart_flags_the_high_month_after_the_baseline():
    ix = u_dataset([2] * 12 + [7, 2])
    c = spc.u_chart(ix, "A", ["A"], "CLABSI", Policy())
    assert [p.label for p in c.monitoring_signals] == ["2026-01"] or c.points[12].signals
    assert ("R1", "high") in c.points[12].signals and not c.points[12].baseline


def test_u_chart_baseline_points_are_marked():
    c = spc.u_chart(u_dataset([2] * 14), "A", ["A"], "CLABSI", Policy())
    assert [p.baseline for p in c.points] == [True] * 12 + [False] * 2


def test_u_chart_limits_move_with_exposure():
    ds = [denom("A", m, cl=n) for m, n in zip(months(14), [1000] * 13 + [250], strict=True)]
    ix = rates.Index(ds, [event(f"E{i}", unit="A", day=date(2026, 1 + i % 12, 3))
                          for i in range(24)])
    c = spc.u_chart(ix, "A", ["A"], "CLABSI", Policy())
    assert c.points[13].ucl > c.points[0].ucl


def test_u_chart_not_computed_below_the_minimum_baseline_events():
    c = spc.u_chart(u_dataset([0] * 11 + [1] * 3), "A", ["A"], "CLABSI", Policy())
    assert not c.computed and "under the minimum" in c.note and c.points == ()


@pytest.mark.parametrize("minimum,computed", [(10, True), (11, False)])
def test_u_min_events_is_configurable(minimum, computed):
    ix = u_dataset([1] * 10 + [0] * 4)
    assert spc.u_chart(ix, "A", ["A"], "CLABSI", policy(u_min_events=minimum)).computed is computed


def test_u_chart_without_baseline_exposure():
    pol = policy(baseline_start=date(2030, 1, 1), baseline_end=date(2030, 12, 1))
    c = spc.u_chart(u_dataset([2] * 14), "A", ["A"], "CLABSI", pol)
    assert not c.computed and "no exposure" in c.note


def test_u_chart_skips_months_with_no_exposure():
    ds = [denom("A", m, cl=0 if i == 3 else 1000) for i, m in enumerate(months(14))]
    ix = rates.Index(ds, [])
    assert spc.u_chart(ix, "A", ["A"], "CLABSI", policy(u_min_events=1)).computed is False
    assert len(spc.u_chart(u_dataset([2] * 14), "A", ["A"], "CLABSI", Policy()).points) == 14


def test_u_chart_no_exposure_at_all():
    c = spc.u_chart(rates.Index([denom(vent=0)], []), "U1", ["U1"], "VAE", Policy())
    assert not c.computed and c.note == "no exposure days"


def test_baseline_window_defaults_to_first_twelve_months():
    ix = u_dataset([1] * 20)
    assert spc.baseline_window(ix, Policy()) == (date(2026, 1, 1), date(2026, 12, 1))


def test_baseline_window_can_be_set():
    pol = policy(baseline_start=date(2026, 3, 1), baseline_end=date(2026, 8, 1))
    assert spc.baseline_window(u_dataset([1] * 20), pol) == (date(2026, 3, 1), date(2026, 8, 1))


def test_baseline_start_alone_gives_twelve_months():
    pol = policy(baseline_start=date(2026, 3, 1))
    assert spc.baseline_window(u_dataset([1] * 20), pol)[1] == date(2027, 2, 1)


def test_u_charts_cover_all_units_and_each_unit_with_exposure():
    ds = year_denoms("A", 14, vent=0) + year_denoms("B", 14, vent=0)
    ix = rates.Index(ds, [event(f"E{i}", unit="A", day=date(2026, 1 + i % 12, 3))
                          for i in range(24)])
    charts = spc.u_charts(ix, Policy())
    assert {c.scope for c in charts} == {rates.ALL_UNITS, "A", "B"}
    assert "VAE" not in {c.etype for c in charts}


def test_u_chart_run_rule_fires_on_a_sustained_shift():
    counts = [2, 1, 3, 2, 2, 1, 3, 2, 2, 2, 1, 3] + [3] * 9
    c = spc.u_chart(u_dataset(counts), "A", ["A"], "CLABSI", Policy())
    assert any(("R2", "high") in p.signals for p in c.points)


# --- g-chart ---

def days_from(start, gaps):
    out = [start]
    for g in gaps:
        out.append(out[-1] + timedelta(days=g + 1))
    return out


def test_event_gaps():
    xs = [date(2026, 1, 1), date(2026, 1, 11), date(2026, 1, 12)]
    assert spc.event_gaps(xs) == [(date(2026, 1, 11), 10), (date(2026, 1, 12), 1)]


def test_event_gaps_sorts_and_needs_two_events():
    assert spc.event_gaps([date(2026, 1, 1)]) == []
    assert spc.event_gaps([date(2026, 1, 5), date(2026, 1, 1)]) == [(date(2026, 1, 5), 4)]


def test_g_chart_hand_worked_center_and_sigma():
    days = days_from(date(2026, 1, 1), [10, 20, 30, 10, 20, 30, 10, 20])
    c = spc.g_chart("A", "CLABSI", days, Policy(), (date(2026, 1, 1), date(2026, 12, 1)))
    gbar = sum([10, 20, 30, 10, 20, 30, 10, 20]) / 8
    assert c.computed and c.center == pytest.approx(gbar)
    assert c.points[0].sigma == pytest.approx(math.sqrt(gbar * (gbar + 1)))


def test_g_chart_upper_limit_is_a_geometric_probability_limit():
    days = days_from(date(2026, 1, 1), [9] * 8)
    c = spc.g_chart("A", "CLABSI", days, Policy(), (date(2026, 1, 1), date(2026, 12, 1)))
    tail = 0.5 * math.erfc(3 / math.sqrt(2))
    p = 1 / 10
    assert c.points[0].ucl == pytest.approx(math.log(tail) / math.log(1 - p) - 1)
    assert c.points[0].ucl > 9 + 3 * math.sqrt(9 * 10)


def test_g_chart_not_computed_with_few_baseline_events():
    days = days_from(date(2026, 1, 1), [10] * 4)
    c = spc.g_chart("A", "CLABSI", days, Policy(), (date(2026, 1, 1), date(2026, 12, 1)))
    assert not c.computed and "under the minimum of 6" in c.note


@pytest.mark.parametrize("minimum,computed", [(5, True), (6, True), (7, False)])
def test_g_min_events_is_configurable(minimum, computed):
    days = days_from(date(2026, 1, 1), [10] * 5)
    c = spc.g_chart("A", "CLABSI", days, policy(g_min_events=minimum),
                    (date(2026, 1, 1), date(2026, 12, 1)))
    assert c.computed is computed


def test_g_chart_flags_a_long_quiet_gap():
    days = days_from(date(2026, 1, 1), [10] * 8)
    days.append(days[-1] + timedelta(days=400))
    c = spc.g_chart("A", "CLABSI", days, Policy(), (date(2026, 1, 1), date(2026, 3, 31)))
    assert c.points[-1].signals and ("R1", "high") in c.points[-1].signals
    assert spc.meaning("g", "high") == "favorable"


def test_g_chart_flags_a_run_of_short_gaps():
    days = days_from(date(2026, 1, 1), [10, 14, 8, 12, 9, 11, 10, 13])
    days += days_from(days[-1] + timedelta(days=2), [1] * 9)[0:]
    c = spc.g_chart("A", "CLABSI", days, Policy(), (date(2026, 1, 1), date(2026, 3, 1)))
    assert any(("R2", "low") in p.signals for p in c.points)


def test_g_chart_same_day_events_have_zero_event_free_days():
    days = [date(2026, 1, 1)] * 2 + days_from(date(2026, 1, 3), [5] * 6)
    c = spc.g_chart("A", "CLABSI", days, Policy(), (date(2026, 1, 1), date(2026, 12, 1)))
    assert c.points[0].value == 0.0


def test_g_chart_every_gap_zero_is_not_computed():
    days = [date(2026, 1, 1)] * 8
    c = spc.g_chart("A", "CLABSI", days, Policy(), (date(2026, 1, 1), date(2026, 12, 1)))
    assert not c.computed


def test_g_chart_records_the_last_event():
    days = days_from(date(2026, 1, 1), [10] * 8)
    c = spc.g_chart("A", "CLABSI", days, Policy(), (date(2026, 1, 1), date(2026, 12, 1)))
    assert c.last_event == days[-1]


def test_days_between_rows_use_all_units_and_each_unit():
    evs = [event("E1", unit="A", day=date(2026, 1, 1)), event("E2", unit="A",
                                                             day=date(2026, 1, 11)),
           event("E3", unit="B", day=date(2026, 1, 21))]
    rows = spc.days_between_rows(evs)
    assert rows[0] == (rates.ALL_UNITS, "CLABSI", date(2026, 1, 11), 10, 9)
    assert (rates.ALL_UNITS, "CLABSI", date(2026, 1, 21), 10, 9) in rows
    assert ("A", "CLABSI", date(2026, 1, 11), 10, 9) in rows and len(rows) == 3


def test_g_charts_skip_scopes_without_events():
    ds = year_denoms("A", 14) + year_denoms("B", 14)
    evs = [event(f"E{i}", unit="A", day=date(2026, 1, 1) + timedelta(days=10 * i))
           for i in range(10)]
    charts = spc.g_charts(rates.Index(ds, evs), evs, Policy())
    assert {(c.scope, c.etype) for c in charts} == {(rates.ALL_UNITS, "CLABSI"),
                                                    ("A", "CLABSI")}
