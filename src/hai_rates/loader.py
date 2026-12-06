"""Read the input folder: denominators.csv, events.csv, optional predicted.csv and policy.toml."""

from __future__ import annotations

import csv
import math
import re
import tomllib
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

from hai_rates.model import (
    DEVICE_FIELDS,
    EVENT_TYPES,
    METHODS,
    Dataset,
    Denom,
    Event,
    Policy,
    Predicted,
    first_of_month,
)

DENOMS_FILE = "denominators.csv"
EVENTS_FILE = "events.csv"
PREDICTED_FILE = "predicted.csv"
POLICY_FILE = "policy.toml"
DENOM_REQUIRED = ("unit", "month", "patient_days")
DENOM_KNOWN = ("unit", "month", "unit_type", "patient_days", *DEVICE_FIELDS)
DENOM_ALIASES = {
    "location": "unit", "ward": "unit", "unit_name": "unit", "period": "month",
    "month_year": "month", "type": "unit_type", "unit_category": "unit_type",
    "location_type": "unit_type", "pt_days": "patient_days", "patientdays": "patient_days",
    "patient_day": "patient_days", "census_days": "patient_days",
    "cl_days": "central_line_days", "central_line": "central_line_days",
    "central_line_day": "central_line_days", "clabsi_days": "central_line_days",
    "uc_days": "urinary_catheter_days", "urinary_catheter": "urinary_catheter_days",
    "catheter_days": "urinary_catheter_days", "foley_days": "urinary_catheter_days",
    "vent_days": "ventilator_days", "ventilator": "ventilator_days",
    "ventilator_day": "ventilator_days",
}
EVENT_REQUIRED = ("event_id", "unit", "date", "event_type")
EVENT_KNOWN = ("event_id", "unit", "date", "event_type", "poa", "attribution_unit",
               "patient_key", "admit_date")
EVENT_ALIASES = {
    "id": "event_id", "event": "event_id", "event_number": "event_id", "location": "unit",
    "reporting_unit": "unit", "event_date": "date", "date_of_event": "date",
    "type": "event_type", "hai_type": "event_type", "event_name": "event_type",
    "present_on_admission": "poa", "poa_flag": "poa", "attributed_unit": "attribution_unit",
    "attribution": "attribution_unit", "attributed_location": "attribution_unit",
    "patient": "patient_key", "patient_id": "patient_key", "pt_key": "patient_key",
    "admission_date": "admit_date", "admit": "admit_date",
}
PRED_REQUIRED = ("unit", "event_type", "predicted_rate")
PRED_KNOWN = PRED_REQUIRED
PRED_ALIASES = {
    "location": "unit", "type": "event_type", "hai_type": "event_type", "rate": "predicted_rate",
    "predicted": "predicted_rate", "expected_rate": "predicted_rate",
}
TYPE_WORDS = {
    "clabsi": "CLABSI", "cla_bsi": "CLABSI", "central_line_bsi": "CLABSI", "cauti": "CAUTI",
    "vae": "VAE", "ventilator_associated_event": "VAE", "cdi": "CDIFF", "cdiff": "CDIFF",
    "c_diff": "CDIFF", "c_difficile": "CDIFF", "c_dif": "CDIFF",
    "clostridioides_difficile": "CDIFF",
    "mrsa": "MRSA", "mrsa_bacteremia": "MRSA", "mrsa_bsi": "MRSA", "mrsa_bloodstream": "MRSA",
}
YES = {"y", "yes", "true", "1", "poa"}
NO = {"", "n", "no", "false", "0"}
MONTH_RE = re.compile(r"^(\d{4})-(\d{2})(?:-(\d{2}))?$")

POLICY_KEYS = {
    "": {"org_name", "as_of"},
    "events": {"repeat_window_days", "poa_days", "count_poa"},
    "spc": {"baseline_start", "baseline_end", "run_length", "trend_length", "limit_sigma",
            "warn_sigma", "g_min_events", "u_min_events"},
    "sir": {"confidence", "method", "min_predicted", "start", "end"},
}


