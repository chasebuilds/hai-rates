"""Text, JSON and CSV output."""

from __future__ import annotations

import csv
import io
import json

from hai_rates import __version__
from hai_rates.analysis import Analysis
from hai_rates.model import DEVICE_LABELS, EVENT_LABELS, EVENT_TYPES, Flag
from hai_rates.quality import RULES
from hai_rates.rates import ALL_UNITS, DurRow, RateRow, SirRow
from hai_rates.spc import Chart, Point, days_between_rows, meaning
from hai_rates.util import interval, iso, num

NOTE = ("Synthetic data only. Modeled on NHSN-style surveillance definitions, not an official "
        "implementation. Predicted values are illustrative, not NHSN baselines. Flags are for "
        "review.")


def table(headers: list[str], rows: list[list[str]], left: int = 1) -> list[str]:
    """Plain-text table; the first `left` columns are left-aligned."""
    widths = [max(len(h), *(len(r[i]) for r in rows)) if rows else len(h)
              for i, h in enumerate(headers)]

    def fmt(cells: list[str]) -> str:
        return "  " + "  ".join(c.ljust(w) if i < left else c.rjust(w)
                                for i, (c, w) in enumerate(zip(cells, widths, strict=True)))

    return [fmt(headers)] + [fmt(r) for r in rows]


def rate_line(r: RateRow) -> list[str]:
    return [EVENT_LABELS[r.etype], f"{r.events:,}", f"{r.exposure:,.0f}", num(r.rate),
            interval(r.ci_low, r.ci_high), num(r.rate_pd)]


RATE_HEADERS = ["Event", "Events", "Exposure days", "Rate", "95% CI", "Per 10,000 pt days"]


def rate_headers(confidence: float) -> list[str]:
    """RATE_HEADERS with the interval column named for the confidence actually used."""
    return [f"{confidence:.0%} CI" if h == "95% CI" else h for h in RATE_HEADERS]


def sir_note(r: SirRow) -> str:
    if not r.reliable:
        return "do not interpret"
    return {"above": "above 1", "below": "below 1"}.get(r.signal, "")


def sir_line(r: SirRow) -> list[str]:
    return [r.key, EVENT_LABELS[r.etype], f"{r.observed:,}", num(r.predicted), num(r.sir),
            interval(r.ci_low, r.ci_high), sir_note(r)]


SIR_HEADERS = ["Unit", "Event", "Observed", "Predicted", "SIR", "CI", "Note"]


def dur_line(d: DurRow) -> list[str]:
    return [d.key, DEVICE_LABELS[d.device], f"{d.device_days:,.0f}", f"{d.patient_days:,.0f}",
            num(d.ratio, 3)]


def signal_text(p: Point, c: Chart) -> str:
    parts = [f"{rule} {side} ({meaning(c.kind, side)})" for rule, side in p.signals]
    return ", ".join(parts)


def chart_name(c: Chart) -> str:
    return f"{c.scope} {EVENT_LABELS[c.etype]} {c.kind}-chart"


def flags_text(flags: list[Flag], limit: int | None = None) -> str:
    if not flags:
        return "No flags.\n"
    shown = flags if not limit else flags[:limit]
    lines = [f"  {f.id}  {f.severity:<7} {f.source}:{f.row}  {f.subject}  {f.message}"
             for f in shown]
    if len(shown) < len(flags):
        lines.append(f"  ... {len(flags) - len(shown)} more (use the flags command)")
    return "\n".join(lines) + "\n"


def monitoring_signals(an: Analysis) -> list[tuple[Chart, Point]]:
    return [(c, p) for c in [*an.u_charts, *an.g_charts] if c.computed
            for p in c.monitoring_signals]


def spc_counts(an: Analysis) -> dict[str, int]:
    done = [c for c in [*an.u_charts, *an.g_charts] if c.computed]
    return {"charts": len(an.u_charts) + len(an.g_charts), "computed": len(done),
            "with_monitoring_signal": sum(bool(c.monitoring_signals) for c in done)}


