import csv
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from hai_rates import __version__
from hai_rates.cli import build_parser, main
from hai_rates.quality import RULES

ROOT = Path(__file__).resolve().parents[1]
SRC = str(ROOT / "src")
OUTPUTS = ["report.txt", "report.json", "unit_rates.csv", "monthly_rates.csv",
           "quarterly_rates.csv", "utilization.csv", "sir.csv", "spc_points.csv",
           "days_between.csv", "flags.csv", "events_out.csv", "report.html"]


@pytest.fixture(scope="module")
def demo_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("cli") / "demo"
    assert main(["demo", str(d)]) == 0
    return d


@pytest.mark.parametrize("name", ["denominators.csv", "events.csv", "predicted.csv",
                                  "policy.toml"])
def test_demo_writes_inputs(demo_dir, name):
    assert (demo_dir / name).is_file()


@pytest.mark.parametrize("name", OUTPUTS)
def test_demo_writes_reports(demo_dir, name):
    assert (demo_dir / "out" / name).is_file()


def test_demo_message(tmp_path, capsys):
    assert main(["demo", str(tmp_path / "d")]) == 0
    out = capsys.readouterr().out
    assert "4 input files and 12 reports" in out and "no real patients" in out


def test_demo_refuses_non_empty_dir(demo_dir, capsys):
    assert main(["demo", str(demo_dir)]) == 2
    assert "not empty" in capsys.readouterr().err


def test_demo_force(tmp_path):
    (tmp_path / "keep.txt").write_text("x")
    assert main(["demo", str(tmp_path)]) == 2
    assert main(["demo", str(tmp_path), "--force"]) == 0


def test_demo_seed_changes_data(tmp_path):
    assert main(["demo", str(tmp_path / "a")]) == 0
    assert main(["demo", str(tmp_path / "b"), "--seed", "5"]) == 0
    assert (tmp_path / "a" / "events.csv").read_bytes() != (
        tmp_path / "b" / "events.csv").read_bytes()


