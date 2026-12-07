"""Rates, device utilization, SIR and trends, with hand-worked numbers."""

from datetime import date

import pytest
from helpers import denom, event, months, policy, predicted, run, year_denoms

from hai_rates import rates
from hai_rates.model import EVENT_TYPES, Policy, add_months, month_key, quarter_key, scale_for
from hai_rates.stats import poisson_exact_ci, poisson_midp_ci


def index(denoms, events=()):
    return rates.Index(denoms, list(events))


def test_rate_per_thousand():
    assert rates.rate(3, 1500, 1000) == 2.0
    assert rates.rate(0, 1500, 1000) == 0.0


def test_rate_without_exposure_is_none():
    assert rates.rate(2, 0, 1000) is None


@pytest.mark.parametrize("etype,scale", [("CLABSI", 1000), ("CAUTI", 1000), ("VAE", 1000),
                                         ("CDIFF", 10000), ("MRSA", 10000)])
def test_scale_by_type(etype, scale):
    assert scale_for(etype) == scale


@pytest.mark.parametrize("etype,col", [("CLABSI", "cl"), ("CAUTI", "uc"), ("VAE", "vent"),
                                       ("CDIFF", "pd"), ("MRSA", "pd")])
def test_rate_row_uses_the_matching_exposure(etype, col):
    d = denom(pd=2000, cl=500, uc=800, vent=250)
    ev = [event(f"E{i}", etype=etype, day=date(2026, 1, 5 + i)) for i in range(2)]
    row = rates.rate_row(index([d], ev), "X", etype, Policy())
    exposure = {"cl": 500, "uc": 800, "vent": 250, "pd": 2000}[col]
    assert row.events == 2 and row.exposure == exposure
    assert row.rate == pytest.approx(2 / exposure * scale_for(etype))


def test_hand_worked_clabsi_rate_and_interval():
    d = denom(cl=1500)
    ev = [event(f"E{i}", day=date(2026, 1, i + 1)) for i in range(3)]
    row = rates.rate_row(index([d], ev), "U1", "CLABSI", Policy())
    lo, hi = poisson_exact_ci(3)
    assert row.rate == 2.0
    assert row.ci_low == pytest.approx(lo / 1500 * 1000)
    assert row.ci_high == pytest.approx(hi / 1500 * 1000)


def test_rate_per_ten_thousand_patient_days_is_reported_for_every_type():
    d = denom(pd=2500, cl=400)
    ev = [event("E1"), event("E2", day=date(2026, 1, 12))]
    row = rates.rate_row(index([d], ev), "U1", "CLABSI", Policy())
    assert row.rate_pd == pytest.approx(2 / 2500 * 10000)


def test_mid_p_interval_is_used_when_asked():
    d = denom(cl=1000)
    ev = [event("E1")]
    row = rates.rate_row(index([d], ev), "U1", "CLABSI", policy(method="mid-p"))
    lo, hi = poisson_midp_ci(1)
    assert row.ci_high == pytest.approx(hi)
    assert row.ci_low == pytest.approx(lo)


def test_confidence_changes_the_interval():
    d = denom(cl=1000)
    ev = [event("E1")]
    wide = rates.rate_row(index([d], ev), "U", "CLABSI", policy(confidence=0.99))
    narrow = rates.rate_row(index([d], ev), "U", "CLABSI", policy(confidence=0.9))
    assert wide.ci_high > narrow.ci_high and wide.ci_low < narrow.ci_low


def test_zero_exposure_has_no_rate_or_interval():
    row = rates.rate_row(index([denom(vent=0)]), "U1", "VAE", Policy())
    assert row.rate is None and row.ci_low is None and row.ci_high is None


def test_events_count_under_the_attribution_unit():
    ds = [denom("A"), denom("B")]
    ev = [event("E1", unit="A", attr="B")]
    ix = index(ds, ev)
    assert ix.events("CLABSI", ["B"]) == 1 and ix.events("CLABSI", ["A"]) == 0


def test_index_ignores_denominator_rows_without_a_month():
    ix = index([denom(), denom("Z", month=None)])
    assert ix.units == ["U1"]


def test_first_row_for_a_unit_month_wins():
    ix = index([denom(pd=1000), denom(pd=9999, row=3)])
    assert ix.patient_days() == 1000


def test_index_unit_type_and_months():
    ix = index(year_denoms("A", 3) + year_denoms("B", 3, utype="MEDSURG"))
    assert ix.unit_type == {"A": "ICU", "B": "MEDSURG"} and len(ix.months) == 3


