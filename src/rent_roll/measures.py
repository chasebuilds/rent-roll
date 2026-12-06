"""Occupancy, economic occupancy and its parts, loss to lease, aging, expirations, renewals,
days vacant and the concession burn-off schedule.

Every money figure is whole cents. Economic occupancy for a month splits gross potential rent
(GPR, every unit at market rent for every day) into six parts that add back to it exactly:

    GPR = vacancy loss + non-revenue units + loss to lease + concessions
          + uncollected (bad debt / credit loss) + rent collected

A day of a unit is non-revenue when the unit is down or a model unit, occupied when a lease
covers it, and vacant otherwise. Each part is the unit's market rent times its days of that
kind over the days in the month, rounded half up on the cent, and occupied market rent is what
remains. Loss to lease is occupied market rent less the rent charged in the month (so it also
carries proration and any missing charge). Concessions, uncollected and collected split the
month's rent charges by how the ledger method in ledger.py settled them by the as-of date.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from rent_roll.checks import active_on, span_end
from rent_roll.ledger import Account
from rent_roll.model import Inputs, Lease, Unit
from rent_roll.policy import Policy
from rent_roll.values import (
    add_months,
    days_in,
    month_key,
    month_start,
    pct,
    share,
)

ALL = "All properties"
PARTS = ("vacancy", "nonrev", "ltl", "concessions", "uncollected", "collected")


def window(as_of: date, pol: Policy) -> list[str]:
    last = month_key(as_of)
    return [add_months(last, k - pol.window_months + 1) for k in range(pol.window_months)]


def properties(inp: Inputs) -> list[str]:
    return sorted({u.property for u in inp.units.values()})


def _blank(month: str) -> dict[str, Any]:
    return {"month": month, "gpr": 0, **{k: 0 for k in PARTS}, "charged": 0, "unit_days": 0,
            "rentable_days": 0, "occupied_days": 0}


def _finish(r: dict[str, Any]) -> dict[str, Any]:
    r["physical_pct"] = pct(r["occupied_days"], r["rentable_days"])
    r["economic_pct"] = pct(r["collected"], r["gpr"])
    for k in PARTS:
        r[f"{k}_pct"] = pct(r[k], r["gpr"])
    return r


def monthly(inp: Inputs, accounts: dict[str, Account], pol: Policy
            ) -> dict[str, list[dict[str, Any]]]:
    months = window(inp.as_of, pol)
    by_unit: dict[str, list[Lease]] = {}
    for x in inp.leases:
        by_unit.setdefault(x.unit, []).append(x)
    lease_unit = {x.lease: x.unit for x in inp.leases}
    rent: dict[tuple[str, str], list[int]] = {}
    for lid, acc in accounts.items():
        for c in acc.charges:
            if c.is_rent and c.month in months:
                k = (lease_unit[lid], c.month)
                v = rent.setdefault(k, [0, 0, 0, 0])
                v[0] += c.entry.amount
                v[1] += c.credited
                v[2] += c.open
                v[3] += c.paid
    out: dict[str, list[dict[str, Any]]] = {}
    for p in [*properties(inp), ALL]:
        out[p] = [_blank(m) for m in months]
    for u in inp.units.values():
        spans = [(x.move_in, span_end(x, inp.as_of)) for x in by_unit.get(u.unit, [])]
        for i, m in enumerate(months):
            start = month_start(m)
            n = min(days_in(m), (inp.as_of - start).days + 1)
            occ = nonrev = 0
            for k in range(n):
                d = start + timedelta(days=k)
                if u.non_revenue(d):
                    nonrev += 1
                elif any(a <= d < b for a, b in spans):
                    occ += 1
            dim = days_in(m)
            gpr = share(u.market_rent, n, dim)
            vac = share(u.market_rent, n - occ - nonrev, dim)
            nr = share(u.market_rent, nonrev, dim)
            charged, credited, unpaid, paid = rent.get((u.unit, m), [0, 0, 0, 0])
            for p in (u.property, ALL):
                r = out[p][i]
                r["gpr"] += gpr
                r["vacancy"] += vac
                r["nonrev"] += nr
                r["ltl"] += gpr - vac - nr - charged
                r["charged"] += charged
                r["concessions"] += credited
                r["uncollected"] += unpaid
                r["collected"] += paid
                r["unit_days"] += n
                r["rentable_days"] += n - nonrev
                r["occupied_days"] += occ
    for rows in out.values():
        for r in rows:
            _finish(r)
    return out


def current_lease(inp: Inputs, unit: str) -> Lease | None:
    xs = [x for x in inp.leases if x.unit == unit and active_on(x, inp.as_of)]
    return max(xs, key=lambda x: (x.move_in, x.line)) if xs else None


def rentable_on(u: Unit, d: date) -> bool:
    return not u.non_revenue(d)


def snapshot(inp: Inputs) -> list[dict[str, Any]]:
    """Physical occupancy on the as-of date, by property and in all."""
    rows = []
    for p in [*properties(inp), ALL]:
        us = [u for u in inp.units.values() if p in (ALL, u.property)]
        rentable = [u for u in us if rentable_on(u, inp.as_of)]
        occ = [u for u in rentable if current_lease(inp, u.unit)]
        rows.append({"property": p, "units": len(us), "non_revenue": len(us) - len(rentable),
                     "rentable": len(rentable), "occupied": len(occ),
                     "vacant": len(rentable) - len(occ),
                     "physical_pct": pct(len(occ), len(rentable))})
    return rows


def loss_to_lease(inp: Inputs, pol: Policy) -> tuple[list[dict[str, Any]],
                                                      list[dict[str, Any]]]:
    """By occupied unit at the as-of date, then by property and floor plan."""
    units = []
    for u in sorted(inp.units.values(), key=lambda u: u.unit):
        x = current_lease(inp, u.unit)
        if not x or not rentable_on(u, inp.as_of):
            continue
        gap = u.market_rent - x.rent
        units.append({"unit": u.unit, "property": u.property, "floor_plan": u.floor_plan,
                      "lease": x.lease, "market": u.market_rent, "rent": x.rent, "ltl": gap,
                      "ltl_pct": pct(gap, u.market_rent),
                      "below_market": x.rent * 100 < u.market_rent * (100 - pol.below_market_pct)})
    plans: dict[tuple[str, str], dict[str, Any]] = {}
    for r in units:
        k = (r["property"], r["floor_plan"])
        g = plans.setdefault(k, {"property": k[0], "floor_plan": k[1], "units": 0, "market": 0,
                                 "rent": 0, "ltl": 0, "below_market": 0})
        g["units"] += 1
        g["market"] += r["market"]
        g["rent"] += r["rent"]
        g["ltl"] += r["ltl"]
        g["below_market"] += r["below_market"]
    out = []
    for g in sorted(plans.values(), key=lambda g: (g["property"], g["floor_plan"])):
        g["ltl_pct"] = pct(g["ltl"], g["market"])
        out.append(g)
    return units, out


def aging(inp: Inputs, accounts: dict[str, Account], pol: Policy) -> list[dict[str, Any]]:
    """Every lease with an open charge or a credit balance at the as-of date."""
    by_id = {x.lease: x for x in inp.leases}
    rows = []
    for lid in sorted(accounts):
        acc, x = accounts[lid], by_id[lid]
        credit = acc.unapplied_cash + acc.unapplied_credit
        if not acc.open and not credit:
            continue
        rows.append({"lease": lid, "unit": x.unit, "property": inp.units[x.unit].property,
                     "tenant": x.tenant,
                     "status": "current" if active_on(x, inp.as_of) else "former",
                     "balance": acc.balance, "open": acc.open,
                     "past_due": acc.past_due(inp.as_of, pol),
                     "buckets": acc.aging(inp.as_of, pol), "credit": credit})
    rows.sort(key=lambda r: (-r["open"], r["lease"]))
    return rows


def ladder(inp: Inputs, pol: Policy) -> dict[str, Any]:
    first = add_months(month_key(inp.as_of), 1)
    months = [add_months(first, k) for k in range(pol.ladder_months)]
    rows = []
    warnings = []
    for p in [*properties(inp), ALL]:
        rentable = sum(1 for u in inp.units.values()
                       if p in (ALL, u.property) and rentable_on(u, inp.as_of))
        act = [x for x in inp.leases if active_on(x, inp.as_of)
               and p in (ALL, inp.units[x.unit].property)]
        counts = {m: 0 for m in months}
        later = past = renewed = 0
        for x in act:
            m = month_key(x.end)
            if x.renewed_by:
                renewed += 1  # its renewal is signed and starts after the as-of date
            elif x.end <= inp.as_of:
                past += 1
            elif m in counts:
                counts[m] += 1
            else:
                later += 1
        cells = []
        for m in months:
            share_pct = pct(counts[m], rentable)
            warn = p != ALL and share_pct > pol.expiration_max_pct
            cells.append({"month": m, "leases": counts[m], "pct": share_pct, "warn": warn})
            if warn:
                warnings.append({"property": p, "month": m, "leases": counts[m],
                                 "rentable": rentable, "pct": share_pct})
        rows.append({"property": p, "rentable": rentable, "active": len(act),
                     "past_end": past, "later": later, "renewed": renewed, "months": cells})
    return {"months": months, "rows": rows, "warnings": warnings}


def renewals(inp: Inputs, pol: Policy) -> dict[str, Any]:
    """Outcome of every lease whose term ended in the window, and each renewal's rent."""
    months = window(inp.as_of, pol)
    by_id = {x.lease: x for x in inp.leases}
    table: dict[tuple[str, str], dict[str, int]] = {}
    for p in [*properties(inp), ALL]:
        for m in months:
            table[(p, m)] = {"ended": 0, "renewed": 0, "moved_out": 0, "month_to_month": 0,
                             "past_end": 0}
    for x in inp.leases:
        m = month_key(x.end)
        if m not in months or x.end > inp.as_of:
            continue
        if x.renewed_by:
            k = "renewed"
        elif x.move_out:
            k = "moved_out"
        elif x.month_to_month:
            k = "month_to_month"
        else:
            k = "past_end"
        for p in (inp.units[x.unit].property, ALL):
            table[(p, m)]["ended"] += 1
            table[(p, m)][k] += 1
    signed = []
    for x in sorted(inp.leases, key=lambda x: (x.start, x.lease)):
        old = by_id.get(x.renewal_of)
        if not old or month_key(x.start) not in months:
            continue
        u = inp.units[x.unit]
        signed.append({"lease": x.lease, "prior": old.lease, "unit": x.unit,
                       "property": u.property, "start": x.start.isoformat(),
                       "month": month_key(x.start), "old_rent": old.rent, "rent": x.rent,
                       "change_pct": pct(x.rent - old.rent, old.rent),
                       "market": u.market_rent, "vs_market_pct": pct(x.rent - u.market_rent,
                                                                     u.market_rent),
                       "below_market": x.rent * 100 < u.market_rent * (100 - pol.below_market_pct),
                       "concession": x.concession_value})
    return {"months": months, "table": table, "signed": signed}


