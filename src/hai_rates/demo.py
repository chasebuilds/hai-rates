"""Seeded synthetic data: monthly denominators, an event list and a predicted-rate table.

Everything is invented. Units are "MICU", "3W" and so on, patient keys are placeholders such as
"P000123", and no real patient, hospital or date of care appears. Each flag rule has a known
number of planted defects (PLANTED); the rest of the data is clean, so the flags a run reports
equal the plan. One special-cause signal is planted on purpose: a central line infection cluster
in the MICU in the last three months (CLUSTER). Deterministic for a given seed
(random.Random with an explicit seed).
"""

from __future__ import annotations

import csv
import io
import math
import random
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path

from hai_rates.model import add_months

SEED = 20261251
AS_OF = date(2026, 12, 1)
FIRST = date(2024, 11, 1)
N_MONTHS = 24
PLANTED = {"HR001": 4, "HR002": 3, "HR003": 3, "HR004": 3, "HR005": 4, "HR006": 4, "HR007": 4,
           "HR008": 3, "HR009": 4, "HR010": 6, "HR011": 5, "HR012": 2}
DENOM_COLUMNS = ["unit", "month", "unit_type", "patient_days", "central_line_days",
                 "urinary_catheter_days", "ventilator_days"]
EVENT_COLUMNS = ["event_id", "unit", "date", "event_type", "poa", "attribution_unit",
                 "patient_key", "admit_date"]
PRED_COLUMNS = ["unit", "event_type", "predicted_rate"]
LABEL = {"CLABSI": "CLABSI", "CAUTI": "CAUTI", "VAE": "VAE", "CDIFF": "C. diff",
         "MRSA": "MRSA bacteremia"}

POLICY_TOML = """org_name = "Synthetic Community Hospital (fictional)"
as_of = 2026-12-01             # events after this date are left out (HR008)

[events]
repeat_window_days = 14        # same patient and type inside this window is one infection (HR005)
poa_days = 2                   # hospital-onset needs at least this many days after admission
count_poa = false              # present-on-admission events stay out of the numerators

[spc]
baseline_start = "2024-11"     # control limits come from these months
baseline_end = "2025-10"
run_length = 8                 # points in a row on one side of the center line
trend_length = 6               # points rising or falling in a row
limit_sigma = 3.0
warn_sigma = 2.0
g_min_events = 6               # fewest baseline events for a g-chart
u_min_events = 10              # fewest baseline events for a u-chart

[sir]
confidence = 0.95
method = "exact"               # or "mid-p"
min_predicted = 1.0            # under this predicted count, do not interpret the SIR
start = "2025-11"
end = "2026-10"
"""


@dataclass(frozen=True)
class Unit:
    name: str
    utype: str
    beds: int
    occupancy: float
    cl: float  # central line days per patient day
    uc: float
    vent: float


UNITS = [
    Unit("MICU", "ICU", 28, 0.86, 0.62, 0.72, 0.42),
    Unit("SICU", "ICU", 24, 0.84, 0.55, 0.68, 0.38),
    Unit("3W", "MEDSURG", 44, 0.80, 0.12, 0.20, 0.0),
    Unit("4N", "MEDSURG", 48, 0.82, 0.10, 0.18, 0.0),
    Unit("5N", "MEDSURG", 44, 0.78, 0.11, 0.17, 0.0),
    Unit("TELE", "STEPDOWN", 36, 0.80, 0.08, 0.14, 0.0),
    Unit("REHAB", "REHAB", 16, 0.80, 0.05, 0.09, 0.0),
]
UNIT_NAMES = [u.name for u in UNITS]
# Baseline rates: device types per 1,000 device days, the rest per 10,000 patient days.
BASE = {"CLABSI": (1.0, 0.8), "CAUTI": (1.3, 1.1), "VAE": (2.0, 0.0), "CDIFF": (7.0, 5.0),
        "MRSA": (1.0, 0.9)}
TYPES = tuple(BASE)
# The planted special-cause signal: (unit, type) -> {month: events}
CLUSTER = {("MICU", "CLABSI"): {date(2026, 8, 1): 5, date(2026, 9, 1): 6,
                                date(2026, 10, 1): 5}}


@dataclass
class Ev:
    unit: str
    day: date | None
    etype: str
    poa: str = "N"
    attr: str = ""
    patient: str = ""
    admit: str = ""
    raw_type: str = ""
    raw_day: str = ""
    tag: str = ""
    event_id: str = ""