def test_device_utilization_ratio():
    rows = rates.utilization(index([denom(pd=1000, cl=400, uc=500, vent=100)]))
    by = {r.device: r.ratio for r in rows}
    assert by == {"central_line_days": 0.4, "urinary_catheter_days": 0.5,
                  "ventilator_days": 0.1}


def test_utilization_without_patient_days_is_none():
    rows = rates.utilization(index([]))
    assert all(r.ratio is None for r in rows)


def test_utilization_table_has_each_unit_then_all_units():
    ix = index([denom("A"), denom("B", cl=100)])
    rows = rates.utilization_table(ix)
    assert [r.key for r in rows[::3]] == ["A", "B", rates.ALL_UNITS]
    last = {r.device: r for r in rows[-3:]}
    assert last["central_line_days"].ratio == pytest.approx(500 / 2000)


def test_unit_and_type_groups():
    ix = index([denom("A"), denom("B", utype="MEDSURG"), denom("C", utype="MEDSURG")])
    assert rates.unit_groups(ix) == {"A": ["A"], "B": ["B"], "C": ["C"]}
    assert rates.type_groups(ix) == {"ICU": ["A"], "MEDSURG": ["B", "C"]}


def test_rate_table_has_every_type_per_group():
    ix = index([denom("A"), denom("B")])
    table = rates.rate_table(ix, rates.unit_groups(ix), Policy())
    assert len(table) == 2 * len(EVENT_TYPES)
    assert [r.etype for r in table[:5]] == list(EVENT_TYPES)


def test_hospital_roll_up_sums_units():
    ds = [denom("A", cl=300), denom("B", cl=700)]
    ev = [event("E1", unit="A"), event("E2", unit="B"), event("E3", unit="B",
                                                              day=date(2026, 1, 20))]
    row = rates.rate_row(index(ds, ev), rates.ALL_UNITS, "CLABSI", Policy())
    assert row.events == 3 and row.exposure == 1000 and row.rate == 3.0


def test_trend_table_by_month_and_quarter():
    ds = year_denoms("A", 6)
    ev = [event("E1", day=date(2026, 1, 3), unit="A"), event("E2", day=date(2026, 5, 3),
                                                             unit="A")]
    ix = index(ds, ev)
    monthly = rates.trend_table(ix, Policy(), "month")
    quarterly = rates.trend_table(ix, Policy(), "quarter")
    assert [k for k, _ in monthly] == [month_key(m) for m in months(6)]
    assert [k for k, _ in quarterly] == ["2026Q1", "2026Q2"]
    q1, q2 = (rows[0] for _, rows in quarterly)
    assert (q1.events, q1.exposure, q2.events) == (1, 1200, 1)
    assert q1.rate == pytest.approx(1 / 1200 * 1000)


def test_unit_trend_rows_are_keyed_by_unit_and_period():
    ix = index(year_denoms("A", 3))
    rows = rates.unit_trend_rows(ix, Policy(), "quarter")
    assert {r.key for r in rows} == {"A 2026Q1"} and len(rows) == 5


@pytest.mark.parametrize("m,key", [(date(2026, 1, 1), "2026-01"), (date(2026, 12, 1), "2026-12")])
def test_month_key(m, key):
    assert month_key(m) == key


@pytest.mark.parametrize("m,key", [(date(2026, 1, 15), "2026Q1"), (date(2026, 3, 31), "2026Q1"),
                                   (date(2026, 4, 1), "2026Q2"), (date(2026, 12, 1), "2026Q4")])
def test_quarter_key(m, key):
    assert quarter_key(m) == key


@pytest.mark.parametrize("start,n,want", [(date(2026, 1, 1), 1, date(2026, 2, 1)),
                                          (date(2026, 12, 1), 1, date(2027, 1, 1)),
                                          (date(2026, 3, 1), -3, date(2025, 12, 1)),
                                          (date(2026, 1, 1), 24, date(2028, 1, 1))])
def test_add_months(start, n, want):
    assert add_months(start, n) == want


# --- SIR ---

def sir_for(observed, rate, exposure=1000, **pol):
    ds = [denom(cl=exposure)]
    ev = [event(f"E{i}", day=date(2026, 1, 1 + i)) for i in range(observed)]
    return rates.sir_table(index(ds, ev), [predicted("U1", "CLABSI", rate)], policy(**pol))


def test_hand_worked_sir():
    row = sir_for(5, 2.5)[0]
    assert row.predicted == pytest.approx(2.5) and row.sir == 2.0
    lo, hi = poisson_exact_ci(5)
    assert row.ci_low == pytest.approx(lo / 2.5) and row.ci_high == pytest.approx(hi / 2.5)
    assert row.reliable and row.signal == ""