def to_text(an: Analysis, limit: int | None = 12) -> str:
    t = an.totals
    sc = spc_counts(an)
    span = f"{an.first:%Y-%m} to {an.last:%Y-%m}" if an.first and an.last else "no usable months"
    b0, b1 = an.baseline
    out = [f"hai-rates report: {an.org}", f"As of {an.as_of}. {NOTE}", "", "Summary",
           f"  Period / units                    {span} ({t['months']} months), "
           f"{t['units']} units",
           f"  Events read / counted             {t['events_read']:,} / {t['events_counted']:,} "
           f"({t['events_poa_excluded']:,} present on admission, {t['events_left_out']:,} left "
           "out)",
           f"  Denominator rows used             {t['denominator_rows_used']:,} of "
           f"{t['denominator_rows']:,}",
           f"  Control chart baseline            {b0:%Y-%m} to {b1:%Y-%m}",
           f"  Control charts                    {sc['computed']} computed of {sc['charts']}; "
           f"{sc['with_monitoring_signal']} with a special-cause signal after the baseline",
           f"  Flags                             {t['flags']:,} ({t['errors']:,} error, "
           f"{t['warnings']:,} warning)", ""]
    out += ["Hospital rates (all units)",
            *table(rate_headers(an.policy.confidence), [rate_line(r) for r in an.hospital]),
            ""]
    out += ["  Device-associated events (CLABSI, CAUTI, VAE) are per 1,000 device days of the "
            "matching device;", "  C. diff and MRSA bacteremia are per 10,000 patient days.", ""]
    units = sorted({r.key for r in an.unit_rates})
    by_key = {(r.key, r.etype): r for r in an.unit_rates}
    rows = []
    for u in units:
        cells = [u]
        for e in EVENT_TYPES:
            r = by_key[(u, e)]
            cells.append(f"{r.events} / {num(r.rate)}" if r.rate is not None else "-")
        rows.append(cells)
    out += ["Rates by unit (events / rate)",
            *table(["Unit", *(EVENT_LABELS[e] for e in EVENT_TYPES)], rows), ""]
    dur = {(d.key, d.device): d for d in an.utilization}
    dur_units = [*units, ALL_UNITS]
    out += ["Device utilization ratio (device days / patient days)",
            *table(["Unit", *DEVICE_LABELS.values()],
                   [[u, *(num(dur[(u, f)].ratio, 3) for f in DEVICE_LABELS)] for u in dur_units]),
            ""]
    sirs = [r for r in an.sir if r.key == ALL_UNITS or not r.reliable or r.signal]
    out += [f"SIR, observed over predicted ({an.policy.method} {an.policy.confidence:.0%} "
            "interval); hospital rows, plus unit rows that signal or cannot be read",
            *table(SIR_HEADERS, [sir_line(r) for r in sirs], 2), ""]
    out += ["Quarterly hospital rates (per 1,000 device days; C. diff and MRSA per 10,000 patient "
            "days)",
            *table(["Quarter", *(EVENT_LABELS[e] for e in EVENT_TYPES)],
                   [[label, *(num(r.rate) for r in rows_)] for label, rows_ in an.quarterly]), ""]
    sigs = monitoring_signals(an)
    out.append(f"Special-cause signals after the baseline ({len(sigs)})")
    shown = sigs if not limit else sigs[:limit]
    for c, p in shown:
        out.append(f"  {chart_name(c)}  {p.label}  value {num(p.value)} (limits "
                   f"{num(p.lcl)} to {num(p.ucl)})  {signal_text(p, c)}")
    if len(shown) < len(sigs):
        out.append(f"  ... {len(sigs) - len(shown)} more (use the spc command)")
    if not sigs:
        out.append("  none")
    out += ["", f"Flags ({t['flags']:,})", flags_text(an.flags, limit).rstrip("\n"), ""]
    return "\n".join(out)


def _r(x: float | None, nd: int = 4) -> float | None:
    return None if x is None else round(x, nd)


def rate_dict(r: RateRow) -> dict[str, object]:
    return {"key": r.key, "event_type": r.etype, "events": r.events,
            "exposure_days": round(r.exposure, 1), "scale": r.scale, "rate": _r(r.rate),
            "ci_low": _r(r.ci_low), "ci_high": _r(r.ci_high),
            "patient_days": round(r.patient_days, 1), "rate_per_10000_patient_days": _r(r.rate_pd)}


def sir_dict(r: SirRow) -> dict[str, object]:
    return {"unit": r.key, "event_type": r.etype, "observed": r.observed,
            "predicted": _r(r.predicted), "sir": _r(r.sir), "ci_low": _r(r.ci_low),
            "ci_high": _r(r.ci_high), "interpretable": r.reliable, "signal": r.signal}


def dur_dict(d: DurRow) -> dict[str, object]:
    return {"unit": d.key, "device": d.device, "device_days": d.device_days,
            "patient_days": d.patient_days, "ratio": _r(d.ratio)}


def flag_dict(f: Flag) -> dict[str, object]:
    return {"id": f.id, "rule": f.rule, "severity": f.severity, "source": f.source,
            "row": f.row, "subject": f.subject, "message": f.message}


def point_dict(p: Point) -> dict[str, object]:
    return {"label": p.label, "value": _r(p.value), "n": p.n, "center": _r(p.center),
            "ucl": _r(p.ucl), "lcl": _r(p.lcl), "z": _r(p.z), "baseline": p.baseline,
            "events": p.events, "signals": [list(s) for s in p.signals]}


def chart_dict(c: Chart) -> dict[str, object]:
    return {"kind": c.kind, "scope": c.scope, "event_type": c.etype, "computed": c.computed,
            "note": c.note, "center": _r(c.center), "baseline_start": iso(c.baseline[0]),
            "baseline_end": iso(c.baseline[1]), "baseline_events": c.baseline_events,
            "points": [point_dict(p) for p in c.points]}


