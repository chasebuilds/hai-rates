"""Reading the input folder: headers, values, policy file, errors."""

from datetime import date

import pytest

from hai_rates import loader
from hai_rates.loader import InputError
from hai_rates.model import Policy

DENOM_HEAD = "unit,month,unit_type,patient_days,central_line_days,urinary_catheter_days," \
             "ventilator_days\n"
EVENT_HEAD = "event_id,unit,date,event_type,poa,attribution_unit,patient_key,admit_date\n"


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def denoms(tmp_path, body):
    return loader.load_denominators(write(tmp_path, "denominators.csv", DENOM_HEAD + body))


def events(tmp_path, body, head=EVENT_HEAD):
    return loader.load_events(write(tmp_path, "events.csv", head + body))


@pytest.mark.parametrize("text,want", [("2026-01-05", date(2026, 1, 5)), (" 2026-12-31 ",
                                                                           date(2026, 12, 31)),
                                       ("", None), ("   ", None), (None, None)])
def test_parse_date_ok(text, want):
    assert loader.parse_date(text) == want


@pytest.mark.parametrize("text", ["1/5/2026", "2026-1-5", "20260105", "2026-02-30", "soon",
                                  "2026-13-01", "2026-01-05T10:00"])
def test_parse_date_rejects(text):
    with pytest.raises(ValueError):
        loader.parse_date(text)


@pytest.mark.parametrize("text,want", [("2026-03", date(2026, 3, 1)),
                                       ("2026-03-17", date(2026, 3, 1)), ("", None)])
def test_parse_month_ok(text, want):
    assert loader.parse_month(text) == want


@pytest.mark.parametrize("text", ["2026-13", "2026", "03/2026", "March", "2026-00"])
def test_parse_month_rejects(text):
    with pytest.raises(ValueError):
        loader.parse_month(text)


@pytest.mark.parametrize("text,want", [("12", 12.0), ("1,250", 1250.0), ("0", 0.0), ("3.5", 3.5),
                                       ("", None), (" 40 ", 40.0)])
def test_parse_days_ok(text, want):
    assert loader.parse_days(text) == want


@pytest.mark.parametrize("text", ["-1", "abc", "nan", "inf", "-inf", "1e999", "n/a", "12x"])
def test_parse_days_rejects(text):
    with pytest.raises(ValueError):
        loader.parse_days(text)


@pytest.mark.parametrize("raw,want", [
    ("CLABSI", "CLABSI"), ("clabsi", "CLABSI"), ("CAUTI", "CAUTI"), ("VAE", "VAE"),
    ("C. diff", "CDIFF"), ("c diff", "CDIFF"), ("CDI", "CDIFF"), ("C. difficile", "CDIFF"),
    ("Clostridioides difficile", "CDIFF"), ("MRSA", "MRSA"), ("MRSA bacteremia", "MRSA"),
    ("mrsa-bsi", "MRSA"), ("central line BSI", "CLABSI"), ("CDIFF", "CDIFF"),
    ("", ""), ("flu", ""), ("CLABSII", "")])
def test_parse_event_type(raw, want):
    assert loader.parse_event_type(raw) == want


@pytest.mark.parametrize("raw,want", [("Y", True), ("yes", True), ("TRUE", True), ("1", True),
                                      ("POA", True), ("N", False), ("", False), ("no", False),
                                      ("0", False), ("false", False)])
def test_parse_poa(raw, want):
    assert loader.parse_poa(raw) is want


def test_parse_poa_rejects_other_words():
    with pytest.raises(ValueError):
        loader.parse_poa("maybe")


@pytest.mark.parametrize("raw,want", [("Unit", "unit"), (" Patient Days ", "patient_days"),
                                      ("CL days", "central_line_days"),
                                      ("Foley-Days", "urinary_catheter_days"),
                                      ("Vent_Days", "ventilator_days"), ("Period", "month"),
                                      ("Location Type", "unit_type"), ("zzz", "zzz")])
def test_denominator_header_aliases(raw, want):
    assert loader.normalize_header(raw, loader.DENOM_ALIASES) == want


@pytest.mark.parametrize("raw,want", [("ID", "event_id"), ("Event Date", "date"),
                                      ("HAI Type", "event_type"), ("Present on Admission", "poa"),
                                      ("Attributed Unit", "attribution_unit"),
                                      ("Patient ID", "patient_key"),
                                      ("Admission Date", "admit_date")])
def test_event_header_aliases(raw, want):
    assert loader.normalize_header(raw, loader.EVENT_ALIASES) == want