class InputError(ValueError):
    """Bad or inconsistent input; the message names the file and line."""


def normalize_header(raw: str, aliases: dict[str, str]) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", (raw or "").strip().lower()).strip("_")
    return aliases.get(key, key)


def clean(value: object) -> str:
    return " ".join(str(value or "").split())


def parse_date(raw: str | None) -> date | None:
    """YYYY-MM-DD. Blank gives None; anything else raises ValueError."""
    text = (raw or "").strip()
    if not text:
        return None
    if len(text) != 10:
        raise ValueError(f"not a date: {text!r}")
    return date.fromisoformat(text)


def parse_month(raw: str | None) -> date | None:
    """YYYY-MM (or any YYYY-MM-DD in the month) as the first day of that month."""
    text = (raw or "").strip()
    if not text:
        return None
    m = MONTH_RE.match(text)
    if not m:
        raise ValueError(f"not a month: {text!r}")
    if m.group(3):
        return first_of_month(date.fromisoformat(text))
    return date(int(m.group(1)), int(m.group(2)), 1)


def parse_days(raw: str | None) -> float | None:
    """A non-negative finite number. Blank gives None; negative or non-numeric raises."""
    text = (raw or "").strip().replace(",", "")
    if not text:
        return None
    value = float(text)
    if math.isnan(value) or math.isinf(value) or value < 0:
        raise ValueError(f"not a non-negative number: {text!r}")
    return value


def parse_event_type(raw: str | None) -> str:
    """The event type key, or "" when blank or not recognized."""
    key = re.sub(r"[^a-z]+", "_", (raw or "").strip().lower()).strip("_")
    if key.upper() in EVENT_TYPES:
        return key.upper()
    return TYPE_WORDS.get(key, "")


def parse_poa(raw: str | None) -> bool:
    key = (raw or "").strip().lower()
    if key in YES:
        return True
    if key in NO:
        return False
    raise ValueError(f"not a yes/no value: {raw!r}")


def _read(path: Path, known: tuple[str, ...], aliases: dict[str, str],
          required: tuple[str, ...]):
    """Yield (lineno, record) after checking the header."""
    if not path.is_file():
        raise InputError(f"{path.name}: file not found")
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        if header is None:
            raise InputError(f"{path.name}: file is empty")
        names = [normalize_header(h, aliases) for h in header]
        seen: set[str] = set()
        for n in names:
            if n in seen and n in known:
                raise InputError(f"{path.name}: column {n!r} appears twice (after aliases)")
            seen.add(n)
        missing = [c for c in required if c not in seen]
        if missing:
            raise InputError(f"{path.name}: missing required column(s): {', '.join(missing)}")
        for lineno, cells in enumerate(reader, start=2):
            if any(c.strip() for c in cells):
                yield lineno, dict(zip(names, cells, strict=False))


def load_denominators(path: str | Path) -> list[Denom]:
    path = Path(path)
    out = []
    for lineno, rec in _read(path, DENOM_KNOWN, DENOM_ALIASES, DENOM_REQUIRED):
        unit = clean(rec.get("unit")).upper()
        if not unit:
            raise InputError(f"{path.name} line {lineno}: blank unit")
        bad: list[str] = []
        month: date | None = None
        try:
            month = parse_month(rec.get("month"))
            if month is None:
                bad.append("month")
        except ValueError:
            bad.append("month")
        vals: dict[str, float | None] = {}
        for col in ("patient_days", *DEVICE_FIELDS):
            try:
                vals[col] = parse_days(rec.get(col))
            except ValueError:
                vals[col] = None
                bad.append(col)
        if vals["patient_days"] is None and "patient_days" not in bad:
            bad.append("patient_days")
        out.append(Denom(
            row=lineno, unit=unit, month=month, unit_type=clean(rec.get("unit_type")).upper(),
            patient_days=vals["patient_days"], central_line_days=vals["central_line_days"],
            urinary_catheter_days=vals["urinary_catheter_days"],
            ventilator_days=vals["ventilator_days"], bad=tuple(bad)))
    return out


