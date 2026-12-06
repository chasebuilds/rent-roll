"""Small builders shared by the tests: six units, leases, ledger rows and a matching rent roll."""

import csv
import io
from collections import Counter

from rent_roll.analysis import analyze
from rent_roll.checks import active_on, link_leases
from rent_roll.ledger import build_accounts
from rent_roll.loader import load_text, parse_leases, parse_ledger, parse_units
from rent_roll.model import LEASE_COLUMNS, LEDGER_COLUMNS, ROLL_COLUMNS
from rent_roll.policy import default_policy
from rent_roll.values import parse_date, plain

POLICY = default_policy()
AS_OF = "2026-06-30"
UNITS_CSV = (
    "unit,property,floor_plan,bedrooms,sqft,market_rent,status,status_from,status_to\n"
    "U1,Test Place,1x1,1,600,1000.00,,,\n"
    "U2,Test Place,1x1,1,600,1000.00,,,\n"
    "U3,Test Place,2x2,2,900,1500.00,,,\n"
    "U4,Other Place,1x1,1,650,1200.00,,,\n"
    "U5,Other Place,1x1,1,650,1200.00,down,2026-03-01,2026-03-31\n"
    "U6,Other Place,2x2,2,950,1600.00,model,2025-01-01,\n")
UNITS = parse_units(UNITS_CSV)


def _csv(cols, rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(cols), lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in cols})
    return buf.getvalue()


def lease(lease="L1", unit="U1", tenant="T0001", start="2026-01-01", end="2026-12-31",
          rent="1000.00", deposit="1000.00", **over):
    row = {"lease": lease, "unit": unit, "tenant": tenant, "start": start, "end": end,
           "rent": rent, "deposit": deposit, "concession_type": "none",
           "concession_amount": "", "concession_months": "", "month_to_month": "n",
           "move_in": start, "move_out": "", "notice_date": "", "renewal_of": ""}
    row.update(over)
    return row


_n = [0]


def entry(date, lease="L1", type="charge", code="rent", amount="1000.00", entry=None, ref=""):
    _n[0] += 1
    return {"entry": entry or f"E{_n[0]:06d}", "date": date, "lease": lease, "type": type,
            "code": code, "amount": amount, "ref": ref}


def rent_months(lease_id="L1", months=("2026-01", "2026-02", "2026-03", "2026-04", "2026-05",
                                       "2026-06"), amount="1000.00", pay=True, deposit=True):
    """A clean history: deposit at move-in, rent on the 1st, paid on the 3rd."""
    rows = []
    if deposit:
        rows += [entry(f"{months[0]}-01", lease_id, "charge", "deposit", "1000.00"),
                 entry(f"{months[0]}-01", lease_id, "payment", "deposit", "1000.00")]
    for m in months:
        rows.append(entry(f"{m}-01", lease_id, "charge", "rent", amount))
        if pay:
            rows.append(entry(f"{m}-03", lease_id, "payment", "rent", amount))
    return rows


def leases_csv(rows):
    return _csv(LEASE_COLUMNS, rows)


def ledger_csv(rows):
    return _csv(LEDGER_COLUMNS, rows)


def roll_csv(rows):
    return _csv(ROLL_COLUMNS, rows)


def auto_roll(leases, entries, as_of=AS_OF, units_csv=UNITS_CSV):
    """A rent roll that agrees with the leases and the ledger, one row per unit."""
    units = parse_units(units_csv)
    ls, _, left = parse_leases(leases_csv(leases), units)
    link_leases(ls)
    by_id = {x.lease: x for x in ls}
    es, _, _ = parse_ledger(ledger_csv(entries), by_id, left)
    d = parse_date(as_of)
    acc = build_accounts(es, list(by_id), d)
    rows = []
    for u in units.values():
        act = [x for x in ls if x.unit == u.unit and active_on(x, d)]
        if act:
            x = max(act, key=lambda x: x.move_in)
            rows.append({"as_of": as_of, "unit": u.unit, "status": "occupied",
                         "lease": x.lease, "tenant": x.tenant, "rent": plain(x.rent),
                         "deposit": plain(acc[x.lease].deposit_held),
                         "balance": plain(acc[x.lease].balance), "lease_end": x.end.isoformat()})
        else:
            st = "down" if u.status == "down" and u.non_revenue(d) else (
                "model" if u.non_revenue(d) else "vacant")
            rows.append({"as_of": as_of, "unit": u.unit, "status": st})
    return rows


def load(leases, entries, roll=None, as_of=AS_OF, units_csv=UNITS_CSV):
    roll = auto_roll(leases, entries, as_of, units_csv) if roll is None else roll
    return load_text(units_csv, leases_csv(leases), ledger_csv(entries), roll_csv(roll))


def run(leases, entries, roll=None, as_of=AS_OF, policy=POLICY, units_csv=UNITS_CSV):
    return analyze(load(leases, entries, roll, as_of, units_csv), policy)


def rules_of(leases, entries, roll=None, as_of=AS_OF, policy=POLICY):
    an = run(leases, entries, roll, as_of, policy)
    return sorted([i.rule for i in an.inputs.issues] + [f.rule for f in an.findings])


def counts_of(leases, entries, roll=None, as_of=AS_OF, policy=POLICY):
    return Counter(rules_of(leases, entries, roll, as_of, policy))
