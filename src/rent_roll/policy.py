"""The local policy: grace days, late fee cap, aging buckets, tolerances and the story finder.

Every number here is an example a made-up property manager might choose. None comes from a
statute or a standard, and a record outside one of them is a finding to review, not a
conclusion. This is not legal or accounting advice.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rent_roll.values import ValueParseError, parse_cents

POLICY_TOML = """\
# rent-roll policy. These are LOCAL POLICY EXAMPLES for Synthetic Property Co. (fictional).
# Every number is a choice a property manager might make, not a statute or a standard, and
# not legal or accounting advice. Check your own leases and local rules, then edit these.

[policy]
name = "Example rent roll review policy"
# Rent is due on the 1st. A late fee posted on or before day grace_days of the month is inside
# the grace period (RR006); from day 1 + grace_days the rent is past due.
grace_days = 5
# A late fee may not exceed the smaller of late_fee_cap dollars and late_fee_cap_pct percent of
# the lease's monthly rent (RR006).
late_fee_cap = "75.00"
late_fee_cap_pct = 10
# Upper edges, in days since the charge date, of the aging buckets for past due balances.
# [30, 60, 90] gives 0-30, 31-60, 61-90 and over 90.
aging_buckets = [30, 60, 90]
# Rent roll rent and balance may differ from the lease and the ledger by this much (RR001,
# RR002); deposit held may differ from the lease deposit by this much (RR008).
tolerance = "1.00"
# A concession worth more than this many months of the lease's rent (RR010).
concession_max_months = 1.0
# A lease rent more than this percent under market rent is "below market".
below_market_pct = 5
# Expiration ladder: this many months after the as-of date, and a warning when one month holds
# more than expiration_max_pct percent of a property's rentable units.
ladder_months = 12
expiration_max_pct = 20
# Months of history for the occupancy measures, ending with the as-of month.
window_months = 12
# Story finder: a property whose economic occupancy fell by at least story_min_drop_pts
# percentage points (first three months of the window against the last three) while its
# physical occupancy stayed at or above story_min_physical_pct in every month.
story_min_drop_pts = 4
story_min_physical_pct = 90
"""


class PolicyError(ValueError):
    """The policy file is unreadable or inconsistent."""


@dataclass(frozen=True)
class Policy:
    name: str
    grace_days: int
    late_fee_cap: int  # cents
    late_fee_cap_pct: float
    aging_buckets: tuple[int, ...]
    tolerance: int  # cents
    concession_max_months: float
    below_market_pct: float
    ladder_months: int
    expiration_max_pct: float
    window_months: int
    story_min_drop_pts: float
    story_min_physical_pct: float

    def bucket_names(self) -> list[str]:
        names, lo = [], 0
        for hi in self.aging_buckets:
            names.append(f"{lo}-{hi}")
            lo = hi + 1
        return names + [f"over {self.aging_buckets[-1]}"]

    def bucket_of(self, age_days: int) -> int:
        for i, hi in enumerate(self.aging_buckets):
            if age_days <= hi:
                return i
        return len(self.aging_buckets)


def _num(t: dict[str, Any], key: str, default: float, lo: float = 0.0,
         hi: float | None = None) -> float:
    v = t.get(key, default)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < lo or (
            hi is not None and v > hi):
        top = f" and at most {hi:g}" if hi is not None else ""
        raise PolicyError(f"policy.{key} must be a number of at least {lo:g}{top}")
    return float(v)


def _int(t: dict[str, Any], key: str, default: int, lo: int = 1) -> int:
    v = t.get(key, default)
    if isinstance(v, bool) or not isinstance(v, int) or v < lo:
        raise PolicyError(f"policy.{key} must be a whole number of at least {lo}")
    return v


def _cents(t: dict[str, Any], key: str, default: str) -> int:
    v = t.get(key, default)
    if isinstance(v, bool) or not isinstance(v, (str, int)):
        raise PolicyError(f"policy.{key} must be an amount written as text, such as \"1.00\"")
    try:
        c = parse_cents(str(v))
    except ValueParseError as e:
        raise PolicyError(f"policy.{key}: {e}") from e
    if c < 0:
        raise PolicyError(f"policy.{key} cannot be negative")
    return c


def parse_policy(data: dict[str, Any]) -> Policy:
    pol = data.get("policy", {})
    if not isinstance(pol, dict):
        raise PolicyError("[policy] must be a table")
    buckets = pol.get("aging_buckets", [30, 60, 90])
    if (not isinstance(buckets, list) or not buckets
            or not all(isinstance(b, int) and not isinstance(b, bool) and b > 0
                       for b in buckets)):
        raise PolicyError("policy.aging_buckets must be a list of positive whole days")
    if any(b <= a for a, b in zip(buckets, buckets[1:], strict=False)):
        raise PolicyError("policy.aging_buckets must rise")
    return Policy(
        name=str(pol.get("name", "local policy")),
        grace_days=_int(pol, "grace_days", 5, 0),
        late_fee_cap=_cents(pol, "late_fee_cap", "75.00"),
        late_fee_cap_pct=_num(pol, "late_fee_cap_pct", 10, 0, 100),
        aging_buckets=tuple(buckets),
        tolerance=_cents(pol, "tolerance", "1.00"),
        concession_max_months=_num(pol, "concession_max_months", 1.0),
        below_market_pct=_num(pol, "below_market_pct", 5, 0, 100),
        ladder_months=_int(pol, "ladder_months", 12),
        expiration_max_pct=_num(pol, "expiration_max_pct", 20, 0.1, 100),
        window_months=_int(pol, "window_months", 12, 6),
        story_min_drop_pts=_num(pol, "story_min_drop_pts", 4, 0.1, 100),
        story_min_physical_pct=_num(pol, "story_min_physical_pct", 90, 0, 100))


def load_policy_text(text: str) -> Policy:
    try:
        return parse_policy(tomllib.loads(text))
    except tomllib.TOMLDecodeError as e:
        raise PolicyError(f"policy is not valid TOML: {e}") from e


def load_policy(path: str | Path | None) -> Policy:
    if path is None:
        return default_policy()
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise PolicyError(f"cannot read policy {path}: {e}") from e
    return load_policy_text(text)


def default_policy() -> Policy:
    return load_policy_text(POLICY_TOML)
