"""Review rules RR001 to RR010 on rows that passed the data-quality checks.

Each finding names the file and line it sits on and says what differs. None of them is a
conclusion: a rent roll can lag a renewal by a day, a late fee can be a manual correction, and
every one has a record behind it that a person should read first.
"""

from __future__ import annotations

from datetime import date, timedelta

from rent_roll.ledger import Account, running_balances
from rent_roll.model import Entry, Finding, Inputs, Lease
from rent_roll.policy import Policy
from rent_roll.values import money, month_key, months_between, pct_of


def link_leases(leases: list[Lease]) -> None:
    """Set renewed_by and occ_end, the first day a lease no longer occupies its unit: the
    move-out date, else the start of the lease that renewed it, else open."""
    by_id = {x.lease: x for x in leases}
    for x in leases:
        x.renewed_by = ""
    for x in leases:
        if x.renewal_of in by_id:
            by_id[x.renewal_of].renewed_by = x.lease
    for x in leases:
        if x.move_out:
            x.occ_end = x.move_out
        elif x.renewed_by:
            x.occ_end = by_id[x.renewed_by].move_in
        else:
            x.occ_end = None


def active_on(x: Lease, d: date) -> bool:
    return x.move_in <= d and (x.occ_end is None or d < x.occ_end)


def span_end(x: Lease, as_of: date) -> date:
    """End of occupancy, half open, cut at the day after the as-of date."""
    stop = as_of + timedelta(days=1)
    return min(x.occ_end, stop) if x.occ_end else stop


def _f(file: str, line: int, rule: str, x: Lease | None, field: str, text: str, unit: str = "",
       dollars: int = 0) -> Finding:
    return Finding(file, line, rule, "review", x.unit if x else unit, x.lease if x else "",
                   field, text, abs(dollars))


def check_roll(inp: Inputs, accounts: dict[str, Account], pol: Policy) -> list[Finding]:
    """RR001 rent, RR002 balance, RR003 occupancy."""
    out: list[Finding] = []
    by_id = {x.lease: x for x in inp.leases}
    active = {x.lease for x in inp.leases if active_on(x, inp.as_of)}
    roll_by_unit = {r.unit: r for r in inp.roll}
    for r in inp.roll:
        x = by_id.get(r.lease)
        if x:
            rent = r.rent or 0
            if abs(rent - x.rent) > pol.tolerance:
                out.append(_f("rent_roll.csv", r.line, "RR001", x, "rent",
                              f"rent roll rent {money(rent)} but lease {x.lease} says "
                              f"{money(x.rent)}", dollars=rent - x.rent))
            ledger = accounts[x.lease].balance
            bal = r.balance or 0
            if abs(bal - ledger) > pol.tolerance:
                out.append(_f("rent_roll.csv", r.line, "RR002", x, "balance",
                              f"rent roll balance {money(bal)} but the ledger gives "
                              f"{money(ledger)} at {inp.as_of}", dollars=bal - ledger))
        if r.status == "occupied" and not (x and x.lease in active and x.unit == r.unit):
            why = ("names no lease" if not r.lease else
                   f"names lease {r.lease}, which is not active on this unit at {inp.as_of}")
            out.append(_f("rent_roll.csv", r.line, "RR003", x, "status",
                          f"unit shown occupied but the rent roll {why}", r.unit))
    for x in inp.leases:
        if x.lease not in active:
            continue
        r = roll_by_unit.get(x.unit)
        if r is None or r.status != "occupied":
            shown = f"shows the unit {r.status}" if r else "has no row for the unit"
            out.append(_f("rent_roll.csv" if r else "leases.csv", r.line if r else x.line,
                          "RR003", x, "status", f"lease {x.lease} is active at {inp.as_of} but "
                          f"the rent roll {shown}"))
    return out


