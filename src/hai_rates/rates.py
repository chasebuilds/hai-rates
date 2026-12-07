"""Rates, device utilization, SIR and month or quarter trends from the counted events."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from functools import lru_cache

from hai_rates.model import (
    DEVICE_FIELDS,
    EVENT_TYPES,
    PATIENT_SCALE,
    Denom,
    Event,
    Policy,
    Predicted,
    exposure_field,
    first_of_month,
    month_key,
    quarter_key,
    scale_for,
)
from hai_rates.stats import poisson_ci

ALL_UNITS = "All units"


@lru_cache(maxsize=4096)
def count_ci(x: int, confidence: float, method: str) -> tuple[float, float]:
    return poisson_ci(x, confidence, method)


def rate(events: int, exposure: float, scale: int) -> float | None:
    """Events per `scale` exposure days; None when there is no exposure."""
    return events / exposure * scale if exposure > 0 else None


@dataclass(frozen=True)
class RateRow:
    key: str
    etype: str
    events: int
    exposure: float  # device days for device-associated types, else patient days
    scale: int
    rate: float | None
    ci_low: float | None
    ci_high: float | None
    patient_days: float
    rate_pd: float | None  # events per 10,000 patient days


@dataclass(frozen=True)
class DurRow:
    key: str
    device: str  # a DEVICE_FIELDS name
    device_days: float
    patient_days: float
    ratio: float | None


@dataclass(frozen=True)
class SirRow:
    key: str  # a unit, or ALL_UNITS
    etype: str
    observed: int
    predicted: float
    sir: float | None
    ci_low: float | None
    ci_high: float | None
    reliable: bool  # False: predicted count is under the minimum, do not interpret
    signal: str  # "above", "below" or "" (interval excludes 1)


class Index:
    """Valid denominator rows by (unit, month) and counted events by (unit, month, type)."""

    def __init__(self, denoms: Iterable[Denom], events: Iterable[Event]) -> None:
        self.cells: dict[tuple[str, date], Denom] = {}
        for d in denoms:
            if d.month is not None:
                self.cells.setdefault((d.unit, d.month), d)
        self.counts: Counter[tuple[str, date, str]] = Counter(
            (e.where, first_of_month(e.day), e.etype) for e in events if e.day is not None)
        self.units = sorted({u for u, _ in self.cells})
        self.months = sorted({m for _, m in self.cells})
        self.unit_type: dict[str, str] = {}
        for (u, _), d in sorted(self.cells.items(), key=lambda kv: kv[0][1]):
            if d.unit_type:
                self.unit_type[u] = d.unit_type

    def keys(self, units: Iterable[str] | None = None, months: Iterable[date] | None = None,
             ) -> list[tuple[str, date]]:
        us = None if units is None else set(units)
        ms = None if months is None else set(months)
        return [k for k in self.cells if (us is None or k[0] in us)
                and (ms is None or k[1] in ms)]

    def exposure(self, etype: str, units=None, months=None) -> float:
        field = exposure_field(etype)
        return sum(self.cells[k].days(field) for k in self.keys(units, months))

    def patient_days(self, units=None, months=None) -> float:
        return sum(self.cells[k].days("patient_days") for k in self.keys(units, months))

    def device_days(self, field: str, units=None, months=None) -> float:
        return sum(self.cells[k].days(field) for k in self.keys(units, months))

    def events(self, etype: str, units=None, months=None) -> int:
        return sum(self.counts.get((u, m, etype), 0) for u, m in self.keys(units, months))


def rate_row(ix: Index, key: str, etype: str, pol: Policy, units=None, months=None) -> RateRow:
    n = ix.events(etype, units, months)
    exp = ix.exposure(etype, units, months)
    pdays = ix.patient_days(units, months)
    scale = scale_for(etype)
    lo = hi = None
    if exp > 0:
        a, b = count_ci(n, pol.confidence, pol.method)
        lo, hi = a / exp * scale, b / exp * scale
    return RateRow(key, etype, n, exp, scale, rate(n, exp, scale), lo, hi, pdays,
                   rate(n, pdays, PATIENT_SCALE))


def rate_table(ix: Index, groups: dict[str, list[str]], pol: Policy) -> list[RateRow]:
    """One row per group and event type; `groups` maps a label to its units."""
    return [rate_row(ix, label, t, pol, units=units) for label, units in groups.items()
            for t in EVENT_TYPES]


def unit_groups(ix: Index) -> dict[str, list[str]]:
    return {u: [u] for u in ix.units}


def type_groups(ix: Index) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for u in ix.units:
        out.setdefault(ix.unit_type.get(u) or "(no type)", []).append(u)
    return dict(sorted(out.items()))


def utilization(ix: Index, units=None, months=None, key: str = ALL_UNITS) -> list[DurRow]:
    pdays = ix.patient_days(units, months)
    out = []
    for field in DEVICE_FIELDS:
        dd = ix.device_days(field, units, months)
        out.append(DurRow(key, field, dd, pdays, dd / pdays if pdays > 0 else None))
    return out


def utilization_table(ix: Index) -> list[DurRow]:
    rows = [r for u in ix.units for r in utilization(ix, [u], None, u)]
    return rows + utilization(ix)


def period_key(kind: str) -> Callable[[date], str]:
    return month_key if kind == "month" else quarter_key


def trend_table(ix: Index, pol: Policy, kind: str = "month", etypes=EVENT_TYPES,
                ) -> list[tuple[str, list[RateRow]]]:
    """Hospital-wide rates per month or quarter: [(period, [RateRow per type])]."""
    key = period_key(kind)
    buckets: dict[str, list[date]] = {}
    for m in ix.months:
        buckets.setdefault(key(m), []).append(m)
    return [(label, [rate_row(ix, label, t, pol, months=ms) for t in etypes])
            for label, ms in buckets.items()]


def unit_trend_rows(ix: Index, pol: Policy, kind: str = "month") -> list[RateRow]:
    """Per-unit rate per month or quarter for every type (rows keyed 'unit period')."""
    key = period_key(kind)
    out = []
    for u in ix.units:
        buckets: dict[str, list[date]] = {}
        for m in sorted(m for (uu, m) in ix.cells if uu == u):
            buckets.setdefault(key(m), []).append(m)
        for label, ms in buckets.items():
            out.extend(rate_row(ix, f"{u} {label}", t, pol, units=[u], months=ms)
                       for t in EVENT_TYPES)
    return out


def sir_window(ix: Index, pol: Policy) -> list[date]:
    return [m for m in ix.months if (pol.sir_start is None or m >= pol.sir_start)
            and (pol.sir_end is None or m <= pol.sir_end)]


def valid_predicted(preds: Iterable[Predicted]) -> list[Predicted]:
    """Rows with a known type and a rate; a later row for the same unit and type is ignored."""
    seen: set[tuple[str, str]] = set()
    out = []
    for p in preds:
        if p.bad or p.rate is None or (p.unit, p.etype) in seen:
            continue
        seen.add((p.unit, p.etype))
        out.append(p)
    return out


def expected_count(ix: Index, p: Predicted, months: list[date]) -> float:
    assert p.rate is not None
    return p.rate * ix.exposure(p.etype, [p.unit], months) / scale_for(p.etype)


def make_sir(key: str, etype: str, observed: int, predicted: float, pol: Policy) -> SirRow:
    reliable = predicted >= pol.min_predicted and predicted > 0
    if predicted <= 0:
        return SirRow(key, etype, observed, predicted, None, None, None, False, "")
    lo, hi = count_ci(observed, pol.confidence, pol.method)
    sir = observed / predicted
    lo, hi = lo / predicted, hi / predicted
    # A row under the minimum predicted count is not interpreted, so it never signals.
    signal = "" if not reliable else "above" if lo > 1 else "below" if hi < 1 else ""
    return SirRow(key, etype, observed, predicted, sir, lo, hi, reliable, signal)


def sir_table(ix: Index, preds: Iterable[Predicted], pol: Policy) -> list[SirRow]:
    """SIR per unit and type that has a predicted rate, then hospital-wide per type."""
    months = sir_window(ix, pol)
    rows: list[SirRow] = []
    totals: dict[str, tuple[int, float]] = {}
    for p in sorted(valid_predicted(preds), key=lambda p: (p.unit, EVENT_TYPES.index(p.etype))):
        if p.unit not in ix.units:
            continue
        obs = ix.events(p.etype, [p.unit], months)
        exp = expected_count(ix, p, months)
        rows.append(make_sir(p.unit, p.etype, obs, exp, pol))
        o, e = totals.get(p.etype, (0, 0.0))
        totals[p.etype] = (o + obs, e + exp)
    for t in EVENT_TYPES:
        if t in totals:
            rows.append(make_sir(ALL_UNITS, t, totals[t][0], totals[t][1], pol))
    return rows