def test_report_text_to_stdout(demo_dir, capsys):
    assert main(["report", str(demo_dir)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("hai-rates report:") and "Summary" in out


@pytest.mark.parametrize("fmt,check", [
    ("json", lambda t: json.loads(t)["totals"]["events_read"] > 200),
    ("csv", lambda t: t.splitlines()[0].startswith("unit,event_type")),
    ("html", lambda t: t.startswith("<!doctype html>")),
    ("text", lambda t: "Hospital rates" in t)])
def test_report_formats(demo_dir, capsys, fmt, check):
    assert main(["report", str(demo_dir), "--format", fmt]) == 0
    assert check(capsys.readouterr().out)


def test_report_writes_file_as_utf8_with_lf(demo_dir, tmp_path):
    out = tmp_path / "r.txt"
    assert main(["report", str(demo_dir), "-o", str(out)]) == 0
    assert b"\r" not in out.read_bytes()


def test_report_limit(demo_dir, capsys):
    main(["report", str(demo_dir), "--limit", "3"])
    assert "more (use the flags command)" in capsys.readouterr().out
    main(["report", str(demo_dir), "--limit", "0"])
    assert "more (use the flags command)" not in capsys.readouterr().out


def test_flags_command_filters_rule(demo_dir, capsys):
    assert main(["flags", str(demo_dir), "--rule", "hr005"]) == 0
    lines = [ln for ln in capsys.readouterr().out.splitlines() if "HR005-" in ln]
    assert len(lines) == 4


def test_flags_json_and_csv(demo_dir, capsys):
    main(["flags", str(demo_dir), "--format", "json"])
    data = json.loads(capsys.readouterr().out)
    assert {d["rule"] for d in data} == set(RULES)
    main(["flags", str(demo_dir), "--format", "csv", "--rule", "HR009"])
    assert len(list(csv.reader(io.StringIO(capsys.readouterr().out)))) == 5


def test_flags_none(demo_dir, capsys):
    main(["flags", str(demo_dir), "--rule", "HR999"])
    assert capsys.readouterr().out == "No flags.\n"


@pytest.mark.parametrize("by,head", [
    ("hospital", "scope,event_type"), ("unit", "unit,event_type"),
    ("type", "unit_type,event_type"), ("month", "period,event_type"),
    ("quarter", "period,event_type"), ("unit-month", "unit_period,event_type"),
    ("unit-quarter", "unit_period,event_type"), ("utilization", "unit,device")])
def test_rates_command(demo_dir, capsys, by, head):
    assert main(["rates", str(demo_dir), "--by", by]) == 0
    assert capsys.readouterr().out.startswith(head)


def test_sir_command(demo_dir, capsys):
    assert main(["sir", str(demo_dir)]) == 0
    assert capsys.readouterr().out.startswith("unit,event_type,observed")
    assert main(["sir", str(demo_dir), "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert any(not r["interpretable"] for r in data)


@pytest.mark.parametrize("chart,kinds", [("u", {"u"}), ("g", {"g"}), ("both", {"u", "g"})])
def test_spc_command_chart_selection(demo_dir, capsys, chart, kinds):
    assert main(["spc", str(demo_dir), "--chart", chart]) == 0
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert {r["chart"] for r in rows} == kinds


def test_spc_json_and_gaps(demo_dir, capsys):
    assert main(["spc", str(demo_dir), "--format", "json", "--chart", "u"]) == 0
    assert all(c["kind"] == "u" for c in json.loads(capsys.readouterr().out))
    assert main(["spc", str(demo_dir), "--gaps"]) == 0
    assert capsys.readouterr().out.startswith("scope,event_type,event_date")


def test_events_command(demo_dir, capsys):
    assert main(["events", str(demo_dir)]) == 0
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert len(rows) == 244
    assert {r["status"] for r in rows} == {"counted", "present on admission", "left out"}


def test_overrides_change_the_numbers(demo_dir, capsys):
    main(["report", str(demo_dir), "--format", "json"])
    base = json.loads(capsys.readouterr().out)
    main(["report", str(demo_dir), "--format", "json", "--method", "mid-p"])
    mid = json.loads(capsys.readouterr().out)
    assert mid["hospital"][0]["ci_high"] < base["hospital"][0]["ci_high"]
    main(["report", str(demo_dir), "--format", "json", "--confidence", "0.9"])
    narrow = json.loads(capsys.readouterr().out)
    assert narrow["hospital"][0]["ci_high"] < base["hospital"][0]["ci_high"]
    main(["report", str(demo_dir), "--format", "json", "--repeat-window", "1"])
    short = json.loads(capsys.readouterr().out)
    assert short["totals"]["events_counted"] > base["totals"]["events_counted"]
    main(["report", str(demo_dir), "--format", "json", "--count-poa"])
    poa = json.loads(capsys.readouterr().out)
    assert poa["totals"]["events_counted"] > base["totals"]["events_counted"]
    main(["report", str(demo_dir), "--format", "json", "--baseline-start", "2025-01",
          "--baseline-end", "2025-12"])
    moved = json.loads(capsys.readouterr().out)
    assert moved["policy"]["baseline_start"] == "2025-01-01"


@pytest.mark.parametrize("args,msg", [
    (["--confidence", "2"], "between 0.5 and 0.999"), (["--repeat-window", "0"], "between 1 and"),
    (["--repeat-window", "400"], "between 1 and"), (["--baseline-start", "soon"], "not a month"),
    (["--baseline-start", "2026-06", "--baseline-end", "2026-01"], "must not be before"),
    (["--as-of", "soon"], "not a date")])
def test_bad_overrides_exit_2(demo_dir, capsys, args, msg):
    assert main(["report", str(demo_dir), *args]) == 2
    assert msg in capsys.readouterr().err


def test_as_of_changes_future_check(demo_dir, capsys):
    main(["flags", str(demo_dir), "--as-of", "2026-06-01", "--rule", "HR008",
          "--format", "json"])
    early = json.loads(capsys.readouterr().out)
    assert len(early) > 3


def test_missing_folder_and_file_exit_2(tmp_path, capsys):
    assert main(["report", str(tmp_path / "nowhere")]) == 2
    assert "not a folder" in capsys.readouterr().err
    assert main(["report", str(tmp_path)]) == 2
    assert "denominators.csv" in capsys.readouterr().err


def test_custom_policy_and_predicted_paths(demo_dir, tmp_path, capsys):
    pol = tmp_path / "p.toml"
    pol.write_text('org_name = "Custom Org"\nas_of = 2026-12-01\n', encoding="utf-8")
    assert main(["report", str(demo_dir), "--policy", str(pol)]) == 0
    assert "Custom Org" in capsys.readouterr().out
    assert main(["report", str(demo_dir), "--predicted", str(tmp_path / "none.csv")]) == 2


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0 and __version__ in capsys.readouterr().out


def test_no_command_is_an_error():
    with pytest.raises(SystemExit) as e:
        main([])
    assert e.value.code == 2


@pytest.mark.parametrize("cmd", ["report", "flags", "rates", "sir", "spc", "events", "demo"])
def test_every_command_has_help(cmd):
    with pytest.raises(SystemExit) as e:
        build_parser().parse_args([cmd, "--help"])
    assert e.value.code == 0


def test_module_entry_point_runs(demo_dir):
    env = {**os.environ, "PYTHONPATH": SRC}
    r = subprocess.run([sys.executable, "-m", "hai_rates", "flags", str(demo_dir), "--rule",
                        "HR007"], capture_output=True, text=True, env=env, check=False)
    assert r.returncode == 0 and "HR007-001" in r.stdout


def test_exit_code_2_on_bad_input_via_subprocess(tmp_path):
    env = {**os.environ, "PYTHONPATH": SRC}
    r = subprocess.run([sys.executable, "-m", "hai_rates", "report", str(tmp_path)],
                       capture_output=True, text=True, env=env, check=False)
    assert r.returncode == 2 and r.stderr.startswith("error:")


def test_bad_row_never_stops_the_run(tmp_path, capsys):
    (tmp_path / "denominators.csv").write_text(
        "unit,month,patient_days\nA,2026-01,100\nA,2026-02,-5\nA,nope,10\n", encoding="utf-8")
    (tmp_path / "events.csv").write_text(
        "event_id,unit,date,event_type\nE1,A,garbage,CLABSI\nE2,A,2026-01-05,flu\n",
        encoding="utf-8")
    assert main(["flags", str(tmp_path), "--as-of", "2026-12-01"]) == 0
    out = capsys.readouterr().out
    assert "HR009" in out and "HR011" in out and "HR007" in out
