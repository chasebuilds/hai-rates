"""The generator is seeded, deterministic, and matches the committed examples byte for byte."""

import csv
import io
import random
import re
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from hai_rates import rates
from hai_rates.analysis import analyze
from hai_rates.cli import write_outputs
from hai_rates.demo import (
    AS_OF,
    CLUSTER,
    FIRST,
    N_MONTHS,
    PLANTED,
    POLICY_TOML,
    SEED,
    UNITS,
    generate,
    write_demo,
)
from hai_rates.loader import load_dataset
from hai_rates.quality import RULES

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "demo"
INPUTS = ["denominators.csv", "events.csv", "policy.toml", "predicted.csv"]
OUTPUTS = ["report.txt", "report.json", "unit_rates.csv", "monthly_rates.csv",
           "quarterly_rates.csv", "utilization.csv", "sir.csv", "spc_points.csv",
           "days_between.csv", "flags.csv", "events_out.csv", "report.html"]


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo") / "demo"
    write_demo(d)
    write_outputs(d, d / "out")
    return d


@pytest.fixture(scope="module")
def files():
    return generate(SEED)


@pytest.fixture(scope="module")
def ds():
    return load_dataset(EX)


@pytest.fixture(scope="module")
def an(ds):
    return analyze(ds, ds.policy.as_of)


def test_generate_is_deterministic(files):
    assert generate(SEED) == files


def test_other_seed_gives_other_data(files):
    assert generate(SEED + 1)["events.csv"] != files["events.csv"]


def test_default_seed_value():
    assert SEED == 20261251


def test_generate_does_not_touch_global_random():
    random.seed(5)
    before = random.random()
    random.seed(5)
    generate(SEED)
    assert random.random() == before


def test_generate_keys_are_the_committed_inputs(files):
    assert sorted(files) == INPUTS
    assert sorted(p.name for p in EX.iterdir() if p.is_file()) == INPUTS


@pytest.mark.parametrize("name", INPUTS)
def test_inputs_match_committed(demo, name):
    assert (demo / name).read_bytes() == (EX / name).read_bytes()


@pytest.mark.parametrize("name", OUTPUTS)
def test_outputs_match_committed(demo, name):
    assert (demo / "out" / name).read_bytes() == (EX / "out" / name).read_bytes()


def test_html_example_matches(demo):
    assert (demo / "out" / "report.html").read_bytes() == (
        ROOT / "docs" / "example-report.html").read_bytes()


def test_policy_text_matches_constant():
    assert (EX / "policy.toml").read_text(encoding="utf-8") == POLICY_TOML


@pytest.mark.parametrize("rule,n", sorted(PLANTED.items()))
def test_each_rule_fires_exactly_the_planted_number_of_times(an, rule, n):
    assert sum(f.rule == rule for f in an.flags) == n


def test_planted_rules_cover_every_rule():
    assert set(PLANTED) == set(RULES)


def test_flag_total_equals_plan(an):
    assert len(an.flags) == sum(PLANTED.values())


def test_no_unplanted_flags(an):
    assert Counter(f.rule for f in an.flags) == Counter(PLANTED)


def test_window_constants():
    assert FIRST == date(2024, 11, 1) and N_MONTHS == 24 and AS_OF == date(2026, 12, 1)


def test_seven_units_in_four_types():
    assert len(UNITS) == 7 and {u.utype for u in UNITS} == {"ICU", "MEDSURG", "STEPDOWN", "REHAB"}


def test_units_and_patient_keys_look_synthetic(ds):
    assert {d.unit for d in ds.denoms} == {u.name for u in UNITS}
    assert all(re.fullmatch(r"P\d{6}", e.patient) for e in ds.events)
    assert all(re.fullmatch(r"E\d{5}", e.event_id) for e in ds.events)


def test_denominator_header(files):
    assert files["denominators.csv"].splitlines()[0] == (
        "unit,month,unit_type,patient_days,central_line_days,urinary_catheter_days,"
        "ventilator_days")


def test_event_header(files):
    assert files["events.csv"].splitlines()[0] == (
        "event_id,unit,date,event_type,poa,attribution_unit,patient_key,admit_date")


def test_csv_round_trips_with_lf_only(files):
    rows = list(csv.DictReader(io.StringIO(files["events.csv"])))
    assert len(rows) == 244 and "\r" not in files["events.csv"]


def test_one_denominator_row_per_unit_and_month_plus_planted_defects(ds):
    assert len(ds.denoms) == 7 * 24 + PLANTED["HR012"]


def test_every_event_type_appears(an):
    assert {e.etype for e in an.counted} == {"CLABSI", "CAUTI", "VAE", "CDIFF", "MRSA"}


def test_poa_events_exist_and_are_excluded(an):
    assert len(an.poa_excluded) == 19 and all(e.poa for e in an.poa_excluded)


def test_some_events_are_attributed_to_another_unit(ds):
    assert sum(1 for e in ds.events if e.attr_unit) > 10


def test_only_icus_use_ventilators(ds):
    vent = {d.unit for d in ds.denoms if d.ventilator_days}
    assert vent == {"MICU", "SICU"}


def test_device_utilization_is_highest_in_the_icus(an):
    cl = {d.key: d.ratio for d in an.utilization if d.device == "central_line_days"}
    assert min(cl["MICU"], cl["SICU"]) > 3 * max(cl["3W"], cl["4N"], cl["5N"])


def test_planted_signal_is_found_on_the_hospital_clabsi_chart(an):
    c = next(c for c in an.u_charts if c.scope == rates.ALL_UNITS and c.etype == "CLABSI")
    flagged = {p.label for p in c.monitoring_signals}
    assert flagged == {"2026-08", "2026-09", "2026-10"}
    assert all(("R1", "high") in p.signals for p in c.monitoring_signals)


def test_planted_cluster_months_match_the_constant():
    months = CLUSTER[("MICU", "CLABSI")]
    assert set(months) == {date(2026, 8, 1), date(2026, 9, 1), date(2026, 10, 1)}


def test_no_other_chart_signals_after_the_baseline(an):
    keys = {(c.scope, c.etype, c.kind) for c in [*an.u_charts, *an.g_charts]
            if c.computed and c.monitoring_signals}
    assert {k[1] for k in keys} == {"CLABSI"}


def test_micu_clabsi_sir_is_above_one(an):
    row = next(r for r in an.sir if r.key == "MICU" and r.etype == "CLABSI")
    assert row.signal == "above" and row.sir > 3


def test_hr010_rows_are_the_small_predicted_counts(an):
    small = {r.key for r in an.sir if r.key != rates.ALL_UNITS and not r.reliable}
    assert "REHAB" in small and len(
        [r for r in an.sir if r.key != rates.ALL_UNITS and not r.reliable]) == PLANTED["HR010"]


def test_clean_units_have_no_data_flags_beyond_the_plan(an):
    assert {f.source for f in an.flags} <= {"denominators", "events", "predicted"}


def test_reports_name_no_local_path(demo):
    for n in OUTPUTS:
        assert not re.search(r"(?<![A-Za-z])[A-Za-z]:[\\/]", (demo / "out" / n).read_text(
            encoding="utf-8"))