def _csv(cols: list[str], rows: list[list[object]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    w.writerows(rows)
    return buf.getvalue()


def _poisson(rng: random.Random, lam: float) -> int:
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def _days_in(month: date) -> int:
    return (add_months(month, 1) - month).days


def _months() -> list[date]:
    return [add_months(FIRST, i) for i in range(N_MONTHS)]


def _expo(u: Unit, etype: str, pd: int, dev: dict[str, int]) -> float:
    return {"CLABSI": dev["cl"], "CAUTI": dev["uc"], "VAE": dev["vent"]}.get(etype, pd)


def _rate(u: Unit, etype: str) -> float:
    icu, other = BASE[etype]
    return icu if u.utype == "ICU" else other


def _scale(etype: str) -> int:
    return 1000 if etype in ("CLABSI", "CAUTI", "VAE") else 10000


@dataclass
class Row:
    unit: str
    month: str
    utype: str
    pd: str
    cl: str
    uc: str
    vent: str

    def cells(self) -> list[object]:
        return [self.unit, self.month, self.utype, self.pd, self.cl, self.uc, self.vent]


def simulate(rng: random.Random) -> tuple[list[Row], list[Ev], dict[tuple[str, date], int]]:
    rows: list[Row] = []
    evs: list[Ev] = []
    pdays: dict[tuple[str, date], int] = {}
    patient = 0

    def new_patient() -> str:
        nonlocal patient
        patient += 1
        return f"P{patient:06d}"

    for m in _months():
        for u in UNITS:
            pd = round(u.beds * _days_in(m) * u.occupancy * rng.uniform(0.95, 1.05))
            dev = {"cl": round(pd * u.cl * rng.uniform(0.93, 1.07)),
                   "uc": round(pd * u.uc * rng.uniform(0.93, 1.07)),
                   "vent": round(pd * u.vent * rng.uniform(0.93, 1.07))}
            pdays[(u.name, m)] = pd
            rows.append(Row(u.name, f"{m:%Y-%m}", u.utype, str(pd), str(dev["cl"]),
                            str(dev["uc"]), str(dev["vent"])))
            for t in TYPES:
                lam = _rate(u, t) * _expo(u, t, pd, dev) / _scale(t)
                k = CLUSTER.get((u.name, t), {}).get(m)
                if k is None:
                    k = _poisson(rng, lam)
                for _ in range(k):
                    day = m + timedelta(days=rng.randrange(_days_in(m)))
                    admit = day - timedelta(days=rng.randint(3, 25))
                    shown = u.name
                    if rng.random() < 0.1:
                        shown = rng.choice(UNIT_NAMES)
                    evs.append(Ev(shown, day, t, "N", u.name if shown != u.name else "",
                                  new_patient(), admit.isoformat()))
            if rng.random() < 0.12:
                t = rng.choice(["CDIFF", "CAUTI", "CLABSI"])
                day = m + timedelta(days=rng.randrange(_days_in(m)))
                admit = day - timedelta(days=rng.randint(0, 1))
                evs.append(Ev(u.name, day, t, "Y", "", new_patient(), admit.isoformat(),
                              tag="poa"))
    return rows, evs, pdays


def _take(rng: random.Random, pool: list[Ev], n: int) -> list[Ev]:
    free = [e for e in pool if not e.tag]
    if len(free) < n:
        raise AssertionError(f"not enough events to plant {n} defects ({len(free)} left)")
    out = rng.sample(free, n)
    for e in out:
        e.tag = "picked"
    return out


def _fresh(rng: random.Random, evs: list[Ev], tag: str, n: int, patient0: int,
           **kw: object) -> list[Ev]:
    out = []
    for i in range(n):
        u = rng.choice(["3W", "4N", "5N", "TELE", "SICU"])
        t = rng.choice(["CDIFF", "MRSA", "CAUTI"])
        day = date(2026, rng.randint(1, 10), rng.randint(1, 25))
        e = Ev(u, day, t, "N", "", f"P{patient0 + i:06d}",
               (day - timedelta(days=rng.randint(4, 20))).isoformat(), tag=tag)
        for k, v in kw.items():
            setattr(e, k, v)
        out.append(e)
    evs.extend(out)
    return out


def plant(rng: random.Random, rows: list[Row], evs: list[Ev]) -> list[Row]:
    """Damage a known number of records. Returns extra denominator rows to append."""
    clean = [e for e in evs if not e.tag and e.day and e.day.day <= 25 and e.day.year == 2026
             and e.attr == ""]
    base = 900000
    for e in _take(rng, clean, 4):
        e.tag = "orig"
        evs.append(Ev(e.unit, e.day + timedelta(days=rng.randint(2, 6)), e.etype, "N", e.attr,
                      e.patient, e.admit, tag="HR005"))
    for e in _take(rng, [x for x in evs if not x.tag], 4):
        e.tag = "HR006"
        assert e.day is not None
        e.admit = (e.day - timedelta(days=rng.randint(0, 1))).isoformat()
    _fresh(rng, evs, "HR007", 4, base + 10, day=None)
    for e, d in zip(_fresh(rng, evs, "HR008", 3, base + 20), (date(2026, 12, 15), date(2027, 1, 10),
                                                              date(2027, 2, 3)), strict=True):
        e.day = d
    for e, (u, m) in zip(_fresh(rng, evs, "HR001", 4, base + 30),
                         (("6S", date(2026, 5, 12)), ("7E", date(2026, 7, 20)),
                          ("3W", date(2024, 8, 9)), ("4N", date(2024, 9, 14))), strict=True):
        e.unit, e.day = u, m
        e.admit = (m - timedelta(days=9)).isoformat()
    for e, (u, m) in zip(_fresh(rng, evs, "HR003", 3, base + 40),
                         (("3W", date(2026, 3, 8)), ("REHAB", date(2026, 6, 15)),
                          ("TELE", date(2025, 9, 4))), strict=True):
        e.unit, e.day, e.etype = u, m, "VAE"
        e.admit = (m - timedelta(days=9)).isoformat()
    bad = _fresh(rng, evs, "HR011", 4, base + 50)
    bad[0].raw_type = "CLABSII"
    bad[1].raw_type = "central line infxn"
    bad[2].poa = "maybe"
    bad[3].admit = "2026-02-30"

    busy = {(e.unit, e.day.replace(day=1)) for e in evs if e.day} | {
        (e.attr, e.day.replace(day=1)) for e in evs if e.day and e.attr}
    quiet = [r for r in rows if r.unit in ("REHAB", "TELE")
             and (r.unit, date.fromisoformat(r.month + "-01")) not in busy]
    picks = rng.sample(quiet, 4 + 3 + 1 + 2)
    r9, r2, r11, r12 = picks[:4], picks[4:7], picks[7], picks[8:]
    for r, (col, val) in zip(r9, (("pd", "-120"), ("cl", "n/a"), ("uc", "-5"), ("vent", "x")),
                             strict=True):
        setattr(r, col, val)
    for r in r2:
        r.cl = str(int(r.pd) + rng.randint(10, 50))
    r11.month = "2026-13"
    return [replace(r) for r in r12]


def predicted_csv(rng: random.Random) -> str:
    out = []
    for u in UNITS:
        for t in TYPES:
            if t == "VAE" and u.vent == 0:
                continue
            out.append([u.name, LABEL[t], f"{_rate(u, t) * rng.uniform(0.9, 1.15):.2f}"])
    return _csv(PRED_COLUMNS, out)


def event_rows(evs: list[Ev]) -> tuple[list[Ev], list[list[object]]]:
    ordered = sorted(evs, key=lambda e: (e.day is None, e.day or date.max, e.unit, e.etype,
                                         e.patient))
    for i, e in enumerate(ordered, start=1):
        e.event_id = f"E{i:05d}"
    return ordered, [[e.event_id, e.unit, e.day.isoformat() if e.day else "",
                      e.raw_type or LABEL[e.etype], e.poa, e.attr, e.patient, e.admit]
                     for e in ordered]


def generate(seed: int = SEED) -> dict[str, str]:
    rng = random.Random(seed)
    rows, evs, _ = simulate(rng)
    dup_rows = plant(rng, rows, evs)
    ordered, ev_rows = event_rows(evs)
    pool = [e for e in ordered if e.tag == "" and e.day and e.day.year == 2026]
    for e in rng.sample(pool, 3):
        ev_rows.append([e.event_id, e.unit, e.day.isoformat(), LABEL[e.etype], e.poa, e.attr,
                        e.patient, e.admit])
    cells = [r.cells() for r in rows] + [r.cells() for r in dup_rows]
    return {
        "denominators.csv": _csv(DENOM_COLUMNS, cells),
        "events.csv": _csv(EVENT_COLUMNS, ev_rows),
        "predicted.csv": predicted_csv(rng),
        "policy.toml": POLICY_TOML,
    }


def write_demo(out_dir: str | Path, seed: int = SEED) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for rel, text in generate(seed).items():
        p = out / rel
        p.write_bytes(text.encode("utf-8"))
        paths.append(p)
    return paths