def days_vacant(inp: Inputs, pol: Policy) -> dict[str, Any]:
    """Turns whose next move-in falls in the window: days from move-out to the next move-in,
    less any days the unit was down or a model. The figure holds make-ready and marketing
    together; the files do not say where one ends."""
    months = window(inp.as_of, pol)
    lo = month_start(months[0])
    by_unit: dict[str, list[Lease]] = {}
    for x in inp.leases:
        by_unit.setdefault(x.unit, []).append(x)
    turns, overlaps = [], 0
    for unit, xs in sorted(by_unit.items()):
        xs.sort(key=lambda x: (x.move_in, x.line))
        u = inp.units[unit]
        for prev, b in zip(xs, xs[1:], strict=False):
            if b.renewal_of or not (lo <= b.move_in <= inp.as_of) or prev.move_out is None:
                continue
            gap = (b.move_in - prev.move_out).days
            if gap < 0:
                overlaps += 1
                continue
            down = sum(1 for k in range(gap) if u.non_revenue(prev.move_out + timedelta(days=k)))
            turns.append({"unit": unit, "property": u.property, "moved_out": prev.lease,
                          "moved_in": b.lease, "move_out": prev.move_out.isoformat(),
                          "move_in": b.move_in.isoformat(), "days": gap - down,
                          "down_days": down})
    by_prop = []
    for p in [*properties(inp), ALL]:
        ds = [t["days"] for t in turns if p in (ALL, t["property"])]
        by_prop.append({"property": p, "turns": len(ds),
                        "avg_days": round(sum(ds) / len(ds), 1) if ds else None,
                        "max_days": max(ds) if ds else None})
    return {"turns": turns, "by_property": by_prop, "overlaps": overlaps}