def test_denominator_row_is_read(tmp_path):
    (d,) = denoms(tmp_path, "micu,2026-01,icu,1000,400,500,100\n")
    assert (d.unit, d.month, d.unit_type) == ("MICU", date(2026, 1, 1), "ICU")
    assert (d.patient_days, d.central_line_days, d.urinary_catheter_days,
            d.ventilator_days) == (1000, 400, 500, 100)
    assert d.bad == () and d.row == 2


def test_blank_device_days_are_allowed_and_count_as_zero(tmp_path):
    (d,) = denoms(tmp_path, "A,2026-01,,1000,,,\n")
    assert d.central_line_days is None and d.days("central_line_days") == 0.0 and d.bad == ()


@pytest.mark.parametrize("body,col", [("A,2026-01,,-5,1,1,1\n", "patient_days"),
                                      ("A,2026-01,,1000,x,1,1\n", "central_line_days"),
                                      ("A,2026-01,,1000,1,-1,1\n", "urinary_catheter_days"),
                                      ("A,2026-01,,1000,1,1,n/a\n", "ventilator_days"),
                                      ("A,2026-01,,,1,1,1\n", "patient_days")])
def test_bad_denominator_values_are_marked_not_raised(tmp_path, body, col):
    (d,) = denoms(tmp_path, body)
    assert col in d.bad


def test_bad_month_is_marked(tmp_path):
    (d,) = denoms(tmp_path, "A,2026-13,,1000,1,1,1\n")
    assert d.month is None and d.bad == ("month",)


def test_blank_unit_is_an_error_naming_the_line(tmp_path):
    with pytest.raises(InputError, match=r"denominators.csv line 3: blank unit"):
        denoms(tmp_path, "A,2026-01,,1,1,1,1\n,2026-02,,1,1,1,1\n")


def test_blank_rows_are_skipped_and_lines_still_count(tmp_path):
    rows = denoms(tmp_path, "A,2026-01,,1,1,1,1\n,,,,,,\nB,2026-01,,1,1,1,1\n")
    assert [(d.unit, d.row) for d in rows] == [("A", 2), ("B", 4)]


def test_bom_and_crlf_are_handled(tmp_path):
    p = tmp_path / "denominators.csv"
    p.write_bytes(b"\xef\xbb\xbf" + (DENOM_HEAD + "A,2026-01,,1,1,1,1\r\n").encode())
    assert loader.load_denominators(p)[0].unit == "A"


def test_missing_required_denominator_column(tmp_path):
    p = write(tmp_path, "denominators.csv", "unit,month\nA,2026-01\n")
    with pytest.raises(InputError, match="missing required column.*patient_days"):
        loader.load_denominators(p)


def test_duplicate_column_after_aliases(tmp_path):
    p = write(tmp_path, "denominators.csv", "unit,ward,month,patient_days\nA,B,2026-01,1\n")
    with pytest.raises(InputError, match="appears twice"):
        loader.load_denominators(p)


def test_empty_file_and_missing_file(tmp_path):
    p = write(tmp_path, "denominators.csv", "")
    with pytest.raises(InputError, match="file is empty"):
        loader.load_denominators(p)
    with pytest.raises(InputError, match="file not found"):
        loader.load_denominators(tmp_path / "nope.csv")


def test_event_row_is_read(tmp_path):
    (e,) = events(tmp_path, "E1,micu,2026-01-10,CLABSI,N,3w,P000001,2026-01-02\n")
    assert (e.event_id, e.unit, e.day, e.etype) == ("E1", "MICU", date(2026, 1, 10), "CLABSI")
    assert (e.poa, e.attr_unit, e.patient, e.admit) == (False, "3W", "P000001", date(2026, 1, 2))
    assert e.where == "3W" and e.bad == ()


def test_event_where_defaults_to_unit(tmp_path):
    (e,) = events(tmp_path, "E1,A,2026-01-10,CAUTI,,,,\n")
    assert e.where == "A" and e.admit is None and e.patient == ""


def test_unrecognized_event_type_is_marked(tmp_path):
    (e,) = events(tmp_path, "E1,A,2026-01-10,flu,,,,\n")
    assert e.etype == "" and e.raw_type == "flu" and "event_type" in e.bad


def test_bad_poa_and_admit_are_marked(tmp_path):
    (e,) = events(tmp_path, "E1,A,2026-01-10,CAUTI,maybe,,,2026-02-30\n")
    assert set(e.bad) == {"poa", "admit_date"}


