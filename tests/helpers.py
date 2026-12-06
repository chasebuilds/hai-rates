"""Small hand-built datasets for tests. Everything is synthetic."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from hai_rates.analysis import Analysis, analyze
from hai_rates.model import Dataset, Denom, Event, Policy, Predicted

AS_OF = date(2026, 12, 1)
M0 = date(2026, 1, 1)


def months(n: int, start: date = M0) -> list[date]:
    out = []
    y, m = start.year, start.month
    for _ in range(n):
        out.append(date(y, m, 1))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def policy(**kw) -> Policy:
    return replace(Policy(), **kw)


def denom(unit: str = "U1", month: date = M0, pd: float = 1000, cl: float = 400,
          uc: float = 500, vent: float = 100, utype: str = "ICU", row: int = 2,
          bad: tuple[str, ...] = ()) -> Denom:
    return Denom(row=row, unit=unit, month=month, unit_type=utype, patient_days=pd,
                 central_line_days=cl, urinary_catheter_days=uc, ventilator_days=vent, bad=bad)


def event(eid: str, *, unit: str = "U1", day: date | None = date(2026, 1, 10),
          etype: str = "CLABSI", poa: bool = False, attr: str = "", patient: str = "",
          admit: date | None = None, row: int = 2, bad: tuple[str, ...] = ()) -> Event:
    return Event(row=row, event_id=eid, unit=unit, day=day, etype=etype, raw_type=etype, poa=poa,
                 attr_unit=attr, patient=patient, admit=admit, bad=bad)


def predicted(unit: str, etype: str, rate: float | None, row: int = 2,
              bad: tuple[str, ...] = ()) -> Predicted:
    return Predicted(row=row, unit=unit, etype=etype, rate=rate, bad=bad)


def dataset(denoms: list[Denom], events: list[Event] | None = None,
            preds: list[Predicted] | None = None, pol: Policy | None = None) -> Dataset:
    ds_events = [replace(e, row=i + 2) for i, e in enumerate(events or [])]
    ds_denoms = [replace(d, row=i + 2) for i, d in enumerate(denoms)]
    return Dataset(ds_denoms, ds_events, preds or [], pol or Policy())


def run(denoms: list[Denom], events: list[Event] | None = None,
        preds: list[Predicted] | None = None, pol: Policy | None = None,
        as_of: date = AS_OF) -> Analysis:
    return analyze(dataset(denoms, events, preds, pol), as_of)


def rules(an: Analysis) -> list[str]:
    return [f.rule for f in an.flags]


def year_denoms(unit: str = "U1", n: int = 12, **kw) -> list[Denom]:
    return [denom(unit, m, **kw) for m in months(n)]
