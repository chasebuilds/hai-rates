"""One test group per flag rule."""

from datetime import date

import pytest
from helpers import AS_OF, M0, denom, event, policy, predicted, rules, run, year_denoms

from hai_rates.quality import LEFT_OUT_RULES, RULES

DAY = date(2026, 1, 10)


def test_rule_set_is_hr001_to_hr012():
    assert list(RULES) == [f"HR{i:03d}" for i in range(1, 13)]
    assert {s for _, s in RULES.values()} == {"error", "warning"}


def test_left_out_rules_are_real_rules():
    assert LEFT_OUT_RULES <= set(RULES)


def test_clean_data_has_no_flags():
    an = run(year_denoms("U1", 3), [event("E1", admit=date(2026, 1, 2))])
    assert an.flags == [] and an.totals["events_counted"] == 1


# --- HR001 ---

def test_hr001_event_in_a_unit_with_no_denominator_row():
    an = run([denom("U1")], [event("E1", unit="NOPE")])
    assert rules(an) == ["HR001"] and an.left_out == {2: "HR001"}
    assert an.totals["events_counted"] == 0


def test_hr001_event_in_a_month_with_no_denominator_row():
    an = run([denom("U1")], [event("E1", day=date(2026, 3, 5))])
    assert rules(an) == ["HR001"] and "no row for that unit and month" in an.flags[0].message


def test_hr001_uses_the_attribution_unit():
    an = run([denom("U1"), denom("U2", pd=500)], [event("E1", unit="U1", attr="U9")])
    assert rules(an) == ["HR001"] and "U9" in an.flags[0].message


def test_hr001_attribution_unit_with_a_row_is_fine():
    an = run([denom("U1"), denom("U2")], [event("E1", unit="U1", attr="U2")])
    assert rules(an) == []


def test_hr001_event_in_a_month_whose_row_is_unusable():
    an = run([denom("U1", bad=("patient_days",))], [event("E1")])
    assert sorted(rules(an)) == ["HR001", "HR009"]
    assert "is unusable" in next(f for f in an.flags if f.rule == "HR001").message


# --- HR002 ---

@pytest.mark.parametrize("field,kw", [("central_line_days", {"cl": 1500}),
                                      ("urinary_catheter_days", {"uc": 1500}),
                                      ("ventilator_days", {"vent": 1500})])
def test_hr002_device_days_over_patient_days(field, kw):
    an = run([denom(pd=1000, **kw)])
    assert rules(an) == ["HR002"] and field in an.flags[0].message


def test_hr002_equal_is_fine():
    assert rules(run([denom(pd=1000, cl=1000)])) == []


def test_hr002_row_is_still_used():
    an = run([denom(pd=1000, cl=1500)])
    assert an.totals["denominator_rows_used"] == 1


def test_hr002_lists_every_device_over_the_limit():
    an = run([denom(pd=100, cl=200, uc=300)])
    assert len(an.flags) == 1 and "central_line_days" in an.flags[0].message \
        and "urinary_catheter_days" in an.flags[0].message


# --- HR003 ---

@pytest.mark.parametrize("etype,kw", [("CLABSI", {"cl": 0}), ("CAUTI", {"uc": 0}),
                                      ("VAE", {"vent": 0})])
def test_hr003_device_event_in_a_zero_device_day_month(etype, kw):
    an = run([denom(**kw)], [event("E1", etype=etype)])
    assert rules(an) == ["HR003"] and an.left_out == {2: "HR003"}


@pytest.mark.parametrize("etype", ["CDIFF", "MRSA"])
def test_hr003_patient_day_events_never_need_device_days(etype):
    assert rules(run([denom(cl=0, uc=0, vent=0)], [event("E1", etype=etype)])) == []


def test_hr003_other_devices_do_not_matter():
    assert rules(run([denom(cl=0)], [event("E1", etype="CAUTI")])) == []


# --- HR004 ---

def test_hr004_duplicate_event_id_leaves_the_later_row_out():
    an = run([denom()], [event("E1"), event("E1", day=date(2026, 1, 20))])
    assert rules(an) == ["HR004"] and an.left_out == {3: "HR004"}
    assert an.flags[0].row == 3 and "line 2" in an.flags[0].message


def test_hr004_three_copies_flag_two_rows():
    an = run([denom()], [event("E1"), event("E1"), event("E1")])
    assert rules(an) == ["HR004", "HR004"]


def test_hr004_ids_are_case_sensitive_text():
    assert rules(run([denom()], [event("e1"), event("E1", day=date(2026, 1, 12))])) == []


# --- HR005 ---