def burnoff(inp: Inputs, pol: Policy) -> dict[str, Any]:
    """Recurring concessions on leases active at the as-of date. A recurring concession is
    credited on the lease's first concession_months rent charges, counted from the move-in
    month; it burns off in the month after the last one."""
    first = add_months(month_key(inp.as_of), 1)
    months = [add_months(first, k) for k in range(pol.ladder_months)]
    rows = {m: {"month": m, "running": 0, "leases": 0, "burning_off": 0, "burn_dollars": 0}
            for m in months}
    leases = []
    for x in inp.leases:
        if x.concession_type != "recurring" or not active_on(x, inp.as_of):
            continue
        m0 = month_key(x.move_in)
        off = add_months(m0, x.concession_months)
        if off <= month_key(inp.as_of):
            continue
        leases.append({"lease": x.lease, "unit": x.unit,
                       "property": inp.units[x.unit].property, "amount": x.concession_amount,
                       "from": m0, "burns_off": off})
        for m in months:
            if m < off:
                rows[m]["running"] += x.concession_amount
                rows[m]["leases"] += 1
            elif m == off:
                rows[m]["burning_off"] += 1
                rows[m]["burn_dollars"] += x.concession_amount
    leases.sort(key=lambda r: (r["burns_off"], r["lease"]))
    return {"months": [rows[m] for m in months], "leases": leases,
            "now": sum(r["amount"] for r in leases)}


def month_label(m: str) -> str:
    return month_start(m).strftime("%b %Y")
