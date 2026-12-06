"""Data-quality rules HR001 to HR012. A flag says "review this", not "this is wrong"."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from hai_rates import rates
from hai_rates.model import (
    DEVICE_FIELD,
    DEVICE_FIELDS,
    EVENT_LABELS,
    Dataset,
    Denom,
    Event,
    Flag,
    Predicted,
    first_of_month,
    month_key,
)

RULES = {
    "HR001": ("Event has no matching unit and month denominator", "error"),
    "HR002": ("Device days exceed patient days", "error"),
    "HR003": ("Device event in a month with 0 device days", "error"),
    "HR004": ("Duplicate event id", "warning"),
    "HR005": ("Repeat infection inside the repeat window", "warning"),
    "HR006": ("Event in the POA window counted as hospital-onset", "warning"),
    "HR007": ("Event date missing or unreadable", "error"),
    "HR008": ("Event date after the as-of date", "error"),
    "HR009": ("Denominator negative or not a number", "error"),
    "HR010": ("SIR predicted count under the minimum, do not interpret", "warning"),
    "HR011": ("Value could not be read", "error"),
    "HR012": ("Duplicate unit and month denominator row", "warning"),
}
# The row (an event, a denominator row or a predicted row) is left out when the rule fires.
LEFT_OUT_RULES = frozenset({"HR001", "HR003", "HR004", "HR005", "HR007", "HR008", "HR009",
                            "HR011", "HR012"})


@dataclass(frozen=True)
class Checked:
    flags: list[Flag]
    denoms: list[Denom]  # usable denominator rows
    counted: list[Event]  # hospital-onset events that count toward rates
    poa_excluded: list[Event]  # present on admission, kept out of the numerators
    left_out: dict[int, str]  # event row -> rule that left it out
    predicted: list[Predicted]  # usable predicted rows


def check(ds: Dataset, as_of: date) -> Checked:
    pol = ds.policy
    raw: list[tuple[str, str, int, str, str]] = []

    def add(rule: str, source: str, row: int, subject: str, msg: str) -> None:
        raw.append((rule, source, row, subject, msg))

    valid: dict[tuple[str, date], Denom] = {}
    unusable: dict[tuple[str, date], int] = {}
    for d in ds.denoms:
        label = f"{d.unit} {month_key(d.month)}" if d.month else d.unit
        if "month" in d.bad:
            add("HR011", "denominators", d.row, label, "could not read: month")
        bad_days = [c for c in d.bad if c != "month"]
        if bad_days:
            add("HR009", "denominators", d.row, label,
                "negative or not a number: " + ", ".join(bad_days) + "; row left out")
        if d.bad:
            if d.month is not None:
                unusable.setdefault((d.unit, d.month), d.row)
            continue
        assert d.month is not None
        key = (d.unit, d.month)
        if key in valid:
            add("HR012", "denominators", d.row, label,
                f"{label} already has a row on line {valid[key].row}; this row is left out")
            continue
        valid[key] = d
        over = [f for f in DEVICE_FIELDS if d.days(f) > d.days("patient_days")]
        if over:
            add("HR002", "denominators", d.row, label,
                ", ".join(f"{f} {d.days(f):,.0f}" for f in over)
                + f" over patient_days {d.days('patient_days'):,.0f}")

    left_out: dict[int, str] = {}
    seen: dict[str, int] = {}
    survivors: list[Event] = []
    poa_excluded: list[Event] = []
    for e in ds.events:
        first_row = seen.setdefault(e.event_id, e.row)
        other_bad = [c for c in e.bad if c != "date"]
        if other_bad:
            add("HR011", "events", e.row, e.event_id, "could not read: " + ", ".join(other_bad))
            left_out[e.row] = "HR011"
        if e.day is None:
            add("HR007", "events", e.row, e.event_id, "date is missing or could not be read")
            left_out.setdefault(e.row, "HR007")
        if e.row in left_out:
            continue
        assert e.day is not None
        if e.day > as_of:
            add("HR008", "events", e.row, e.event_id,
                f"date {e.day} is after the as-of date {as_of}; this event is left out")
            left_out[e.row] = "HR008"
            continue
        if first_row != e.row:
            add("HR004", "events", e.row, e.event_id,
                f"event id already used on line {first_row}; this row is left out")
            left_out[e.row] = "HR004"
            continue
        if e.poa and not pol.count_poa:
            poa_excluded.append(e)
            continue
        key = (e.where, first_of_month(e.day))
        if key not in valid:
            why = (f"line {unusable[key]} for that unit and month is unusable"
                   if key in unusable else "no row for that unit and month")
            add("HR001", "events", e.row, e.event_id,
                f"{EVENT_LABELS[e.etype]} on {e.day} in {e.where}: {why}; event left out")
            left_out[e.row] = "HR001"
            continue
        field = DEVICE_FIELD.get(e.etype)
        if field and valid[key].days(field) == 0:
            add("HR003", "events", e.row, e.event_id,
                f"{EVENT_LABELS[e.etype]} in {e.where} {month_key(key[1])} but {field} is 0; "
                "event left out")
            left_out[e.row] = "HR003"
            continue
        survivors.append(e)

    groups: dict[tuple[str, str], list[Event]] = defaultdict(list)
    for e in survivors:
        if e.patient:
            groups[(e.patient, e.etype)].append(e)
    repeats: set[int] = set()
    for items in groups.values():
        items.sort(key=lambda x: (x.day, x.row))
        anchor = items[0]
        for e in items[1:]:
            assert e.day is not None and anchor.day is not None
            gap = (e.day - anchor.day).days
            if gap < pol.repeat_window_days:
                add("HR005", "events", e.row, e.event_id,
                    f"{EVENT_LABELS[e.etype]} for the same patient {gap} days after "
                    f"{anchor.event_id} (window {pol.repeat_window_days} days); event left out")
                repeats.add(e.row)
                left_out[e.row] = "HR005"
            else:
                anchor = e
    counted = [e for e in survivors if e.row not in repeats]
    for e in counted:
        assert e.day is not None
        if e.poa:
            add("HR006", "events", e.row, e.event_id,
                "flagged present on admission but counted because count_poa is true")
        elif e.admit is not None and (e.day - e.admit).days < pol.poa_days:
            add("HR006", "events", e.row, e.event_id,
                f"event is {(e.day - e.admit).days} days after admission (POA window is "
                f"under {pol.poa_days} days) but is counted as hospital-onset")

    preds: list[Predicted] = []
    for p in ds.predicted:
        if p.bad:
            add("HR011", "predicted", p.row, f"{p.unit} {p.etype or '?'}",
                "could not read: " + ", ".join(p.bad))
    preds = rates.valid_predicted(ds.predicted)
    ix = rates.Index(valid.values(), counted)
    for r in rates.sir_table(ix, preds, pol):
        if r.key == rates.ALL_UNITS or r.reliable:
            continue
        row = next(p.row for p in preds if p.unit == r.key and p.etype == r.etype)
        add("HR010", "predicted", row, f"{r.key} {EVENT_LABELS[r.etype]}",
            f"predicted count {r.predicted:.2f} is under {pol.min_predicted:g}; "
            "the SIR is unstable, do not interpret")

    order = {r: i for i, r in enumerate(RULES)}
    raw.sort(key=lambda t: (order[t[0]], t[1], t[2], t[3]))
    counts: dict[str, int] = defaultdict(int)
    flags = []
    for rule, source, row, subject, msg in raw:
        counts[rule] += 1
        flags.append(Flag(f"{rule}-{counts[rule]:03d}", rule, RULES[rule][1], source, row,
                          subject, msg))
    return Checked(flags, list(valid.values()), counted, poa_excluded, left_out, preds)