def test_sir_above_one_when_interval_excludes_one():
    row = sir_for(12, 2.0, exposure=2000)[0]
    assert row.predicted == pytest.approx(4.0) and row.sir == 3.0 and row.signal == "above"


def test_sir_below_one_when_interval_excludes_one():
    row = sir_for(1, 1.0, exposure=20000)[0]
    assert row.predicted == pytest.approx(20.0) and row.signal == "below"


def test_sir_under_the_minimum_predicted_never_signals():
    # 5 observed over 0.5 predicted: the interval excludes 1, but the row is not interpreted.
    row = sir_for(5, 0.5)[0]
    assert not row.reliable and row.ci_low > 1 and row.signal == ""


def test_sir_with_zero_observed_has_zero_sir_and_an_upper_bound():
    row = sir_for(0, 3.0)[0]
    assert row.sir == 0 and row.ci_low == 0 and row.ci_high == pytest.approx(3.688879 / 3, rel=1e-5)


def test_sir_predicted_under_minimum_is_not_reliable():
    assert not sir_for(1, 0.4)[0].reliable
    assert sir_for(1, 1.0)[0].reliable


@pytest.mark.parametrize("minimum,reliable", [(0.5, True), (1.0, True), (1.5, False)])
def test_min_predicted_is_configurable(minimum, reliable):
    assert sir_for(1, 1.0, min_predicted=minimum)[0].reliable is reliable


def test_sir_with_zero_predicted_is_undefined():
    row = sir_for(1, 0.0)[0]
    assert row.sir is None and row.ci_low is None and not row.reliable


def test_hospital_sir_pools_observed_and_predicted():
    ds = [denom("A", cl=1000), denom("B", cl=1000)]
    ev = [event("E1", unit="A"), event("E2", unit="B"), event("E3", unit="B",
                                                              day=date(2026, 1, 20))]
    preds = [predicted("A", "CLABSI", 1.0), predicted("B", "CLABSI", 2.0)]
    rows = rates.sir_table(index(ds, ev), preds, Policy())
    total = rows[-1]
    assert (total.key, total.observed) == (rates.ALL_UNITS, 3)
    assert total.predicted == pytest.approx(3.0) and total.sir == 1.0


def test_sir_window_limits_months():
    ds = year_denoms("A", 6)
    ev = [event("E1", unit="A", day=date(2026, 1, 3)), event("E2", unit="A",
                                                             day=date(2026, 5, 3))]
    pol = policy(sir_start=date(2026, 4, 1), sir_end=date(2026, 6, 1))
    (row, _total) = rates.sir_table(index(ds, ev), [predicted("A", "CLABSI", 1.0)], pol)
    assert row.observed == 1 and row.predicted == pytest.approx(1.2)


def test_sir_uses_each_unit_exposure():
    ds = [denom("A", cl=100), denom("B", cl=900)]
    rows = rates.sir_table(index(ds), [predicted("A", "CLABSI", 1.0),
                                       predicted("B", "CLABSI", 1.0)], Policy())
    assert [round(r.predicted, 2) for r in rows[:2]] == [0.1, 0.9]


def test_predicted_for_unknown_unit_is_ignored():
    assert rates.sir_table(index([denom("A")]), [predicted("ZZ", "CLABSI", 1.0)], Policy()) == []


def test_bad_or_missing_predicted_rows_are_not_valid():
    rows = [predicted("A", "CLABSI", None), predicted("A", "CAUTI", 1.0, bad=("x",)),
            predicted("A", "VAE", 1.0)]
    assert [p.etype for p in rates.valid_predicted(rows)] == ["VAE"]


def test_later_duplicate_predicted_row_is_ignored():
    rows = [predicted("A", "CLABSI", 1.0), predicted("A", "CLABSI", 5.0, row=3)]
    assert [p.rate for p in rates.valid_predicted(rows)] == [1.0]


def test_patient_day_type_sir_uses_patient_days():
    ds = [denom(pd=10000)]
    ev = [event(f"E{i}", etype="CDIFF", day=date(2026, 1, 1 + i)) for i in range(6)]
    (row, _total) = rates.sir_table(index(ds, ev), [predicted("U1", "CDIFF", 5.0)], Policy())
    assert row.predicted == pytest.approx(5.0) and row.sir == pytest.approx(1.2)


def test_mid_p_sir_interval_is_narrower():
    exact = sir_for(4, 3.0)[0]
    mid = sir_for(4, 3.0, method="mid-p")[0]
    assert mid.ci_high < exact.ci_high and mid.ci_low > exact.ci_low


def test_analysis_sir_matches_table():
    an = run(year_denoms("U1", 12), [event("E1")], [predicted("U1", "CLABSI", 1.0)])
    assert an.sir[0].predicted == pytest.approx(4.8)