def test_bad_event_date_is_marked_and_day_is_none(tmp_path):
    (e,) = events(tmp_path, "E1,A,1/5/2026,CAUTI,,,,\n")
    assert e.day is None and e.bad[0] == "date"


def test_missing_event_date_is_not_a_read_error(tmp_path):
    (e,) = events(tmp_path, "E1,A,,CAUTI,,,,\n")
    assert e.day is None and e.bad == ()


def test_blank_event_id_is_an_error(tmp_path):
    with pytest.raises(InputError, match="events.csv line 2: blank event_id"):
        events(tmp_path, ",A,2026-01-10,CAUTI,,,,\n")


def test_event_aliases_and_missing_optional_columns(tmp_path):
    (e,) = events(tmp_path, "7,micu,2026-01-10,C. diff\n", head="ID,Location,Event Date,Type\n")
    assert (e.event_id, e.unit, e.etype) == ("7", "MICU", "CDIFF")


def test_missing_required_event_column(tmp_path):
    p = write(tmp_path, "events.csv", "event_id,unit,date\nE1,A,2026-01-10\n")
    with pytest.raises(InputError, match="missing required column.*event_type"):
        loader.load_events(p)


def test_predicted_rows(tmp_path):
    p = write(tmp_path, "predicted.csv",
              "unit,event_type,predicted_rate\nmicu,CLABSI,0.9\nmicu,flu,1\nmicu,CAUTI,-1\n"
              "micu,VAE,\n")
    a, b, c, d = loader.load_predicted(p)
    assert (a.unit, a.etype, a.rate, a.bad) == ("MICU", "CLABSI", 0.9, ())
    assert b.bad == ("event_type",) and c.bad == ("predicted_rate",) and d.bad == (
        "predicted_rate",)


def test_predicted_aliases(tmp_path):
    p = write(tmp_path, "predicted.csv", "Location,Type,Rate\nA,CAUTI,1.2\n")
    assert loader.load_predicted(p)[0].rate == 1.2


# --- policy ---

def test_missing_policy_gives_defaults(tmp_path):
    assert loader.load_policy(tmp_path / "nope.toml") == Policy()
    assert loader.load_policy(None) == Policy()


def test_policy_defaults():
    p = Policy()
    assert (p.repeat_window_days, p.poa_days, p.count_poa) == (14, 2, False)
    assert (p.run_length, p.trend_length, p.limit_sigma, p.warn_sigma) == (8, 6, 3.0, 2.0)
    assert (p.g_min_events, p.u_min_events, p.confidence, p.method, p.min_predicted) == (
        6, 10, 0.95, "exact", 1.0)


def test_full_policy_is_read(tmp_path):
    p = write(tmp_path, "policy.toml", """
org_name = " Test  Org "
as_of = 2026-06-30
[events]
repeat_window_days = 21
poa_days = 3
count_poa = true
[spc]
baseline_start = "2026-01"
baseline_end = "2026-06"
run_length = 7
trend_length = 5
limit_sigma = 2.5
warn_sigma = 1.5
g_min_events = 8
u_min_events = 12
[sir]
confidence = 0.9
method = "mid-p"
min_predicted = 2
start = "2026-02"
end = "2026-05"
""")
    pol = loader.load_policy(p)
    assert pol.org_name == "Test Org" and pol.as_of == date(2026, 6, 30)
    assert (pol.repeat_window_days, pol.poa_days, pol.count_poa) == (21, 3, True)
    assert (pol.baseline_start, pol.baseline_end) == (date(2026, 1, 1), date(2026, 6, 1))
    assert (pol.run_length, pol.trend_length, pol.limit_sigma, pol.warn_sigma) == (7, 5, 2.5, 1.5)
    assert (pol.g_min_events, pol.u_min_events) == (8, 12)
    assert (pol.confidence, pol.method, pol.min_predicted) == (0.9, "mid-p", 2.0)
    assert (pol.sir_start, pol.sir_end) == (date(2026, 2, 1), date(2026, 5, 1))


