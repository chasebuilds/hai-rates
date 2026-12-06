"""Statistical process control: u-charts for rates, g-charts for days between rare events,
and the special-cause rules, all computed from a configurable baseline period."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from hai_rates.model import (
    EVENT_TYPES,
    Event,
    Policy,
    add_months,
    month_key,
    scale_for,
)
from hai_rates.rates import ALL_UNITS, Index
from hai_rates.stats import median

RULE_TEXT = {
    "R1": "point outside the control limits",
    "R2": "run of points on one side of the center line",
    "R3": "trend of points rising or falling",
    "R4": "2 of 3 points beyond the warning limit on one side",
}
Signal = tuple[str, str]  # (rule, side) with side "high" or "low"


@dataclass(frozen=True)
class Point:
    label: str  # "2026-03" for a u-chart, the event date for a g-chart
    value: float  # rate per scale (u) or event-free days since the last event (g)
    n: float  # exposure days (u); 0 for a g-chart
    center: float
    ucl: float
    lcl: float  # never below 0
    sigma: float
    z: float
    baseline: bool
    signals: tuple[Signal, ...] = ()
    events: int = 0


@dataclass(frozen=True)
class Chart:
    kind: str  # "u" or "g"
    scope: str  # a unit or ALL_UNITS
    etype: str
    scale: int  # rate scale for a u-chart, 1 for a g-chart
    computed: bool
    note: str
    center: float
    baseline: tuple[date, date]
    baseline_events: int
    points: tuple[Point, ...]
    last_event: date | None = None

    @property
    def signalled(self) -> list[Point]:
        return [p for p in self.points if p.signals]

    @property
    def monitoring_signals(self) -> list[Point]:
        return [p for p in self.points if p.signals and not p.baseline]


def meaning(kind: str, side: str) -> str:
    """What a signal side means: a high rate is adverse, a long gap between events is not."""
    adverse = (side == "high") == (kind == "u")
    return "adverse" if adverse else "favorable"


def evaluate(values: Sequence[float], zs: Sequence[float], *, run_length: int = 8,
             trend_length: int = 6, limit: float = 3.0, warn: float = 2.0,
             run_zs: Sequence[float] | None = None) -> list[set[Signal]]:
    """Special-cause rules over a series. `zs` are distances from the center in sigmas.

    R1: |z| over `limit`. R2: `run_length` points in a row on one side (a point on the center
    line breaks the run); flagged from the last point of the run length on. R3: `trend_length`
    points in a row each strictly above (or below) the one before; flagged from the last point
    of the trend length on. R4: two of three consecutive points beyond `warn` sigma on the same
    side; the points beyond it are flagged. `run_zs` replaces `zs` for the run rule only (a
    g-chart counts runs against the median, since gaps between events are skewed).
    """
    n = len(zs)
    out: list[set[Signal]] = [set() for _ in range(n)]
    for i, z in enumerate(zs):
        if z > limit:
            out[i].add(("R1", "high"))
        elif z < -limit:
            out[i].add(("R1", "low"))
    run, side = 0, 0
    for i, z in enumerate(zs if run_zs is None else run_zs):
        s = (z > 0) - (z < 0)
        run = run + 1 if s == side and s != 0 else (1 if s != 0 else 0)
        side = s
        if run >= run_length:
            out[i].add(("R2", "high" if s > 0 else "low"))
    up = down = 1
    for i in range(1, n):
        up = up + 1 if values[i] > values[i - 1] else 1
        down = down + 1 if values[i] < values[i - 1] else 1
        if up >= trend_length:
            out[i].add(("R3", "high"))
        if down >= trend_length:
            out[i].add(("R3", "low"))
    for i in range(2, n):
        win = range(i - 2, i + 1)
        for name, test in (("high", lambda z: z > warn), ("low", lambda z: z < -warn)):
            beyond = [j for j in win if test(zs[j])]
            if len(beyond) >= 2:
                for j in beyond:
                    out[j].add(("R4", name))
    return out


def baseline_window(ix: Index, pol: Policy) -> tuple[date, date]:
    """(first month, last month) of the baseline; default is the first 12 months of the data."""
    first = pol.baseline_start or (ix.months[0] if ix.months else date(1970, 1, 1))
    last = pol.baseline_end or add_months(first, 11)
    return first, last


def _scopes(ix: Index) -> dict[str, list[str]]:
    return {ALL_UNITS: list(ix.units), **{u: [u] for u in ix.units}}


def u_chart(ix: Index, scope: str, units: list[str], etype: str, pol: Policy) -> Chart:
    scale = scale_for(etype)
    lo, hi = baseline_window(ix, pol)
    months = [m for m in ix.months if ix.exposure(etype, units, [m]) > 0]
    in_base = [m for m in months if lo <= m <= hi]
    base_n = sum(ix.exposure(etype, units, [m]) for m in in_base)
    base_events = sum(ix.events(etype, units, [m]) for m in in_base)
    if not months:
        return Chart("u", scope, etype, scale, False, "no exposure days", 0.0, (lo, hi), 0, ())
    if not in_base or base_events < pol.u_min_events:
        why = ("no exposure days in the baseline" if not in_base else
               f"{base_events} events in the baseline, under the minimum of "
               f"{pol.u_min_events} for a u-chart (rare events belong on a g-chart)")
        return Chart("u", scope, etype, scale, False, why, 0.0, (lo, hi), base_events, ())
    ubar = base_events / base_n
    values, zs, rows = [], [], []
    for m in months:
        n = ix.exposure(etype, units, [m])
        k = ix.events(etype, units, [m])
        sigma = math.sqrt(ubar / n)
        values.append(k / n * scale)
        zs.append((k / n - ubar) / sigma)
        rows.append((m, n, k, sigma))
    sig = evaluate(values, zs, run_length=pol.run_length, trend_length=pol.trend_length,
                   limit=pol.limit_sigma, warn=pol.warn_sigma)
    points = tuple(
        Point(month_key(m), v, n, ubar * scale, (ubar + pol.limit_sigma * s) * scale,
              max(0.0, (ubar - pol.limit_sigma * s) * scale), s * scale, z, lo <= m <= hi,
              tuple(sorted(sg)), k)
        for (m, n, k, s), v, z, sg in zip(rows, values, zs, sig, strict=True))
    return Chart("u", scope, etype, scale, True, "", ubar * scale, (lo, hi), base_events, points)


def u_charts(ix: Index, pol: Policy, etypes=EVENT_TYPES) -> list[Chart]:
    return [u_chart(ix, scope, units, t, pol) for scope, units in _scopes(ix).items()
            for t in etypes if ix.exposure(t, units) > 0]


def event_gaps(days: Sequence[date]) -> list[tuple[date, int]]:
    """(event date, days since the previous event) for every event after the first."""
    xs = sorted(days)
    return [(b, (b - a).days) for a, b in zip(xs, xs[1:], strict=False)]


def g_chart(scope: str, etype: str, days: Sequence[date], pol: Policy,
            window: tuple[date, date]) -> Chart:
    lo, hi = window
    end = add_months(hi, 1) - timedelta(days=1)
    xs = sorted(days)
    gaps = [(d, max(0, g - 1)) for d, g in event_gaps(xs)]
    base = [g for d, g in gaps if lo <= d <= end]
    last = xs[-1] if xs else None
    n_base = sum(1 for d in xs if lo <= d <= end)
    if n_base < pol.g_min_events:
        return Chart("g", scope, etype, 1, False,
                     f"{n_base} events in the baseline, under the minimum of {pol.g_min_events}",
                     0.0, window, n_base, (), last)
    gbar = sum(base) / len(base)
    sigma = math.sqrt(gbar * (gbar + 1))
    if sigma == 0:
        return Chart("g", scope, etype, 1, False, "every baseline gap is 0 days", 0.0, window,
                     n_base, (), last)
    values = [float(g) for _, g in gaps]
    # Geometric gaps are skewed, so the upper limit is the probability limit that matches the
    # tail beyond `limit_sigma` on a normal curve, not mean + 3 sigma.
    tail = 0.5 * math.erfc(pol.limit_sigma / math.sqrt(2))
    ucl = max(gbar, math.log(tail) / math.log(1 - 1 / (gbar + 1)) - 1)
    up = (ucl - gbar) / pol.limit_sigma or 1.0
    zs = [(g - gbar) / (up if g >= gbar else sigma) for g in values]
    mid = median([float(x) for x in base]) or 0.0
    sig = evaluate(values, zs, run_length=pol.run_length, trend_length=pol.trend_length,
                   limit=pol.limit_sigma, warn=pol.warn_sigma,
                   run_zs=[(g - mid) / sigma for g in values])
    lcl = max(0.0, gbar - pol.limit_sigma * sigma)
    points = tuple(
        Point(d.isoformat(), v, 0.0, gbar, ucl, lcl, sigma, z, lo <= d <= end, tuple(sorted(sg)),
              1)
        for (d, _), v, z, sg in zip(gaps, values, zs, sig, strict=True))
    return Chart("g", scope, etype, 1, True, "", gbar, window, n_base, points, last)


def g_charts(ix: Index, events: Sequence[Event], pol: Policy, etypes=EVENT_TYPES,
             ) -> list[Chart]:
    by: dict[tuple[str, str], list[date]] = defaultdict(list)
    for e in events:
        if e.day is not None:
            by[(ALL_UNITS, e.etype)].append(e.day)
            by[(e.where, e.etype)].append(e.day)
    window = baseline_window(ix, pol)
    scopes = [ALL_UNITS, *ix.units]
    return [g_chart(s, t, by[(s, t)], pol, window) for s in scopes for t in etypes
            if by.get((s, t))]


DayGap = tuple[str, str, date, int, int]


def days_between_rows(events: Sequence[Event]) -> list[DayGap]:
    """(scope, type, event date, days since previous, event-free days) for every gap."""
    by: dict[tuple[str, str], list[date]] = defaultdict(list)
    for e in events:
        if e.day is not None:
            by[(ALL_UNITS, e.etype)].append(e.day)
            by[(e.where, e.etype)].append(e.day)
    out = []
    for (scope, t), days in sorted(by.items(), key=lambda kv: (kv[0][0] != ALL_UNITS, kv[0][0],
                                                              EVENT_TYPES.index(kv[0][1]))):
        for d, g in event_gaps(days):
            out.append((scope, t, d, g, max(0, g - 1)))
    return out