def to_json(an: Analysis) -> str:
    pol = an.policy
    data = {
        "tool": "hai-rates", "version": __version__, "as_of": iso(an.as_of), "org": an.org,
        "note": NOTE, "totals": an.totals,
        "policy": {"repeat_window_days": pol.repeat_window_days, "poa_days": pol.poa_days,
                   "count_poa": pol.count_poa, "run_length": pol.run_length,
                   "trend_length": pol.trend_length, "limit_sigma": pol.limit_sigma,
                   "warn_sigma": pol.warn_sigma, "g_min_events": pol.g_min_events,
                   "u_min_events": pol.u_min_events,
                   "confidence": pol.confidence, "method": pol.method,
                   "min_predicted": pol.min_predicted,
                   "baseline_start": iso(an.baseline[0]), "baseline_end": iso(an.baseline[1])},
        "hospital": [rate_dict(r) for r in an.hospital],
        "units": [rate_dict(r) for r in an.unit_rates],
        "unit_types": [rate_dict(r) for r in an.type_rates],
        "utilization": [dur_dict(d) for d in an.utilization],
        "monthly": [{"period": k, "rates": [rate_dict(r) for r in rows]}
                    for k, rows in an.monthly],
        "quarterly": [{"period": k, "rates": [rate_dict(r) for r in rows]}
                      for k, rows in an.quarterly],
        "sir": [sir_dict(r) for r in an.sir],
        "u_charts": [chart_dict(c) for c in an.u_charts],
        "g_charts": [chart_dict(c) for c in an.g_charts],
        "flags": [flag_dict(f) for f in an.flags],
        "rules": {k: {"title": v[0], "severity": v[1]} for k, v in RULES.items()},
    }
    return json.dumps(data, indent=2) + "\n"


def _csv(cols: list[str], rows: list[list[object]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    w.writerows(rows)
    return buf.getvalue()


def _c(x: float | None, nd: int = 4) -> str:
    return "" if x is None else f"{x:.{nd}f}"


def rates_csv(rows: list[RateRow], name: str = "key") -> str:
    return _csv([name, "event_type", "events", "exposure_days", "scale", "rate", "ci_low",
                 "ci_high", "patient_days", "rate_per_10000_patient_days"],
                [[r.key, r.etype, r.events, f"{r.exposure:.0f}", r.scale, _c(r.rate), _c(r.ci_low),
                  _c(r.ci_high), f"{r.patient_days:.0f}", _c(r.rate_pd)] for r in rows])


def trend_csv(an: Analysis, kind: str = "month") -> str:
    data = an.monthly if kind == "month" else an.quarterly
    return rates_csv([r for _, rows in data for r in rows], "period")


def utilization_csv(an: Analysis) -> str:
    return _csv(["unit", "device", "device_days", "patient_days", "ratio"],
                [[d.key, d.device, f"{d.device_days:.0f}", f"{d.patient_days:.0f}",
                  _c(d.ratio)] for d in an.utilization])


def sir_csv(an: Analysis) -> str:
    return _csv(["unit", "event_type", "observed", "predicted", "sir", "ci_low", "ci_high",
                 "interpretable", "signal"],
                [[r.key, r.etype, r.observed, _c(r.predicted), _c(r.sir), _c(r.ci_low),
                  _c(r.ci_high), "yes" if r.reliable else "no", r.signal] for r in an.sir])


def spc_csv(an: Analysis) -> str:
    rows: list[list[object]] = []
    for c in [*an.u_charts, *an.g_charts]:
        for p in c.points:
            rows.append([c.kind, c.scope, c.etype, p.label, _c(p.value), _c(p.center), _c(p.lcl),
                         _c(p.ucl), _c(p.z), "yes" if p.baseline else "no", p.events,
                         ";".join(f"{r}-{s}" for r, s in p.signals)])
    return _csv(["chart", "scope", "event_type", "label", "value", "center", "lcl", "ucl", "z",
                 "baseline", "events", "signals"], rows)


def days_between_csv(an: Analysis) -> str:
    return _csv(["scope", "event_type", "event_date", "days_since_previous", "event_free_days"],
                [[s, t, d.isoformat(), g, f] for s, t, d, g, f in days_between_rows(an.counted)])


def flags_csv(flags: list[Flag]) -> str:
    return _csv(["id", "rule", "severity", "source", "row", "subject", "message"],
                [[f.id, f.rule, f.severity, f.source, f.row, f.subject, f.message]
                 for f in flags])


def events_csv(an: Analysis) -> str:
    """One row per event read, with its status: counted, present on admission or left out."""
    counted = {e.row for e in an.counted}
    poa = {e.row for e in an.poa_excluded}
    rows = []
    for e in an.events_all:
        status = "counted" if e.row in counted else "present on admission" if e.row in poa \
            else "left out"
        rows.append([e.row, e.event_id, e.unit, e.where, iso(e.day), e.etype or e.raw_type,
                     "yes" if e.poa else "no", e.patient, status,
                     an.left_out.get(e.row, "")])
    return _csv(["row", "event_id", "unit", "counted_unit", "date", "event_type", "poa",
                 "patient_key", "status", "left_out_rule"], rows)