def test_hr005_repeat_inside_the_window_leaves_the_second_out():
    evs = [event("E1", patient="P1"), event("E2", patient="P1", day=date(2026, 1, 20))]
    an = run([denom()], evs)
    assert rules(an) == ["HR005"] and an.left_out == {3: "HR005"}
    assert an.totals["events_counted"] == 1


@pytest.mark.parametrize("gap,flagged", [(13, True), (14, False), (15, False), (1, True)])
def test_hr005_window_boundary(gap, flagged):
    d2 = date(2026, 1, 10).fromordinal(date(2026, 1, 10).toordinal() + gap)
    an = run([denom(), denom(month=date(2026, 2, 1))],
             [event("E1", patient="P1"), event("E2", patient="P1", day=d2)])
    assert (rules(an) == ["HR005"]) is flagged


@pytest.mark.parametrize("window,flagged", [(7, False), (14, True), (30, True)])
def test_hr005_window_is_configurable(window, flagged):
    evs = [event("E1", patient="P1"), event("E2", patient="P1", day=date(2026, 1, 20))]
    an = run([denom()], evs, pol=policy(repeat_window_days=window))
    assert (rules(an) == ["HR005"]) is flagged


def test_hr005_different_type_is_a_new_infection():
    evs = [event("E1", patient="P1"), event("E2", patient="P1", etype="CAUTI",
                                            day=date(2026, 1, 12))]
    assert rules(run([denom()], evs)) == []


def test_hr005_different_patient_is_a_new_infection():
    evs = [event("E1", patient="P1"), event("E2", patient="P2", day=date(2026, 1, 12))]
    assert rules(run([denom()], evs)) == []


def test_hr005_blank_patient_key_is_never_a_repeat():
    evs = [event("E1"), event("E2", day=date(2026, 1, 12))]
    assert rules(run([denom()], evs)) == []


def test_hr005_window_restarts_from_the_last_counted_event():
    evs = [event("E1", patient="P", day=date(2026, 1, 1)),
           event("E2", patient="P", day=date(2026, 1, 10)),
           event("E3", patient="P", day=date(2026, 1, 20))]
    an = run([denom()], evs)
    assert [f.subject for f in an.flags] == ["E2"] and an.totals["events_counted"] == 2


def test_hr005_does_not_count_events_already_left_out():
    evs = [event("E1", patient="P1", unit="NOPE"), event("E2", patient="P1",
                                                         day=date(2026, 1, 12))]
    assert rules(run([denom()], evs)) == ["HR001"]


# --- HR006 ---

def test_hr006_event_soon_after_admission():
    an = run([denom()], [event("E1", admit=date(2026, 1, 9))])
    assert rules(an) == ["HR006"] and an.totals["events_counted"] == 1
    assert "1 days after admission" in an.flags[0].message


@pytest.mark.parametrize("days,flagged", [(0, True), (1, True), (2, False), (5, False)])
def test_hr006_poa_window(days, flagged):
    d = date(2026, 1, 10).fromordinal(date(2026, 1, 10).toordinal() - days)
    assert (rules(run([denom()], [event("E1", admit=d)])) == ["HR006"]) is flagged


def test_hr006_poa_days_is_configurable():
    assert rules(run([denom()], [event("E1", admit=date(2026, 1, 5))],
                     pol=policy(poa_days=7))) == ["HR006"]


def test_hr006_poa_flagged_event_is_excluded_not_flagged():
    an = run([denom()], [event("E1", poa=True, admit=date(2026, 1, 10))])
    assert an.flags == [] and an.totals["events_poa_excluded"] == 1
    assert an.totals["events_counted"] == 0


def test_hr006_counting_poa_events_is_flagged():
    an = run([denom()], [event("E1", poa=True)], pol=policy(count_poa=True))
    assert rules(an) == ["HR006"] and an.totals["events_counted"] == 1
    assert "count_poa" in an.flags[0].message


def test_hr006_unknown_admission_date_is_not_flagged():
    assert rules(run([denom()], [event("E1", admit=None)])) == []


def test_poa_event_does_not_need_a_denominator():
    an = run([denom()], [event("E1", poa=True, unit="NOPE")])
    assert an.flags == []


# --- HR007 / HR008 ---

def test_hr007_missing_date():
    an = run([denom()], [event("E1", day=None, bad=())])
    assert rules(an) == ["HR007"] and an.left_out == {2: "HR007"}


def test_hr007_unreadable_date():
    an = run([denom()], [event("E1", day=None, bad=("date",))])
    assert rules(an) == ["HR007"]


