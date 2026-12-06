"""Small formatting helpers."""

from __future__ import annotations

from datetime import date


def num(x: float | None, nd: int = 2) -> str:
    return "-" if x is None else f"{x:,.{nd}f}"


def pct(x: float | None, nd: int = 1) -> str:
    return "-" if x is None else f"{100 * x:.{nd}f}%"


def iso(d: date | None) -> str:
    return "" if d is None else d.isoformat()


def interval(lo: float | None, hi: float | None, nd: int = 2) -> str:
    return "-" if lo is None or hi is None else f"{lo:.{nd}f} to {hi:.{nd}f}"
