"""Text, JSON and CSV output on a small known dataset."""

import csv
import io
import json
from datetime import date

import pytest
from helpers import denom, event, policy, predicted, run, year_denoms

from hai_rates import reports
from hai_rates.model import EVENT_TYPES


@pytest.fixture(scope="module")
def an():
    ds = year_denoms("MICU", 14) + year_denoms("3W", 14, utype="MEDSURG", vent=0)
    evs = [event(f"E{i}", unit="MICU", day=date(2026, 1 + i % 12, 3 + i // 12), patient=f"P{i}")
           for i in range(15)]
    evs += [event("D1", unit="3W", etype="CDIFF", day=date(2026, 2, 5)),
            event("X1", unit="NOPE")]
    preds = [predicted("MICU", "CLABSI", 1.5), predicted("3W", "CLABSI", 0.5)]
    return run(ds, evs, preds, policy(org_name="Test Org"))


def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_text_starts_with_title_and_note(an):
    text = reports.to_text(an)
    assert text.startswith("hai-rates report: Test Org\n") and "NHSN-style" in text
    assert "not NHSN baselines" in text or "not an official" in text


@pytest.mark.parametrize("section", ["Summary", "Hospital rates (all units)", "Rates by unit",
                                     "Device utilization ratio", "SIR, observed over predicted",
                                     "Quarterly hospital rates", "Special-cause signals",
                                     "Flags ("])
def test_text_has_every_section(an, section):
    assert section in reports.to_text(an)


def test_text_ends_with_newline_and_has_no_cr(an):
    text = reports.to_text(an)
    assert text.endswith("\n") and "\r" not in text


def test_text_flag_limit(an):
    assert "more (use the flags command)" not in reports.to_text(an, 0)
    assert "... 0 more" not in reports.to_text(an)


def test_text_signal_limit_message():
    ds = year_denoms("A", 24, vent=0)
    evs = [event(f"E{i}", unit="A", day=date(2026 + (i + 12) // 12 - 1, 1 + i % 12, 2),
                 patient=f"P{i}") for i in range(12)]
    evs += [event(f"F{i}-{j}", unit="A", day=date(2027, 1 + i, 2 + j), patient=f"Q{i}{j}")
            for i in range(11) for j in range(6)]
    text = reports.to_text(run(ds, evs, as_of=date(2028, 12, 1)), 1)
    assert "more (use the spc command)" in text


def test_hospital_rate_line_format(an):
    line = reports.rate_line(an.hospital[0])
    assert line[0] == "CLABSI" and len(line) == len(reports.RATE_HEADERS)


def test_table_aligns_columns():
    out = reports.table(["Name", "N"], [["ab", "1"], ["c", "22"]])
    assert out == ["  Name   N", "  ab     1", "  c     22"]


def test_json_is_valid_and_has_every_block(an):
    data = json.loads(reports.to_json(an))
    for key in ("tool", "version", "as_of", "org", "totals", "policy", "hospital", "units",
                "unit_types", "utilization", "monthly", "quarterly", "sir", "u_charts",
                "g_charts", "flags", "rules"):
        assert key in data
    assert data["tool"] == "hai-rates" and data["org"] == "Test Org"


def test_json_hospital_rows_cover_every_type(an):
    data = json.loads(reports.to_json(an))
    assert [r["event_type"] for r in data["hospital"]] == list(EVENT_TYPES)


def test_json_policy_block(an):
    pol = json.loads(reports.to_json(an))["policy"]
    assert pol["repeat_window_days"] == 14 and pol["method"] == "exact"
    assert pol["baseline_start"] == "2026-01-01" and pol["baseline_end"] == "2026-12-01"


def test_json_has_no_nan_and_ends_with_newline(an):
    text = reports.to_json(an)
    assert "NaN" not in text and "Infinity" not in text and text.endswith("\n")


def test_json_rules_block_lists_all_rules(an):
    assert len(json.loads(reports.to_json(an))["rules"]) == 12


def test_rates_csv_header_and_rows(an):
    out = rows(reports.rates_csv(an.unit_rates, "unit"))
    assert list(out[0]) == ["unit", "event_type", "events", "exposure_days", "scale", "rate",
                            "ci_low", "ci_high", "patient_days", "rate_per_10000_patient_days"]
    assert len(out) == 2 * len(EVENT_TYPES)


def test_rates_csv_blank_rate_when_no_exposure(an):
    vae = [r for r in rows(reports.rates_csv(an.unit_rates, "unit"))
           if r["unit"] == "3W" and r["event_type"] == "VAE"][0]
    assert vae["rate"] == "" and vae["ci_low"] == ""


def test_trend_csv_month_and_quarter(an):
    assert len(rows(reports.trend_csv(an, "month"))) == 14 * 5
    assert len(rows(reports.trend_csv(an, "quarter"))) == 5 * 5


def test_utilization_csv(an):
    out = rows(reports.utilization_csv(an))
    assert len(out) == 3 * 3 and out[-1]["unit"] == "All units"


def test_sir_csv(an):
    out = rows(reports.sir_csv(an))
    assert {r["unit"] for r in out} >= {"MICU", "3W", "All units"}
    assert {r["interpretable"] for r in out} <= {"yes", "no"}


def test_spc_csv_columns(an):
    out = rows(reports.spc_csv(an))
    assert list(out[0]) == ["chart", "scope", "event_type", "label", "value", "center", "lcl",
                            "ucl", "z", "baseline", "events", "signals"]


def test_days_between_csv(an):
    out = rows(reports.days_between_csv(an))
    assert out and {"scope", "event_type", "days_since_previous"} <= set(out[0])


def test_events_csv_marks_status(an):
    out = {r["event_id"]: r for r in rows(reports.events_csv(an))}
    assert out["E0"]["status"] == "counted" and out["X1"]["status"] == "left out"
    assert out["X1"]["left_out_rule"] == "HR001"


def test_events_csv_marks_present_on_admission():
    out = rows(reports.events_csv(run([denom()], [event("E1", poa=True)])))
    assert out[0]["status"] == "present on admission" and out[0]["poa"] == "yes"


def test_flags_csv_and_text(an):
    out = rows(reports.flags_csv(an.flags))
    assert out and out[0]["rule"] == "HR001"
    assert reports.flags_csv([]).splitlines() == ["id,rule,severity,source,row,subject,message"]
    assert reports.flags_text([]) == "No flags.\n"
    assert "HR001-001" in reports.flags_text(an.flags)


def test_flags_text_limit_line(an):
    many = an.flags * 3
    assert "2 more" in reports.flags_text(many, len(many) - 2)


def test_spc_counts_and_monitoring_signals(an):
    sc = reports.spc_counts(an)
    assert sc["charts"] >= sc["computed"] >= sc["with_monitoring_signal"]
    assert len(reports.monitoring_signals(an)) >= sc["with_monitoring_signal"]


def test_chart_name_and_signal_text(an):
    c = next(c for c in an.u_charts if c.computed)
    assert reports.chart_name(c).endswith("u-chart")


def test_sir_notes():
    from hai_rates.rates import SirRow
    assert reports.sir_note(SirRow("U", "CLABSI", 1, 0.5, 2.0, 0.1, 9.0, False, "")) \
        == "do not interpret"
    assert reports.sir_note(SirRow("U", "CLABSI", 9, 3, 3.0, 1.4, 5.0, True, "above")) == "above 1"
    assert reports.sir_note(SirRow("U", "CLABSI", 1, 9, 0.1, 0.0, 0.6, True, "below")) == "below 1"
    assert reports.sir_note(SirRow("U", "CLABSI", 3, 3, 1.0, 0.2, 2.9, True, "")) == ""


def test_empty_dataset_reports_render():
    an = run([])
    assert "no usable months" in reports.to_text(an)
    assert json.loads(reports.to_json(an))["totals"]["units"] == 0