@pytest.mark.parametrize("day,flagged", [(date(2026, 12, 1), False), (date(2026, 12, 2), True),
                                         (date(2027, 6, 1), True)])
def test_hr008_future_date(day, flagged):
    an = run([denom(), denom(month=date(2026, 12, 1))], [event("E1", day=day)])
    assert ("HR008" in rules(an)) is flagged


def test_hr008_depends_on_the_as_of_date():
    an = run([denom()], [event("E1")], as_of=date(2026, 1, 5))
    assert rules(an) == ["HR008"]


# --- HR009 / HR011 / HR012 ---

def test_hr009_bad_denominator_value_leaves_the_row_out():
    an = run([denom(bad=("central_line_days",))])
    assert rules(an) == ["HR009"] and an.totals["denominator_rows_used"] == 0
    assert "central_line_days" in an.flags[0].message


def test_hr009_lists_each_bad_column_in_one_flag():
    an = run([denom(bad=("patient_days", "ventilator_days"))])
    assert len(an.flags) == 1 and "ventilator_days" in an.flags[0].message


def test_hr011_unreadable_month():
    an = run([denom(month=None, bad=("month",))])
    assert rules(an) == ["HR011"] and an.flags[0].source == "denominators"


@pytest.mark.parametrize("col", ["event_type", "poa", "admit_date"])
def test_hr011_unreadable_event_value(col):
    an = run([denom()], [event("E1", bad=(col,))])
    assert rules(an) == ["HR011"] and an.left_out == {2: "HR011"}


def test_hr011_unreadable_predicted_row():
    an = run([denom()], preds=[predicted("U1", "", None, bad=("event_type",))])
    assert rules(an) == ["HR011"] and an.flags[0].source == "predicted"


def test_hr012_duplicate_unit_month_row():
    an = run([denom(), denom(pd=5000)])
    assert rules(an) == ["HR012"] and an.totals["denominator_rows_used"] == 1
    assert "line 2" in an.flags[0].message


# --- HR010 ---

def test_hr010_small_predicted_count_is_flagged_for_do_not_interpret():
    an = run(year_denoms("U1", 1, cl=100), [event("E1")], [predicted("U1", "CLABSI", 1.0)])
    assert rules(an) == ["HR010"] and "do not interpret" in an.flags[0].message


def test_hr010_large_predicted_count_is_fine():
    an = run(year_denoms("U1", 12, cl=1000), [], [predicted("U1", "CLABSI", 1.0)])
    assert rules(an) == []


def test_hr010_is_not_raised_for_the_hospital_row():
    an = run(year_denoms("U1", 1, cl=100), [], [predicted("U1", "CLABSI", 1.0)])
    assert len([f for f in an.flags if f.rule == "HR010"]) == 1


def test_hr010_threshold_comes_from_the_policy():
    an = run(year_denoms("U1", 1, cl=1000), [], [predicted("U1", "CLABSI", 1.0)],
             pol=policy(min_predicted=2.0))
    assert rules(an) == ["HR010"]


def test_hr010_points_at_the_predicted_row():
    an = run(year_denoms("U1", 1, cl=100), [], [predicted("U1", "CAUTI", 1.0, row=7)])
    assert an.flags[0].source == "predicted"


# --- ids, order, totals ---

def test_flag_ids_count_up_within_a_rule():
    an = run([denom()], [event("E1", unit="X"), event("E2", unit="Y")])
    assert [f.id for f in an.flags] == ["HR001-001", "HR001-002"]


def test_flags_are_sorted_by_rule_then_source_then_row():
    an = run([denom(pd=10, cl=50)], [event("E1", unit="X"), event("E1", unit="X")])
    assert rules(an) == ["HR001", "HR002", "HR004"]


def test_severity_follows_the_rule_table():
    an = run([denom(pd=10, cl=50)], [event("E1"), event("E1")])
    assert {f.rule: f.severity for f in an.flags} == {"HR002": "error", "HR004": "warning"}


def test_totals_add_up():
    an = run([denom(pd=10, cl=50)], [event("E1"), event("E1"), event("E3", unit="X")])
    t = an.totals
    assert t["flags"] == len(an.flags) and t["errors"] + t["warnings"] == t["flags"]
    assert t["events_read"] == 3 and t["events_left_out"] == 2 and t["events_counted"] == 1


def test_event_left_out_for_one_reason_is_flagged_once():
    an = run([denom()], [event("E1", day=None, bad=("event_type",))])
    assert sorted(rules(an)) == ["HR007", "HR011"] and an.left_out == {2: "HR011"}


def test_month_constant_is_first_of_month():
    assert M0.day == 1 and AS_OF > M0
