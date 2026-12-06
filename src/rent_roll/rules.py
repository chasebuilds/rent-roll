"""Rule ids: data-quality errors DQ001 and up, review findings RR001 and up.

A data-quality error means a row cannot be read or trusted, so it leaves the analysis. A review
finding is a difference worth a second look on rows that were read fine; those rows stay in
every measure. A finding describes records, never a tenant.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    id: str
    severity: str  # "error" (data quality) or "review"
    title: str


_ALL = (
    Rule("DQ001", "error", "Unreadable date"),
    Rule("DQ002", "error", "Unknown unit"),
    Rule("DQ003", "error", "Unknown lease"),
    Rule("DQ004", "error", "Unreadable value"),
    Rule("DQ005", "error", "Duplicate id"),
    Rule("DQ006", "error", "NSF reversal of an unknown payment"),
    Rule("RR001", "review", "Rent roll rent differs from lease rent"),
    Rule("RR002", "review", "Rent roll balance differs from ledger balance"),
    Rule("RR003", "review", "Rent roll occupancy disagrees with the leases"),
    Rule("RR004", "review", "Overlapping leases on one unit"),
    Rule("RR005", "review", "Lease past its end without a month-to-month flag"),
    Rule("RR006", "review", "Late fee inside the grace period or above the cap"),
    Rule("RR007", "review", "Rent charge missing for an occupied month"),
    Rule("RR008", "review", "Deposit held differs from the lease deposit"),
    Rule("RR009", "review", "Payment after move-out that leaves the lease in credit"),
    Rule("RR010", "review", "Concession larger than policy"),
)
RULES: dict[str, Rule] = {r.id: r for r in _ALL}
DATA_RULES = tuple(r.id for r in _ALL if r.severity == "error")
REVIEW_RULES = tuple(r.id for r in _ALL if r.severity == "review")
