"""Run every check and metric once and hold the results."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from hai_rates import rates, spc
from hai_rates.model import EVENT_TYPES, Dataset, Denom, Event, Flag, Policy, Predicted
from hai_rates.quality import check


@dataclass(frozen=True)
class Analysis:
    policy: Policy
    as_of: date
    org: str
    first: date | None
    last: date | None
    totals: dict[str, int]
    flags: list[Flag]
    index: rates.Index
    denoms: list[Denom]
    events_all: list[Event]
    counted: list[Event]
    poa_excluded: list[Event]
    left_out: dict[int, str]
    predicted: list[Predicted]
    hospital: list[rates.RateRow]
    unit_rates: list[rates.RateRow]
    type_rates: list[rates.RateRow]
    utilization: list[rates.DurRow]
    monthly: list[tuple[str, list[rates.RateRow]]]
    quarterly: list[tuple[str, list[rates.RateRow]]]
    sir: list[rates.SirRow]
    baseline: tuple[date, date]
    u_charts: list[spc.Chart]
    g_charts: list[spc.Chart]


def analyze(ds: Dataset, as_of: date) -> Analysis:
    pol = ds.policy
    checked = check(ds, as_of)
    ix = rates.Index(checked.denoms, checked.counted)
    errors = sum(f.severity == "error" for f in checked.flags)
    totals = {
        "events_read": len(ds.events), "events_counted": len(checked.counted),
        "events_poa_excluded": len(checked.poa_excluded),
        "events_left_out": len(checked.left_out),
        "denominator_rows": len(ds.denoms), "denominator_rows_used": len(checked.denoms),
        "units": len(ix.units), "months": len(ix.months),
        "flags": len(checked.flags), "errors": errors,
        "warnings": len(checked.flags) - errors,
    }
    ucharts = spc.u_charts(ix, pol)
    gcharts = spc.g_charts(ix, checked.counted, pol)
    return Analysis(
        pol, as_of, pol.org_name, ix.months[0] if ix.months else None,
        ix.months[-1] if ix.months else None, totals, checked.flags, ix, checked.denoms,
        ds.events, checked.counted, checked.poa_excluded, checked.left_out, checked.predicted,
        [rates.rate_row(ix, rates.ALL_UNITS, t, pol) for t in EVENT_TYPES],
        rates.rate_table(ix, rates.unit_groups(ix), pol),
        rates.rate_table(ix, rates.type_groups(ix), pol), rates.utilization_table(ix),
        rates.trend_table(ix, pol, "month"), rates.trend_table(ix, pol, "quarter"),
        rates.sir_table(ix, checked.predicted, pol), spc.baseline_window(ix, pol), ucharts,
        gcharts)
