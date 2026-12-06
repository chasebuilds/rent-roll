"""Per-lease accounts: what is charged, credited, paid and still open at the as-of date.

The method, in order:

1. Deposits are kept apart. Deposit held is deposit payments, less deposit NSF reversals, less
   deposit credits (returned or applied). Deposit rows never enter the balance below.
2. Rent credits (concessions) are matched to rent charges first: a credit goes to the rent
   charge of its own month, then to the oldest rent charge still unmatched, and any rest waits
   for the next rent charge. Fee credits go to fee charges, oldest first.
3. Payments are then applied to what is left of the charges, oldest charge first (on the same
   day, rent before fees). An NSF reversal takes its payment back out, so the charges that
   payment had covered are open again from their original dates.
4. What is still open is aged by days from the charge date to the as-of date. Cash or credit
   not needed by any charge is a credit balance of that lease: prepaid rent on a current lease,
   money to refund or move on a former one. It is never netted against another lease.

The balance is the plain sum of every rent and fee row (charges and late fees add, payments
and credits subtract, NSF reversals add), and always equals open charges less credit balance.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from rent_roll.model import Entry
from rent_roll.policy import Policy
from rent_roll.values import month_key


@dataclass
class Charge:
    entry: Entry
    credited: int = 0
    paid: int = 0

    @property
    def is_rent(self) -> bool:
        return self.entry.code == "rent" and self.entry.type == "charge"

    @property
    def open(self) -> int:
        return self.entry.amount - self.credited - self.paid

    @property
    def month(self) -> str:
        return month_key(self.entry.day)


@dataclass
class Account:
    lease: str
    charges: list[Charge] = field(default_factory=list)
    balance: int = 0
    unapplied_cash: int = 0
    unapplied_credit: int = 0
    deposit_held: int = 0
    payments: int = 0
    nsf: int = 0

    @property
    def open(self) -> int:
        return sum(c.open for c in self.charges)

    def aging(self, as_of: date, policy: Policy) -> list[int]:
        buckets = [0] * (len(policy.aging_buckets) + 1)
        for c in self.charges:
            if c.open:
                buckets[policy.bucket_of((as_of - c.entry.day).days)] += c.open
        return buckets

    def past_due(self, as_of: date, policy: Policy) -> int:
        """Open charges at least grace_days old. A charge is due on its own date, so rent
        charged on the 1st is past due from day 1 + grace_days (the 6th with 5 grace days),
        the first day RR006 lets a late fee be posted."""
        return sum(c.open for c in self.charges
                   if c.open and (as_of - c.entry.day).days >= policy.grace_days)


def _apply(amount: int, targets: list[Charge], attr: str) -> int:
    for c in targets:
        if amount <= 0:
            break
        take = min(amount, c.open)
        if take > 0:
            setattr(c, attr, getattr(c, attr) + take)
            amount -= take
    return amount


def build_account(lease: str, entries: list[Entry], as_of: date) -> Account:
    acc = Account(lease)
    rows = sorted((e for e in entries if e.day <= as_of), key=lambda e: (e.day, e.line))
    for e in rows:
        if e.code == "deposit":
            if e.type == "payment":
                acc.deposit_held += e.amount
            elif e.type in ("nsf", "credit"):
                acc.deposit_held -= e.amount
            continue
        acc.balance += e.signed
        if e.type in ("charge", "late_fee"):
            acc.charges.append(Charge(e))
        elif e.type == "payment":
            acc.payments += e.amount
        elif e.type == "nsf":
            acc.nsf += e.amount
    acc.charges.sort(key=lambda c: (c.entry.day, 0 if c.entry.code == "rent" else 1,
                                    c.entry.line))
    rent = [c for c in acc.charges if c.is_rent]
    fees = [c for c in acc.charges if not c.is_rent]
    for e in rows:
        if e.type != "credit" or e.code == "deposit":
            continue
        if e.code == "rent":
            m = month_key(e.day)
            same = [c for c in rent if c.month == m]
            order = same + [c for c in rent if c.month != m]
            acc.unapplied_credit += _apply(e.amount, order, "credited")
        else:
            acc.unapplied_credit += _apply(e.amount, fees, "credited")
    acc.unapplied_cash = _apply(acc.payments - acc.nsf, acc.charges, "paid")
    return acc


def build_accounts(entries: list[Entry], leases: list[str], as_of: date) -> dict[str, Account]:
    by: dict[str, list[Entry]] = {k: [] for k in leases}
    for e in entries:
        by.setdefault(e.lease, []).append(e)
    return {k: build_account(k, v, as_of) for k, v in by.items()}


def running_balances(entries: list[Entry]) -> list[tuple[Entry, int]]:
    """Each rent and fee row of one lease in date order with the balance after it."""
    out, bal = [], 0
    for e in sorted(entries, key=lambda e: (e.day, e.line)):
        if e.code == "deposit":
            continue
        bal += e.signed
        out.append((e, bal))
    return out