@pytest.mark.parametrize("text,msg", [
    ("bogus = 1\n", "unknown key bogus"),
    ("[events]\nrepeat = 3\n", "unknown key .events. repeat"),
    ("[sir]\nmethod = \"wald\"\n", "must be one of"),
    ("[events]\nrepeat_window_days = 0\n", "between 1 and 365"),
    ("[events]\nrepeat_window_days = 999\n", "between 1 and 365"),
    ("[events]\ncount_poa = \"yes\"\n", "true or false"),
    ("[spc]\nrun_length = \"x\"\n", "expected a number"),
    ("[spc]\nlimit_sigma = 9\n", "between 1 and 6"),
    ("[spc]\nwarn_sigma = 3.5\n", "warn_sigma must be below"),
    ("[spc]\nbaseline_start = \"2026-06\"\nbaseline_end = \"2026-01\"\n", "must not be before"),
    ("[sir]\nstart = \"2026-06\"\nend = \"2026-01\"\n", "must not be before"),
    ("[sir]\nconfidence = 1.5\n", "between 0.5 and 0.999"),
    ("[spc]\nbaseline_start = \"soon\"\n", "is not a month"),
    ("as_of = \"tomorrow\"\n", "is not a date"),
    ("events = 3\n", "must be a table"),
    ("= nope\n", "policy.toml")])
def test_bad_policy_is_an_error(tmp_path, text, msg):
    with pytest.raises(InputError, match=msg):
        loader.load_policy(write(tmp_path, "policy.toml", text))


def test_policy_rejects_datetime_for_as_of(tmp_path):
    with pytest.raises(InputError, match="date-time"):
        loader.load_policy(write(tmp_path, "policy.toml", "as_of = 2026-06-30T10:00:00\n"))


# --- dataset ---

def test_load_dataset_folder(tmp_path):
    write(tmp_path, "denominators.csv", DENOM_HEAD + "A,2026-01,,10,1,1,1\n")
    write(tmp_path, "events.csv", EVENT_HEAD + "E1,A,2026-01-10,CAUTI,,,,\n")
    ds = loader.load_dataset(tmp_path)
    assert len(ds.denoms) == 1 and len(ds.events) == 1 and ds.predicted == []
    assert ds.policy == Policy()


def test_load_dataset_picks_up_predicted_and_policy(tmp_path):
    write(tmp_path, "denominators.csv", DENOM_HEAD + "A,2026-01,,10,1,1,1\n")
    write(tmp_path, "events.csv", EVENT_HEAD)
    write(tmp_path, "predicted.csv", "unit,event_type,predicted_rate\nA,CAUTI,1\n")
    write(tmp_path, "policy.toml", 'org_name = "X"\n')
    ds = loader.load_dataset(tmp_path)
    assert len(ds.predicted) == 1 and ds.policy.org_name == "X"


def test_load_dataset_explicit_paths(tmp_path):
    write(tmp_path, "denominators.csv", DENOM_HEAD + "A,2026-01,,10,1,1,1\n")
    write(tmp_path, "events.csv", EVENT_HEAD)
    pred = write(tmp_path, "other.csv", "unit,event_type,predicted_rate\nA,CAUTI,1\n")
    pol = write(tmp_path, "mine.toml", 'org_name = "Mine"\n')
    ds = loader.load_dataset(tmp_path, pol, pred)
    assert ds.policy.org_name == "Mine" and ds.predicted[0].rate == 1.0


def test_load_dataset_missing_explicit_files(tmp_path):
    write(tmp_path, "denominators.csv", DENOM_HEAD + "A,2026-01,,10,1,1,1\n")
    write(tmp_path, "events.csv", EVENT_HEAD)
    with pytest.raises(InputError, match="nope.csv: file not found"):
        loader.load_dataset(tmp_path, None, tmp_path / "nope.csv")
    with pytest.raises(InputError, match="nope.toml: file not found"):
        loader.load_dataset(tmp_path, tmp_path / "nope.toml")


def test_load_dataset_not_a_folder(tmp_path):
    with pytest.raises(InputError, match="not a folder"):
        loader.load_dataset(tmp_path / "nope")


def test_load_dataset_missing_events_file(tmp_path):
    write(tmp_path, "denominators.csv", DENOM_HEAD)
    with pytest.raises(InputError, match="events.csv: file not found"):
        loader.load_dataset(tmp_path)


@pytest.mark.parametrize("raw", ["2026-02-30", "2026-6-1", "x"])
def test_strict_date_rejects(raw):
    with pytest.raises(InputError):
        loader.parse_date_strict(raw, "--as-of")


def test_strict_date_and_month_accept_dates():
    assert loader.parse_date_strict("2026-06-01", "x") == date(2026, 6, 1)
    assert loader.parse_month_strict("2026-06", "x") == date(2026, 6, 1)
    assert loader.parse_month_strict(date(2026, 6, 15), "x") == date(2026, 6, 1)