def load_events(path: str | Path) -> list[Event]:
    path = Path(path)
    out = []
    for lineno, rec in _read(path, EVENT_KNOWN, EVENT_ALIASES, EVENT_REQUIRED):
        event_id = clean(rec.get("event_id"))
        if not event_id:
            raise InputError(f"{path.name} line {lineno}: blank event_id")
        bad: list[str] = []
        day: date | None = None
        date_bad = False
        try:
            day = parse_date(rec.get("date"))
        except ValueError:
            date_bad = True
        raw_type = clean(rec.get("event_type"))
        etype = parse_event_type(raw_type)
        if not etype:
            bad.append("event_type")
        try:
            poa = parse_poa(rec.get("poa"))
        except ValueError:
            poa = False
            bad.append("poa")
        admit: date | None = None
        try:
            admit = parse_date(rec.get("admit_date"))
        except ValueError:
            bad.append("admit_date")
        out.append(Event(
            row=lineno, event_id=event_id, unit=clean(rec.get("unit")).upper(), day=day,
            etype=etype, raw_type=raw_type, poa=poa,
            attr_unit=clean(rec.get("attribution_unit")).upper(),
            patient=clean(rec.get("patient_key")), admit=admit,
            bad=tuple(["date", *bad] if date_bad else bad)))
    return out


def load_predicted(path: str | Path) -> list[Predicted]:
    path = Path(path)
    out = []
    for lineno, rec in _read(path, PRED_KNOWN, PRED_ALIASES, PRED_REQUIRED):
        unit = clean(rec.get("unit")).upper()
        if not unit:
            raise InputError(f"{path.name} line {lineno}: blank unit")
        etype = parse_event_type(rec.get("event_type"))
        bad: list[str] = [] if etype else ["event_type"]
        rate: float | None = None
        try:
            rate = parse_days(rec.get("predicted_rate"))
            if rate is None:
                bad.append("predicted_rate")
        except ValueError:
            bad.append("predicted_rate")
        out.append(Predicted(row=lineno, unit=unit, etype=etype, rate=rate, bad=tuple(bad)))
    return out


def _date_value(raw: object, what: str) -> date:
    if isinstance(raw, datetime):
        raise InputError(f"{what}: expected a date, got a date-time")
    if isinstance(raw, date):
        return raw
    try:
        parsed = parse_date(str(raw))
    except ValueError:
        parsed = None
    if parsed is None:
        raise InputError(f"{what}: {str(raw).strip()!r} is not a date (use YYYY-MM-DD)")
    return parsed


def parse_date_strict(raw: object, what: str) -> date:
    return _date_value(raw, what)


def parse_month_strict(raw: object, what: str) -> date:
    if isinstance(raw, datetime):
        raise InputError(f"{what}: expected a month, got a date-time")
    if isinstance(raw, date):
        return first_of_month(raw)
    try:
        parsed = parse_month(str(raw))
    except ValueError:
        parsed = None
    if parsed is None:
        raise InputError(f"{what}: {str(raw).strip()!r} is not a month (use YYYY-MM)")
    return parsed


def _number(raw: object, what: str, lo: float, hi: float) -> float:
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        raise InputError(f"{what}: expected a number")
    if not lo <= raw <= hi:
        raise InputError(f"{what}: must be between {lo:g} and {hi:g}")
    return float(raw)


def _bool(raw: object, what: str) -> bool:
    if not isinstance(raw, bool):
        raise InputError(f"{what}: expected true or false")
    return raw