def check_leases(inp: Inputs, pol: Policy) -> list[Finding]:
    """RR004 overlap, RR005 past end, RR010 concession."""
    out: list[Finding] = []
    by_unit: dict[str, list[Lease]] = {}
    for x in inp.leases:
        by_unit.setdefault(x.unit, []).append(x)
    for xs in by_unit.values():
        xs.sort(key=lambda x: (x.move_in, x.line))
        for j, b in enumerate(xs):
            for a in xs[:j]:
                end_a = span_end(a, inp.as_of)
                if b.move_in < end_a and a.move_in <= b.move_in and b.move_in <= inp.as_of:
                    days = (min(end_a, span_end(b, inp.as_of)) - b.move_in).days
                    out.append(_f("leases.csv", b.line, "RR004", b, "move_in",
                                  f"move-in {b.move_in} is {days} day"
                                  f"{'s' if days != 1 else ''} before lease {a.lease} on the "
                                  "same unit ends"))
                    break
    for x in inp.leases:
        if (active_on(x, inp.as_of) and x.end < inp.as_of and not x.month_to_month
                and not x.renewed_by and not x.move_out):
            out.append(_f("leases.csv", x.line, "RR005", x, "month_to_month",
                          f"lease ended {x.end}, still occupied at {inp.as_of}, no renewal "
                          "and no month-to-month flag"))
        limit = x.rent * pol.concession_max_months
        if x.concession_value > limit:
            out.append(_f("leases.csv", x.line, "RR010", x, "concession_amount",
                          f"{x.concession_type} concession worth {money(x.concession_value)} "
                          f"is over {pol.concession_max_months:g} month of rent "
                          f"({money(round(limit))})", dollars=x.concession_value - round(limit)))
    return out


def check_ledger(inp: Inputs, accounts: dict[str, Account], pol: Policy) -> list[Finding]:
    """RR006 late fee, RR007 missing rent, RR008 deposit, RR009 payment after move-out."""
    out: list[Finding] = []
    by_lease: dict[str, list[Entry]] = {}
    for e in inp.entries:
        if e.day <= inp.as_of:
            by_lease.setdefault(e.lease, []).append(e)
    by_id = {x.lease: x for x in inp.leases}
    for e in sorted(inp.entries, key=lambda e: e.line):
        if e.type != "late_fee" or e.day > inp.as_of:
            continue
        x = by_id[e.lease]
        cap = min(pol.late_fee_cap, pct_of(x.rent, pol.late_fee_cap_pct))
        early = e.day.day <= pol.grace_days
        if early or e.amount > cap:
            why = []
            if early:
                why.append(f"dated day {e.day.day}, inside the {pol.grace_days}-day grace "
                           "period")
            if e.amount > cap:
                why.append(f"{money(e.amount)} is above the cap of {money(cap)}")
            out.append(_f("ledger.csv", e.line, "RR006", x, "date" if early else "amount",
                          f"late fee {e.entry}: " + " and ".join(why),
                          dollars=e.amount if early else e.amount - cap))
    for x in sorted(inp.leases, key=lambda x: x.line):
        if x.move_in > inp.as_of:
            continue
        last = span_end(x, inp.as_of) - timedelta(days=1)
        if last < x.move_in:
            continue
        charged = {month_key(e.day) for e in by_lease.get(x.lease, [])
                   if e.type == "charge" and e.code == "rent"}
        for m in months_between(month_key(x.move_in), month_key(last)):
            if m not in charged:
                out.append(_f("leases.csv", x.line, "RR007", x, "rent",
                              f"no rent charge in {m}, a month the lease occupies the unit",
                              dollars=x.rent))
        if active_on(x, inp.as_of):
            held = accounts[x.lease].deposit_held
            if abs(held - x.deposit) > pol.tolerance:
                out.append(_f("leases.csv", x.line, "RR008", x, "deposit",
                              f"ledger holds {money(held)} of deposit, lease says "
                              f"{money(x.deposit)}", dollars=held - x.deposit))
        if x.move_out:
            for e, bal in running_balances(by_lease.get(x.lease, [])):
                if e.type == "payment" and e.day > x.move_out and bal < 0:
                    out.append(_f("ledger.csv", e.line, "RR009", x, "date",
                                  f"payment {e.entry} of {money(e.amount)} on {e.day}, after "
                                  f"move-out {x.move_out}, leaves a credit of {money(-bal)}",
                                  dollars=e.amount))
    return out


def review(inp: Inputs, accounts: dict[str, Account], pol: Policy) -> list[Finding]:
    found = (check_roll(inp, accounts, pol) + check_leases(inp, pol)
             + check_ledger(inp, accounts, pol))
    return sorted(found, key=lambda f: (f.rule, f.file, f.line, f.text))
