"""Records read from the four input files, and a finding."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

UNIT_COLUMNS = ("unit", "property", "floor_plan", "bedrooms", "sqft", "market_rent", "status",
                "status_from", "status_to")
LEASE_COLUMNS = ("lease", "unit", "tenant", "start", "end", "rent", "deposit",
                 "concession_type", "concession_amount", "concession_months", "month_to_month",
                 "move_in", "move_out", "notice_date", "renewal_of")
LEDGER_COLUMNS = ("entry", "date", "lease", "type", "code", "amount", "ref")
ROLL_COLUMNS = ("as_of", "unit", "status", "lease", "tenant", "rent", "deposit", "balance",
                "lease_end")

UNIT_STATUSES = ("rentable", "down", "model")
ENTRY_TYPES = ("charge", "payment", "credit", "nsf", "late_fee")
CODES = ("rent", "fee", "deposit")
CONCESSION_TYPES = ("none", "upfront", "recurring")
ROLL_STATUSES = ("occupied", "vacant", "down", "model")


@dataclass(frozen=True)
class Unit:
    unit: str
    property: str
    floor_plan: str
    bedrooms: int
    sqft: int
    market_rent: int  # cents a month
    status: str = "rentable"  # down or model during [status_from, status_to]
    status_from: date | None = None
    status_to: date | None = None  # inclusive; None means still in that status

    def non_revenue(self, d: date) -> bool:
        """True on a day the unit is down or a model unit, so it is not rentable."""
        if self.status == "rentable" or self.status_from is None:
            return False
        return self.status_from <= d and (self.status_to is None or d <= self.status_to)


@dataclass
class Lease:
    line: int
    lease: str
    unit: str
    tenant: str
    start: date
    end: date
    rent: int
    deposit: int
    concession_type: str
    concession_amount: int
    concession_months: int
    month_to_month: bool
    move_in: date
    move_out: date | None
    notice_date: date | None
    renewal_of: str
    occ_end: date | None = None  # first day not occupied; set by the analysis
    renewed_by: str = ""

    @property
    def concession_value(self) -> int:
        if self.concession_type == "recurring":
            return self.concession_amount * self.concession_months
        return self.concession_amount if self.concession_type == "upfront" else 0


@dataclass(frozen=True)
class Entry:
    line: int
    entry: str
    day: date
    lease: str
    type: str
    code: str
    amount: int  # cents, always positive; the type gives the direction
    ref: str = ""

    @property
    def signed(self) -> int:
        """What the entry does to the balance: charges add, payments and credits subtract,
        an NSF reversal adds the payment back."""
        return -self.amount if self.type in ("payment", "credit") else self.amount


@dataclass(frozen=True)
class RollRow:
    line: int
    unit: str
    status: str
    lease: str
    tenant: str
    rent: int | None
    deposit: int | None
    balance: int | None
    lease_end: date | None


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    rule: str
    severity: str
    unit: str
    lease: str
    field: str
    text: str
    dollars: int = 0  # cents at issue, when the rule has a dollar size

    def key(self) -> tuple[str, int, str]:
        return (self.file, self.line, self.rule)


@dataclass
class Inputs:
    units: dict[str, Unit]
    leases: list[Lease]
    entries: list[Entry]
    roll: list[RollRow]
    as_of: date
    issues: list[Finding] = field(default_factory=list)
    dropped_entries: int = 0  # ledger rows of a lease that left the analysis
    dropped_roll: int = 0