def load_policy(path: str | Path | None) -> Policy:
    """Read policy.toml; a missing default file gives the default policy."""
    if path is None or not Path(path).is_file():
        return Policy()
    path = Path(path)
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except tomllib.TOMLDecodeError as exc:
        raise InputError(f"{path.name}: {exc}") from exc
    for key, val in raw.items():
        if key in POLICY_KEYS and key:
            if not isinstance(val, dict):
                raise InputError(f"{path.name}: [{key}] must be a table")
            extra = [k for k in val if k not in POLICY_KEYS[key]]
            if extra:
                raise InputError(f"{path.name}: unknown key [{key}] {extra[0]}")
        elif key not in POLICY_KEYS[""]:
            raise InputError(f"{path.name}: unknown key {key}")
    kw: dict[str, object] = {}
    if "org_name" in raw:
        kw["org_name"] = clean(raw["org_name"]) or Policy().org_name
    if "as_of" in raw:
        kw["as_of"] = _date_value(raw["as_of"], "as_of")
    ev, spc, sir = raw.get("events", {}), raw.get("spc", {}), raw.get("sir", {})
    for key, attr, lo, hi in (("repeat_window_days", "repeat_window_days", 1, 365),
                              ("poa_days", "poa_days", 0, 30),
                              ("run_length", "run_length", 2, 100),
                              ("trend_length", "trend_length", 2, 100),
                              ("g_min_events", "g_min_events", 3, 10000),
                              ("u_min_events", "u_min_events", 1, 10000)):
        body = ev if key in POLICY_KEYS["events"] else spc
        if key in body:
            kw[attr] = int(_number(body[key], f"[{'events' if body is ev else 'spc'}] {key}",
                                   lo, hi))
    if "count_poa" in ev:
        kw["count_poa"] = _bool(ev["count_poa"], "[events] count_poa")
    for key in ("baseline_start", "baseline_end"):
        if key in spc:
            kw[key] = parse_month_strict(spc[key], f"[spc] {key}")
    for key, lo, hi in (("limit_sigma", 1.0, 6.0), ("warn_sigma", 0.5, 5.0)):
        if key in spc:
            kw[key] = _number(spc[key], f"[spc] {key}", lo, hi)
    if "confidence" in sir:
        kw["confidence"] = _number(sir["confidence"], "[sir] confidence", 0.5, 0.999)
    if "method" in sir:
        if sir["method"] not in METHODS:
            raise InputError(f"[sir] method: must be one of {', '.join(METHODS)}")
        kw["method"] = sir["method"]
    if "min_predicted" in sir:
        kw["min_predicted"] = _number(sir["min_predicted"], "[sir] min_predicted", 0, 1000)
    for key, attr in (("start", "sir_start"), ("end", "sir_end")):
        if key in sir:
            kw[attr] = parse_month_strict(sir[key], f"[sir] {key}")
    pol = replace(Policy(), **kw)  # type: ignore[arg-type]
    check_policy(pol)
    return pol


def check_policy(pol: Policy) -> None:
    if pol.baseline_start and pol.baseline_end and pol.baseline_end < pol.baseline_start:
        raise InputError("[spc] baseline_end must not be before baseline_start")
    if pol.sir_start and pol.sir_end and pol.sir_end < pol.sir_start:
        raise InputError("[sir] end must not be before start")
    if pol.warn_sigma >= pol.limit_sigma:
        raise InputError("[spc] warn_sigma must be below limit_sigma")


def load_dataset(data: str | Path, policy_path: str | Path | None = None,
                 predicted_path: str | Path | None = None) -> Dataset:
    """`data` is a folder holding denominators.csv and events.csv (predicted.csv and
    policy.toml optional)."""
    data = Path(data)
    if not data.is_dir():
        raise InputError(f"{data}: not a folder (expected a folder with {DENOMS_FILE} and "
                         f"{EVENTS_FILE})")
    denoms = load_denominators(data / DENOMS_FILE)
    events = load_events(data / EVENTS_FILE)
    pred_file = Path(predicted_path) if predicted_path else data / PREDICTED_FILE
    if predicted_path and not pred_file.is_file():
        raise InputError(f"{pred_file.name}: file not found")
    predicted = load_predicted(pred_file) if pred_file.is_file() else []
    policy_file = Path(policy_path) if policy_path else data / POLICY_FILE
    if policy_path and not policy_file.is_file():
        raise InputError(f"{policy_file.name}: file not found")
    return Dataset(denoms, events, predicted, load_policy(policy_file))

