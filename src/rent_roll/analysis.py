"""Run everything on loaded inputs: accounts, review rules, measures and the story."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from rent_roll.checks import active_on, link_leases, review
from rent_roll.ledger import Account, build_accounts
from rent_roll.measures import (
    ALL,
    aging,
    burnoff,
    days_vacant,
    ladder,
    loss_to_lease,
    monthly,
    renewals,
    snapshot,
    window,
)
from rent_roll.model import Finding, Inputs
from rent_roll.policy import Policy
from rent_roll.rules import RULES
from rent_roll.story import find_story


@dataclass
class Analysis:
    inputs: Inputs
    policy: Policy
    accounts: dict[str, Account]
    findings: list[Finding]
    months: list[str]
    monthly: dict[str, list[dict[str, Any]]]
    snapshot: list[dict[str, Any]]
    ltl_units: list[dict[str, Any]]
    ltl_plans: list[dict[str, Any]]
    aging: list[dict[str, Any]]
    ladder: dict[str, Any]
    renewals: dict[str, Any]
    vacancy: dict[str, Any]
    burnoff: dict[str, Any]
    story: dict[str, Any] | None
    totals: dict[str, Any]

    @property
    def issues(self) -> list[Finding]:
        return sorted(self.inputs.issues, key=lambda f: (f.file, f.line, f.rule))


def rule_counts(an: Analysis) -> dict[str, int]:
    c = Counter(f.rule for f in an.inputs.issues) + Counter(f.rule for f in an.findings)
    return {r: c.get(r, 0) for r in RULES}


def analyze(inp: Inputs, pol: Policy) -> Analysis:
    link_leases(inp.leases)
    accounts = build_accounts(inp.entries, [x.lease for x in inp.leases], inp.as_of)
    findings = review(inp, accounts, pol)
    mon = monthly(inp, accounts, pol)
    snap = snapshot(inp)
    units, plans = loss_to_lease(inp, pol)
    ag = aging(inp, accounts, pol)
    lad = ladder(inp, pol)
    ren = renewals(inp, pol)
    vac = days_vacant(inp, pol)
    burn = burnoff(inp, pol)
    story = find_story(mon, lad, ren, pol)
    n_buckets = len(pol.aging_buckets) + 1
    all_snap = next(s for s in snap if s["property"] == ALL)
    win = mon[ALL]
    totals: dict[str, Any] = {
        "as_of": inp.as_of.isoformat(), "properties": len(snap) - 1,
        "units": all_snap["units"], "rentable": all_snap["rentable"],
        "non_revenue": all_snap["non_revenue"], "occupied": all_snap["occupied"],
        "physical_pct": all_snap["physical_pct"],
        "leases": len(inp.leases),
        "active_leases": sum(1 for x in inp.leases if active_on(x, inp.as_of)),
        "entries": len(inp.entries),
        "data_issues": len(inp.issues), "review_findings": len(findings),
        "leases_with_findings": len({f.lease for f in findings if f.lease}),
        "units_with_findings": len({f.unit for f in findings if f.unit}),
        "dropped_entries": inp.dropped_entries, "dropped_roll": inp.dropped_roll,
        "window_gpr": sum(r["gpr"] for r in win),
        "window_collected": sum(r["collected"] for r in win),
        "economic_pct_last": win[-1]["economic_pct"],
        "physical_pct_last": win[-1]["physical_pct"],
        "open": sum(r["open"] for r in ag), "past_due": sum(r["past_due"] for r in ag),
        "credit": sum(r["credit"] for r in ag),
        "credit_current": sum(r["credit"] for r in ag if r["status"] == "current"),
        "credit_former": sum(r["credit"] for r in ag if r["status"] == "former"),
        "buckets": [sum(r["buckets"][i] for r in ag) for i in range(n_buckets)],
        "leases_open": sum(1 for r in ag if r["open"]),
        "leases_past_due": sum(1 for r in ag if r["past_due"]),
        "former_open": sum(r["open"] for r in ag if r["status"] == "former"),
        "ltl": sum(u["ltl"] for u in units), "market_occupied": sum(u["market"] for u in units),
        "below_market_units": sum(u["below_market"] for u in units),
        "concession_running": burn["now"],
    }
    return Analysis(inp, pol, accounts, findings, window(inp.as_of, pol), mon, snap, units,
                    plans, ag, lad, ren, vac, burn, story, totals)
