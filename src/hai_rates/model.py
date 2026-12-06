"""Plain data types and constants shared across hai_rates."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

# Event type keys, in report order. C. diff and MRSA are counted per patient day.
EVENT_TYPES = ("CLABSI", "CAUTI", "VAE", "CDIFF", "MRSA")
EVENT_LABELS = {"CLABSI": "CLABSI", "CAUTI": "CAUTI", "VAE": "VAE", "CDIFF": "C. diff",
                "MRSA": "MRSA bacteremia"}
# Denominator field that carries the exposure for a device-associated event type.
DEVICE_FIELD = {"CLABSI": "central_line_days", "CAUTI": "urinary_catheter_days",
                "VAE": "ventilator_days"}
DEVICE_FIELDS = tuple(DEVICE_FIELD.values())
DEVICE_LABELS = {"central_line_days": "Central line", "urinary_catheter_days": "Urinary catheter",
                 "ventilator_days": "Ventilator"}
DEVICE_SCALE = 1000  # device-associated events are rated per 1,000 device days
PATIENT_SCALE = 10000  # all other rates are per 10,000 patient days
METHODS = ("exact", "mid-p")
CHARTS = ("u", "g", "both")


@dataclass(frozen=True)
class Denom:
    row: int
    unit: str
    month: date | None  # first day of the month
    unit_type: str = ""
    patient_days: float | None = None
    central_line_days: float | None = None
    urinary_catheter_days: float | None = None
    ventilator_days: float | None = None
    bad: tuple[str, ...] = ()  # columns whose value was negative or not a number

    def days(self, field: str) -> float:
        return float(getattr(self, field) or 0.0)


@dataclass(frozen=True)
class Event:
    row: int
    event_id: str
    unit: str
    day: date | None
    etype: str  # a key of EVENT_TYPES, or "" when not recognized
    raw_type: str = ""
    poa: bool = False
    attr_unit: str = ""
    patient: str = ""
    admit: date | None = None
    bad: tuple[str, ...] = ()  # columns whose value could not be read

    @property
    def where(self) -> str:
        """The unit the event counts toward: the attribution unit when given."""
        return self.attr_unit or self.unit


@dataclass(frozen=True)
class Predicted:
    row: int
    unit: str
    etype: str
    rate: float | None  # events per 1,000 device days (device types) or 10,000 patient days
    bad: tuple[str, ...] = ()


@dataclass(frozen=True)
class Policy:
    org_name: str = "Synthetic Community Hospital (fictional)"
    as_of: date | None = None
    repeat_window_days: int = 14
    poa_days: int = 2
    count_poa: bool = False
    baseline_start: date | None = None  # first of a month; None = first month in the data
    baseline_end: date | None = None  # first of a month; None = 12 months from the start
    run_length: int = 8
    trend_length: int = 6
    limit_sigma: float = 3.0
    warn_sigma: float = 2.0
    g_min_events: int = 6
    u_min_events: int = 10
    confidence: float = 0.95
    method: str = "exact"
    min_predicted: float = 1.0
    sir_start: date | None = None
    sir_end: date | None = None


@dataclass(frozen=True)
class Flag:
    id: str
    rule: str
    severity: str
    source: str  # "denominators", "events" or "predicted"
    row: int
    subject: str
    message: str


@dataclass(frozen=True)
class Dataset:
    denoms: list[Denom]
    events: list[Event]
    predicted: list[Predicted]
    policy: Policy


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def first_of_month(d: date) -> date:
    return d.replace(day=1)


def add_months(d: date, n: int) -> date:
    idx = d.year * 12 + (d.month - 1) + n
    return date(idx // 12, idx % 12 + 1, 1)


def quarter_key(d: date) -> str:
    return f"{d.year:04d}Q{(d.month - 1) // 3 + 1}"


def scale_for(etype: str) -> int:
    return DEVICE_SCALE if etype in DEVICE_FIELD else PATIENT_SCALE


def exposure_field(etype: str) -> str:
    return DEVICE_FIELD.get(etype, "patient_days")
