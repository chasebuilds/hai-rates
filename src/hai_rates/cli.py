"""Command line: hai-rates report | flags | rates | sir | spc | events | demo."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

from hai_rates import __version__
from hai_rates.analysis import Analysis, analyze
from hai_rates.demo import SEED, write_demo
from hai_rates.html_report import to_html
from hai_rates.loader import InputError, load_dataset, parse_date_strict, parse_month_strict
from hai_rates.model import CHARTS, METHODS
from hai_rates.quality import RULES
from hai_rates.rates import unit_trend_rows
from hai_rates.reports import (
    chart_dict,
    days_between_csv,
    events_csv,
    flag_dict,
    flags_csv,
    flags_text,
    rates_csv,
    sir_csv,
    sir_dict,
    spc_csv,
    to_json,
    to_text,
    trend_csv,
    utilization_csv,
)


def _write(text: str, out: str | None) -> None:
    if out:
        Path(out).write_bytes(text.encode("utf-8"))
    else:
        sys.stdout.write(text)


def _int_between(value: int | None, name: str, lo: int, hi: int) -> None:
    if value is not None and not lo <= value <= hi:
        raise InputError(f"{name} must be between {lo} and {hi}")


def _analysis(args: argparse.Namespace) -> Analysis:
    ds = load_dataset(args.data_dir, args.policy, args.predicted)
    pol = ds.policy
    kw: dict[str, object] = {}
    _int_between(args.repeat_window, "--repeat-window", 1, 365)
    if args.repeat_window is not None:
        kw["repeat_window_days"] = args.repeat_window
    if args.method:
        kw["method"] = args.method
    if args.confidence is not None:
        if not 0.5 <= args.confidence <= 0.999:
            raise InputError("--confidence must be between 0.5 and 0.999")
        kw["confidence"] = args.confidence
    if args.baseline_start:
        kw["baseline_start"] = parse_month_strict(args.baseline_start, "--baseline-start")
    if args.baseline_end:
        kw["baseline_end"] = parse_month_strict(args.baseline_end, "--baseline-end")
    if args.count_poa:
        kw["count_poa"] = True
    pol = replace(pol, **kw)  # type: ignore[arg-type]
    if pol.baseline_start and pol.baseline_end and pol.baseline_end < pol.baseline_start:
        raise InputError("--baseline-end must not be before --baseline-start")
    as_of = parse_date_strict(args.as_of, "--as-of") if args.as_of else None
    return analyze(replace(ds, policy=pol), as_of or pol.as_of or date.today())


def _charts(an: Analysis, which: str) -> list:
    return [c for c in [*an.u_charts, *an.g_charts] if which == "both" or c.kind == which]


def cmd_report(args: argparse.Namespace) -> int:
    an = _analysis(args)
    text = {
        "json": lambda: to_json(an),
        "csv": lambda: rates_csv(an.unit_rates, "unit"),
        "html": lambda: to_html(an),
        "text": lambda: to_text(an, args.limit or None),
    }[args.format]()
    _write(text, args.out)
    return 0


def cmd_flags(args: argparse.Namespace) -> int:
    an = _analysis(args)
    flags = [f for f in an.flags if not args.rule or f.rule == args.rule.upper()]
    if args.format == "csv":
        text = flags_csv(flags)
    elif args.format == "json":
        text = json.dumps([flag_dict(f) for f in flags], indent=2) + "\n"
    else:
        text = flags_text(flags)
    _write(text, args.out)
    return 0


def cmd_rates(args: argparse.Namespace) -> int:
    an = _analysis(args)
    text = {
        "hospital": lambda: rates_csv(an.hospital, "scope"),
        "unit": lambda: rates_csv(an.unit_rates, "unit"),
        "type": lambda: rates_csv(an.type_rates, "unit_type"),
        "month": lambda: trend_csv(an, "month"),
        "quarter": lambda: trend_csv(an, "quarter"),
        "unit-month": lambda: rates_csv(unit_trend_rows(an.index, an.policy, "month"),
                                        "unit_period"),
        "unit-quarter": lambda: rates_csv(unit_trend_rows(an.index, an.policy, "quarter"),
                                          "unit_period"),
        "utilization": lambda: utilization_csv(an),
    }[args.by]()
    _write(text, args.out)
    return 0


def cmd_sir(args: argparse.Namespace) -> int:
    an = _analysis(args)
    if args.format == "json":
        text = json.dumps([sir_dict(r) for r in an.sir], indent=2) + "\n"
    else:
        text = sir_csv(an)
    _write(text, args.out)
    return 0


def cmd_spc(args: argparse.Namespace) -> int:
    an = _analysis(args)
    if args.gaps:
        _write(days_between_csv(an), args.out)
        return 0
    charts = _charts(an, args.chart)
    if args.format == "json":
        text = json.dumps([chart_dict(c) for c in charts], indent=2) + "\n"
    else:
        keep = {id(c) for c in charts}
        sub = replace(an, u_charts=[c for c in an.u_charts if id(c) in keep],
                      g_charts=[c for c in an.g_charts if id(c) in keep])
        text = spc_csv(sub)
    _write(text, args.out)
    return 0


def cmd_events(args: argparse.Namespace) -> int:
    _write(events_csv(_analysis(args)), args.out)
    return 0


def write_outputs(data_dir: Path, out_dir: Path) -> list[Path]:
    """Analyze data_dir and write every report format into out_dir."""
    ds = load_dataset(data_dir)
    an = analyze(ds, ds.policy.as_of or date.today())
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "report.txt": to_text(an),
        "report.json": to_json(an),
        "unit_rates.csv": rates_csv(an.unit_rates, "unit"),
        "monthly_rates.csv": trend_csv(an, "month"),
        "quarterly_rates.csv": trend_csv(an, "quarter"),
        "utilization.csv": utilization_csv(an),
        "sir.csv": sir_csv(an),
        "spc_points.csv": spc_csv(an),
        "days_between.csv": days_between_csv(an),
        "flags.csv": flags_csv(an.flags),
        "events_out.csv": events_csv(an),
        "report.html": to_html(an),
    }
    paths = []
    for name, text in files.items():
        p = out_dir / name
        p.write_bytes(text.encode("utf-8"))
        paths.append(p)
    return paths


def cmd_demo(args: argparse.Namespace) -> int:
    out = Path(args.out_dir)
    if out.exists() and any(out.iterdir()) and not args.force:
        print(f"error: {out.name} is not empty (use --force to overwrite)", file=sys.stderr)
        return 2
    inputs = write_demo(out, args.seed)
    outputs = write_outputs(out, out / "out")
    print(f"Wrote {len(inputs)} input files and {len(outputs)} reports of synthetic data "
          f"(no real patients). Try: hai-rates report {args.out_dir}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="hai-rates",
        description="Healthcare-associated infection surveillance math, modeled on NHSN-style "
                    "definitions: device-day and patient-day rates, device utilization, SIR "
                    "with exact or mid-p Poisson intervals, u-charts and g-charts with "
                    "special-cause rules, and data-quality flags. Synthetic data only.",
    )
    p.add_argument("--version", action="version", version=f"hai-rates {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def data_args(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("data_dir", help="folder with denominators.csv and events.csv "
                        "(predicted.csv and policy.toml optional)")
        sp.add_argument("--policy", help="policy TOML (default: DATA_DIR/policy.toml)")
        sp.add_argument("--predicted", help="predicted-rate CSV (default: DATA_DIR/predicted.csv)")
        sp.add_argument("--as-of", help="as-of date YYYY-MM-DD; later events are left out "
                        "(default: policy as_of, else today)")
        sp.add_argument("--repeat-window", type=int, help="repeat infection window in days")
        sp.add_argument("--method", choices=METHODS, help="Poisson interval method")
        sp.add_argument("--confidence", type=float, help="interval confidence, 0.5 to 0.999")
        sp.add_argument("--baseline-start", help="first baseline month YYYY-MM")
        sp.add_argument("--baseline-end", help="last baseline month YYYY-MM")
        sp.add_argument("--count-poa", action="store_true",
                        help="count present-on-admission events (they are flagged HR006)")
        sp.add_argument("-o", "--out", help="write to this file instead of stdout")

    r = sub.add_parser("report", help="rates, SIR, control chart signals and flags")
    data_args(r)
    r.add_argument("--format", choices=("text", "json", "csv", "html"), default="text")
    r.add_argument("--limit", type=int, default=12,
                   help="text format: list at most N flags and signals (default 12, 0 = all)")
    r.set_defaults(func=cmd_report)

    f = sub.add_parser("flags", help="data-quality flags only")
    data_args(f)
    f.add_argument("--format", choices=("text", "csv", "json"), default="text")
    f.add_argument("--rule", help=f"only this rule ({', '.join(RULES)})")
    f.set_defaults(func=cmd_flags)

    t = sub.add_parser("rates", help="rate tables as CSV")
    data_args(t)
    t.add_argument("--by", default="unit",
                   choices=("hospital", "unit", "type", "month", "quarter", "unit-month",
                            "unit-quarter", "utilization"))
    t.set_defaults(func=cmd_rates)

    s = sub.add_parser("sir", help="standardized infection ratios")
    data_args(s)
    s.add_argument("--format", choices=("csv", "json"), default="csv")
    s.set_defaults(func=cmd_sir)

    c = sub.add_parser("spc", help="control chart points and special-cause signals")
    data_args(c)
    c.add_argument("--chart", choices=CHARTS, default="both")
    c.add_argument("--format", choices=("csv", "json"), default="csv")
    c.add_argument("--gaps", action="store_true", help="days between events instead of charts")
    c.set_defaults(func=cmd_spc)

    e = sub.add_parser("events", help="one CSV row per event with its status")
    data_args(e)
    e.set_defaults(func=cmd_events)

    d = sub.add_parser("demo", help="write the synthetic dataset and every report")
    d.add_argument("out_dir")
    d.add_argument("--seed", type=int, default=SEED)
    d.add_argument("--force", action="store_true", help="write into a non-empty folder")
    d.set_defaults(func=cmd_demo)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
