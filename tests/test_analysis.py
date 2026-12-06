from datetime import date

import pytest
from helpers import AS_OF, denom, event, policy, predicted, run, year_denoms

from hai_rates import rates
from hai_rates.model import EVENT_TYPES


def test_totals_for_a_small_dataset():
    an = run(year_denoms("A", 3), [event("E1", unit="A"), event("E2", unit="A", poa=True)])
    t = an.totals
    assert (t["events_read"], t["events_counted"], t["events_poa_excluded"]) == (2, 1, 1)
    assert (t["units"], t["months"], t["denominator_rows"], t["flags"]) == (1, 3, 3, 0)


def test_first_and_last_month():
    an = run(year_denoms("A", 5))
    assert (an.first, an.last) == (date(2026, 1, 1), date(2026, 5, 1))


def test_empty_analysis():
    an = run([])
    assert an.first is None and an.last is None and an.totals["units"] == 0
    assert [r.rate for r in an.hospital] == [None] * len(EVENT_TYPES)


def test_hospital_rows_cover_every_type():
    an = run(year_denoms("A", 2))
    assert [r.etype for r in an.hospital] == list(EVENT_TYPES)
    assert {r.key for r in an.hospital} == {rates.ALL_UNITS}


def test_unit_and_type_tables():
    an = run(year_denoms("A", 2) + year_denoms("B", 2, utype="MEDSURG"))
    assert len(an.unit_rates) == 2 * len(EVENT_TYPES)
    assert {r.key for r in an.type_rates} == {"ICU", "MEDSURG"}


def test_monthly_and_quarterly_are_hospital_wide():
    an = run(year_denoms("A", 6))
    assert len(an.monthly) == 6 and [k for k, _ in an.quarterly] == ["2026Q1", "2026Q2"]


def test_baseline_follows_the_policy():
    an = run(year_denoms("A", 24), pol=policy(baseline_start=date(2026, 6, 1)))
    assert an.baseline == (date(2026, 6, 1), date(2027, 5, 1))


def test_events_only_count_in_a_valid_unit_month():
    an = run(year_denoms("A", 2), [event("E1", unit="A", day=date(2026, 5, 1))])
    assert an.totals["events_counted"] == 0 and an.hospital[0].events == 0


def test_org_and_as_of_are_carried_through():
    an = run([denom()], pol=policy(org_name="X"))
    assert an.org == "X" and an.as_of == AS_OF


def test_poa_events_are_kept_out_of_the_rate():
    an = run([denom(cl=1000)], [event("E1", poa=True), event("E2", day=date(2026, 1, 20))])
    assert an.hospital[0].events == 1 and an.hospital[0].rate == 1.0


def test_count_poa_policy_adds_them_back():
    an = run([denom(cl=1000)], [event("E1", poa=True)], pol=policy(count_poa=True))
    assert an.hospital[0].events == 1


def test_attribution_moves_the_event_between_units():
    an = run([denom("A"), denom("B")], [event("E1", unit="A", attr="B")])
    by = {(r.key, r.etype): r.events for r in an.unit_rates}
    assert by[("A", "CLABSI")] == 0 and by[("B", "CLABSI")] == 1


def test_sir_rows_follow_predicted_rows():
    an = run(year_denoms("A", 12), [event("E1", unit="A")],
             [predicted("A", "CLABSI", 1.0), predicted("A", "CAUTI", 1.0)])
    assert [(r.key, r.etype) for r in an.sir] == [("A", "CLABSI"), ("A", "CAUTI"),
                                                  (rates.ALL_UNITS, "CLABSI"),
                                                  (rates.ALL_UNITS, "CAUTI")]


@pytest.mark.parametrize("n", [1, 5, 13])
def test_flag_totals_match_the_list(n):
    an = run([denom()], [event(f"E{i}", unit="NOPE") for i in range(n)])
    assert an.totals["flags"] == n == len(an.flags)
