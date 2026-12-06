"""Seeded generator for the synthetic demo: Synthetic Property Co. (fictional).

Three fictional properties, units, leases, a ledger from 2024-11-01 and a rent roll as of
2026-10-31. Every review rule and data-quality rule is planted an exact number of times
(PLANTED) on every seed, and the noise that must not fire a rule is planted too: partial
payments, prepayments, NSF reversals followed by a repayment, mid-month move-ins and move-outs
with prorated rent, skipped and doubled payments on month-to-month leases, late fees, final
balances settled after move-out and some never settled, a down unit and a model unit, rent
increases at renewal that vary by unit, and some renewals at every property held under market.

The story is planted as behaviour, not as an answer: at one property, from 2026-02 on, more and
more new leases carry a monthly concession and more and more renewals are signed under market.
At another, the first leases were all signed in a two-month lease-up, so its expirations
bunch. The story finder in story.py has to find both from the files.

Tenant ids are synthetic (T0001), there are no names, addresses, phone numbers or e-mails.
Proration: rent times the days occupied in the month over the days in the month, half up on
the cent.
"""

from __future__ import annotations

import csv
import io
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from rent_roll.values import add_months, days_in, month_end, month_key, month_start, plain, share

SEED = 20261031
AS_OF = date(2026, 10, 31)
LEDGER_START = date(2024, 11, 1)
STORY_FROM = date(2026, 2, 1)
COMPANY = "Synthetic Property Co. (fictional)"
LATE_FEE = 5000
NSF_FEE = 3500
HELD_RATE = 0.25  # share of renewals at any property held 6 to 13% under market

# property, prefix, floors, units a floor, plans (name, bedrooms, sqft, market dollars)
PROPERTIES = (
    ("Alder Court", "A", 4, 10, (("1x1", 1, 650, 1325), ("2x1", 2, 900, 1560),
                                 ("2x2", 2, 1050, 1720))),
    ("Birchwood Commons", "B", 3, 12, (("1x1", 1, 700, 1410), ("2x2", 2, 1100, 1840),
                                       ("3x2", 3, 1300, 2150))),
    ("Cedar Row Flats", "C", 4, 8, (("studio", 0, 480, 1050), ("1x1", 1, 640, 1240),
                                    ("2x1", 2, 880, 1480))),
)
STORY_PROPERTY = "Alder Court"
LEASEUP_PROPERTY = "Birchwood Commons"
MODEL_UNIT = "B-101"
DOWN_UNITS = ("B-207", "C-305")

PLANTED = {"DQ001": 2, "DQ002": 2, "DQ003": 2, "DQ004": 2, "DQ005": 2, "DQ006": 2,
           "RR001": 2, "RR002": 2, "RR003": 2, "RR004": 2, "RR005": 2, "RR006": 3,
           "RR007": 3, "RR008": 2, "RR009": 2, "RR010": 2}


class PlantError(RuntimeError):
    """The seed did not leave enough candidates to plant a rule."""


@dataclass
class U:
    unit: str
    property: str
    plan: str
    bedrooms: int
    sqft: int
    market: int  # cents
    status: str = "rentable"
    status_from: date | None = None
    status_to: date | None = None


@dataclass
class L:
    lid: str
    unit: str
    tenant: str
    start: date
    end: date
    rent: int
    deposit: int
    profile: str
    ctype: str = "none"
    camount: int = 0
    cmonths: int = 0
    mtm: bool = False
    move_in: date = LEDGER_START
    move_out: date | None = None
    notice: date | None = None
    renewal_of: str = ""
    renewed: L | None = None

    def occ_end(self) -> date:
        if self.move_out:
            return self.move_out
        if self.renewed:
            return self.renewed.move_in
        return AS_OF + timedelta(days=1)


@dataclass
class Row:
    day: date
    lease: str
    type: str
    code: str
    amount: int
    seq: int
    ref: Row | None = None
    entry: str = ""
    text: dict[str, str] = field(default_factory=dict)  # overrides for planted bad rows


def _r5(cents: float) -> int:
    """Round a rent to whole five dollars."""
    return int(round(cents / 500)) * 500


def _ramp(d: date) -> float:
    """How often the story property discounts, by month: rises, not in a straight line."""
    if d < STORY_FROM:
        return 0.0
    return {2: 0.3, 3: 0.55, 4: 0.6, 5: 0.85, 6: 0.8}.get(d.month, 0.9) if d.year == 2026 \
        else 0.9


def _end_of_term(start: date, months: int) -> date:
    first = month_key(start)
    return month_end(add_months(first, months - 1 if start.day == 1 else months))


class Gen:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self.held = random.Random(seed * 7 + 1)
        self.units: list[U] = []
        self.leases: list[L] = []
        self.rows: list[Row] = []
        self.seq = 0
        self.tenants = 0
        self.used: set[str] = set()

    # ---- units and leases -------------------------------------------------------------

    def make_units(self) -> None:
        rng = self.rng
        for name, pre, floors, per, plans in PROPERTIES:
            for f in range(1, floors + 1):
                for k in range(1, per + 1):
                    plan, beds, sqft, base = plans[(k - 1) % len(plans)]
                    market = (base + 10 * (f - 1) + rng.choice((0, 0, 15, 25))) * 100
                    self.units.append(U(f"{pre}-{f}{k:02d}", name, plan, beds,
                                        sqft + rng.choice((-20, 0, 0, 15)), market))
        for u in self.units:
            if u.unit == MODEL_UNIT:
                u.status, u.status_from = "model", LEDGER_START

    def tenant(self) -> str:
        self.tenants += 1
        return f"T{self.tenants:04d}"

    def new_lid(self) -> str:
        return f"L{len(self.leases) + 1:04d}"

    def profile(self) -> str:
        x = self.rng.random()
        return ("steady" if x < 0.74 else "late" if x < 0.85 else "partial" if x < 0.91
                else "prepay" if x < 0.96 else "behind")

    def new_lease(self, u: U, move_in: date, leaseup: bool = False) -> L:
        rng = self.rng
        months = 12 if leaseup or rng.random() < 0.75 else rng.choice((6, 9, 13, 15))
        rent = _r5(u.market * (1 - rng.uniform(0.0, 0.035)))
        deposit = rng.choice((50000, _r5(rent / 2), _r5(rent)))
        x = L(self.new_lid(), u.unit, self.tenant(), move_in, _end_of_term(move_in, months),
              rent, deposit, self.profile(), move_in=move_in)
        if u.property == STORY_PROPERTY and rng.random() < _ramp(move_in):
            x.ctype, x.camount, x.cmonths = "recurring", rng.choice((12500, 15000)), 8
        elif leaseup and rng.random() < 0.5:
            x.ctype, x.camount = "upfront", rent
        elif rng.random() < 0.08:
            x.ctype, x.camount = "upfront", _r5(rent / 2)
        self.leases.append(x)
        return x

    def renew(self, u: U, old: L) -> L:
        rng = self.rng
        start = old.end + timedelta(days=1)
        months = 12 if rng.random() < 0.8 else rng.choice((6, 9))
        rent = min(_r5(old.rent * (1 + rng.uniform(0.02, 0.055))), u.market)
        if self.held.random() < HELD_RATE:
            # some renewals at every property are held under market to keep the tenant, by
            # a depth that varies by unit (own stream, so the rest of the seed is unchanged)
            rent = min(old.rent, _r5(u.market * (1 - self.held.uniform(0.06, 0.13))))
        x = L(self.new_lid(), u.unit, old.tenant, start, _end_of_term(start, months), rent,
              old.deposit, old.profile, move_in=start, renewal_of=old.lid)
        if u.property == STORY_PROPERTY and rng.random() < _ramp(start):
            x.rent = _r5(u.market * (1 - rng.uniform(0.1, 0.16)))
            if rng.random() < 0.7:
                x.ctype, x.camount, x.cmonths = "recurring", rng.choice((7500, 10000)), \
                    rng.choice((6, 9))
        old.renewed = x
        self.leases.append(x)
        return x

    def first_move_in(self, u: U, i: int) -> date:
        rng = self.rng
        if u.property == LEASEUP_PROPERTY:
            return date(2025, 1, 3) + timedelta(days=rng.randrange(0, 56))
        m = add_months(month_key(LEDGER_START), i % 12)
        return month_start(m) + timedelta(days=rng.randrange(0, 24))

    def simulate_unit(self, u: U, i: int) -> None:
        rng = self.rng
        if u.status == "model":
            return
        x = self.new_lease(u, self.first_move_in(u, i), u.property == LEASEUP_PROPERTY)
        while True:
            if x.end >= AS_OF:
                return
            roll = rng.random()
            keep = 0.75 if u.property == STORY_PROPERTY and x.end >= STORY_FROM else 0.5
            if roll < keep:
                x = self.renew(u, x)
                continue
            if roll < keep + 0.22:
                x.mtm = True
                m = add_months(month_key(x.end), 1)
                out = None
                while m <= month_key(AS_OF):
                    if rng.random() < 0.1:
                        out = month_start(m) + timedelta(days=rng.randrange(4, 25))
                        break
                    m = add_months(m, 1)
                if out is None or out > AS_OF - timedelta(days=2):
                    return
                x.move_out = out
            else:
                if rng.random() < 0.6:
                    x.move_out = x.end + timedelta(days=1)
                else:
                    x.move_out = x.end - timedelta(days=rng.randrange(2, 11))
            x.notice = max(x.move_in + timedelta(days=20),
                           x.move_out - timedelta(days=rng.randrange(30, 46)))
            ready = x.move_out
            if (u.unit in DOWN_UNITS and u.status == "rentable"
                    and x.move_out >= date(2025, 12, 1)):
                u.status = "down"
                u.status_from = x.move_out + timedelta(days=rng.randrange(1, 4))
                u.status_to = u.status_from + timedelta(days=rng.randrange(45, 76))
                ready = u.status_to + timedelta(days=1)
            fast = u.property == STORY_PROPERTY and x.move_out >= STORY_FROM
            gap = rng.randrange(4, 12) + (rng.randrange(2, 13) if fast
                                          else rng.randrange(5, 46))
            if x.move_out >= AS_OF - timedelta(days=60) and rng.random() < 0.4:
                gap += rng.randrange(15, 60)  # still being marketed at the as-of date
            nxt = ready + timedelta(days=gap)
            if nxt.day > 25:
                nxt = month_start(add_months(month_key(nxt), 1)) + timedelta(
                    days=rng.randrange(0, 5))
            if nxt > AS_OF - timedelta(days=3):
                return
            x = self.new_lease(u, nxt)

    def ensure_vacancies(self, n: int) -> None:
        """Keep a few units on the market at the as-of date: if too few are vacant, the most
        recent new lease on some units is not signed after all."""
        def vacant() -> list[str]:
            cur = {x.unit for x in self.leases if self.active(x)}
            return [u.unit for u in self.units if u.status != "model" and u.unit not in cur
                    and any(x.unit == u.unit and x.move_out for x in self.leases)]
        short = n - len(vacant())
        if short <= 0:
            return
        cands = [x for x in self.leases if not x.renewal_of and self.active(x)
                 and x.move_in >= AS_OF - timedelta(days=90) and x.unit not in DOWN_UNITS
                 and any(y.unit == x.unit and y.move_out for y in self.leases)]
        if len(cands) < short:
            raise PlantError("not enough recent move-ins to leave units vacant")
        for x in self.rng.sample(sorted(cands, key=lambda x: x.lid), short):
            self.leases.remove(x)

    # ---- schedule-level plants ----------------------------------------------------------

    def pick(self, items: list[Any], n: int, what: str) -> list[Any]:
        items = [x for x in items if self._key(x) not in self.used]
        if len(items) < n:
            raise PlantError(f"not enough candidates to plant {what}")
        out = self.rng.sample(items, n)
        for x in out:
            self.used.add(self._key(x))
        return out

    @staticmethod
    def _key(x: Any) -> str:
        return str(getattr(x, "lid", "") or getattr(x, "unit", ""))

    def active(self, x: L) -> bool:
        return x.move_in <= AS_OF < x.occ_end()

    def plant_schedule(self) -> None:
        by_unit: dict[str, list[L]] = {}
        for x in self.leases:
            by_unit.setdefault(x.unit, []).append(x)
        # RR004: the earlier lease's move-out is recorded a few days after the next move-in
        pairs = []
        for xs in by_unit.values():
            for a, b in zip(xs, xs[1:], strict=False):
                if (a.move_out and not b.renewal_of and b.move_in >= date(2025, 12, 1)
                        and a.unit not in DOWN_UNITS
                        and (b.move_in - a.move_out).days >= 8 and b.move_in.day <= 20
                        and b.move_in < AS_OF - timedelta(days=40) and not a.renewal_of):
                    pairs.append((a, b))
        for a, b in self.pick_pairs(pairs, PLANTED["RR004"]):
            a.move_out = b.move_in + timedelta(days=self.rng.randrange(3, 7))
        # RR005: a lease running past its end with no month-to-month flag
        mtm = [x for x in self.leases if x.mtm and self.active(x)]
        for x in self.pick(mtm, PLANTED["RR005"], "RR005"):
            x.mtm = False
        # RR010: a new lease with a concession over one month of rent
        fresh = [x for x in self.leases if not x.renewal_of and x.ctype == "none"
                 and x.move_in >= date(2025, 9, 1) and x.move_in.day <= 20
                 and self.unit(x.unit).property != STORY_PROPERTY
                 and month_key(x.occ_end()) > add_months(month_key(x.move_in), 3)]
        for k, x in enumerate(self.pick(fresh, PLANTED["RR010"], "RR010")):
            if k % 2 == 0:
                x.ctype, x.camount = "upfront", 2 * x.rent
            else:
                x.ctype, x.camount, x.cmonths = "recurring", _r5(x.rent / 5), 8

    def pick_pairs(self, pairs: list[tuple[L, L]], n: int) -> list[tuple[L, L]]:
        ok = [p for p in pairs if p[0].lid not in self.used and p[1].lid not in self.used]
        if len(ok) < n:
            raise PlantError("not enough candidates to plant RR004")
        out: list[tuple[L, L]] = []
        for p in self.rng.sample(ok, len(ok)):
            if p[0].unit in {q[0].unit for q in out}:
                continue
            out.append(p)
            if len(out) == n:
                break
        if len(out) < n:
            raise PlantError("not enough units to plant RR004")
        for a, b in out:
            self.used.update((a.lid, b.lid))
        return out

    def unit(self, uid: str) -> U:
        return next(u for u in self.units if u.unit == uid)

    # ---- ledger ---------------------------------------------------------------------------

    def add(self, day: date, lease: str, typ: str, code: str, amount: int,
            ref: Row | None = None) -> Row | None:
        if day > AS_OF or amount <= 0:
            return None
        self.seq += 1
        r = Row(day, lease, typ, code, amount, self.seq, ref)
        self.rows.append(r)
        return r

    def pay(self, day: date, lease: str, amount: int) -> None:
        """A rent payment; now and then it comes back NSF and is paid again with a fee."""
        rng = self.rng
        p = self.add(day, lease, "payment", "rent", amount)
        if p and rng.random() < 0.02:
            back = day + timedelta(days=rng.randrange(5, 9))
            if back <= AS_OF:
                self.add(back, lease, "nsf", "rent", amount, p)
                self.add(back, lease, "charge", "fee", NSF_FEE)
                self.add(back + timedelta(days=rng.randrange(2, 9)), lease, "payment", "rent",
                         amount + NSF_FEE)

    def ledger_for(self, x: L) -> None:
        rng = self.rng
        end = x.occ_end()
        if x.renewal_of:
            old = next(y for y in self.leases if y.lid == x.renewal_of)
            self.add(x.start, old.lid, "credit", "deposit", old.deposit)
            self.add(x.start, x.lid, "charge", "deposit", x.deposit)
            self.add(x.start, x.lid, "payment", "deposit", x.deposit)
        else:
            self.add(x.move_in, x.lid, "charge", "deposit", x.deposit)
            self.add(x.move_in, x.lid, "payment", "deposit", x.deposit)
        m, k, credit, carry = month_key(x.move_in), 0, 0, 0
        last = month_key(end - timedelta(days=1))
        while m <= last and month_start(m) <= AS_OF:
            m0, m1 = month_start(m), month_end(m) + timedelta(days=1)
            occ = (min(end, m1) - max(x.move_in, m0)).days
            dim = days_in(m)
            charge = x.rent if occ == dim else share(x.rent, occ, dim)
            cd = max(m0, x.move_in)
            self.add(cd, x.lid, "charge", "rent", charge)
            if (x.ctype == "upfront" and k == 0) or (x.ctype == "recurring" and k < x.cmonths):
                self.add(cd, x.lid, "credit", "rent", x.camount)
                credit += x.camount
            due = max(0, charge - credit)
            credit = max(0, credit - charge)
            self.month_payments(x, m, cd, due, k, carry)
            carry = self._carry
            m, k = add_months(m, 1), k + 1
        if x.move_out:
            self.add(x.move_out + timedelta(days=rng.randrange(14, 22)), x.lid, "credit",
                     "deposit", x.deposit)
            bal = self.balance(x.lid)
            if bal > 0 and rng.random() < 0.6:
                self.add(x.move_out + timedelta(days=rng.randrange(20, 41)), x.lid, "payment",
                         "rent", bal)

    _carry = 0

    def month_payments(self, x: L, m: str, cd: date, due: int, k: int, carry: int) -> None:
        """Post this month's payments; self._carry is what is still owed after it."""
        rng = self.rng
        self._carry = carry
        first_of = cd.day == 1
        owed = due + carry
        if owed <= 0:
            self._carry = 0
            return

        def day(a: int, b: int) -> date:
            return month_start(m) + timedelta(days=rng.randrange(a - 1, b))

        def late_fee() -> int:
            if first_of:
                self.add(day(6, 7), x.lid, "late_fee", "fee", LATE_FEE)
                return LATE_FEE
            return 0

        p = x.profile
        mtm_month = x.mtm and m > month_key(x.end)
        if not first_of:
            self.pay(cd, x.lid, owed)
            self._carry = 0
        elif mtm_month and rng.random() < 0.2:
            self._carry = owed + late_fee()  # skipped this month, paid with the next
        elif p == "prepay" and k > 0 and rng.random() < 0.5:
            self.pay(month_start(m) - timedelta(days=rng.randrange(1, 6)), x.lid, owed)
            self._carry = 0
        elif p == "partial" and rng.random() < 0.4:
            part = _r5(owed * rng.uniform(0.4, 0.7))
            self.pay(day(1, 5), x.lid, part)
            fee = late_fee()
            self.pay(day(9, 20), x.lid, owed - part + fee)
            self._carry = 0
        elif p == "behind":
            short = _r5(x.rent * rng.uniform(0.08, 0.2))
            if k % 4 == 3:
                self.pay(day(2, 5), x.lid, owed)
                self._carry = 0
            else:
                fee = late_fee()
                self.pay(day(6, 12), x.lid, max(0, owed - short))
                self._carry = min(owed, short) + fee
        elif (p == "late" and rng.random() < 0.35) or rng.random() < 0.03:
            fee = late_fee()
            self.pay(day(8, 18), x.lid, owed + fee)
            self._carry = 0
        else:
            self.pay(day(1, 5), x.lid, owed)
            self._carry = 0

    def balance(self, lid: str, until: date = AS_OF) -> int:
        s = 0
        for r in self.rows:
            if r.lease == lid and r.code != "deposit" and r.day <= until and not r.text:
                s += -r.amount if r.type in ("payment", "credit") else r.amount
        return s

    def deposit_held(self, lid: str) -> int:
        s = 0
        for r in self.rows:
            if r.lease == lid and r.code == "deposit" and r.day <= AS_OF and not r.text:
                s += r.amount if r.type == "payment" else -r.amount if r.type in (
                    "nsf", "credit") else 0
        return s

    # ---- ledger-level plants ------------------------------------------------------------

    def plant_ledger(self) -> None:
        rng = self.rng
        # RR006: late fees dated inside grace, or above the cap
        fees = [r for r in self.rows if r.type == "late_fee"]
        by_lease = {}
        for r in fees:
            by_lease.setdefault(r.lease, r)
        picks = self.pick([_Ref(r.lease, r) for r in by_lease.values()], PLANTED["RR006"],
                          "RR006")
        for k, p in enumerate(picks):
            r = p.row
            if k < 2:
                r.day = r.day.replace(day=rng.randrange(2, 6))
            else:
                r.amount = 12500
        # RR007: a rent charge never posted for one occupied month
        steady = [x for x in self.leases if x.profile == "steady" and x.ctype == "none"
                  and self.active(x)]
        cands = []
        for x in steady:
            charges = [r for r in self.rows if r.lease == x.lid and r.type == "charge"
                       and r.code == "rent"]
            if len(charges) >= 5:
                cands.append(_Ref(x.lid, rng.choice(charges[1:-2])))
        for p in self.pick(cands, PLANTED["RR007"], "RR007"):
            self.rows.remove(p.row)
            for r in [r for r in self.rows if r.lease == p.lid and r.type == "late_fee"
                      and month_key(r.day) == month_key(p.row.day)]:
                self.rows.remove(r)
        # RR008: deposit paid short at move-in on a lease active now
        act = [x for x in self.leases if self.active(x) and not x.renewal_of
               and x.move_in > LEDGER_START]
        for x in self.pick(act, PLANTED["RR008"], "RR008"):
            r = next(r for r in self.rows if r.lease == x.lid and r.type == "payment"
                     and r.code == "deposit")
            r.amount -= rng.choice((10000, 15000, 20000))
        # RR009: a payment posted to a lease after move-out, with nothing owed
        gone = []
        for x in self.leases:
            if x.move_out and x.move_out < AS_OF - timedelta(days=45):
                last = max((r.day for r in self.rows if r.lease == x.lid
                            and r.code != "deposit"), default=x.move_in)
                if self.balance(x.lid) == 0 and last < x.move_out + timedelta(days=30):
                    gone.append(x)
        for x in self.pick(gone, PLANTED["RR009"], "RR009"):
            self.add(x.move_out + timedelta(days=rng.randrange(31, 40)), x.lid, "payment",
                     "rent", x.rent)

    # ---- data-quality plants --------------------------------------------------------------

    def plant_bad_rows(self) -> None:
        rng = self.rng
        live = [r for r in self.rows if r.type == "payment" and r.code == "rent"
                and r.day >= date(2025, 6, 1)]
        a, b, c, d, e, f = rng.sample(live, 6)

        def extra(src: Row, **text: str) -> None:
            self.seq += 1
            r = Row(src.day, src.lease, src.type, src.code, src.amount, self.seq, None)
            r.text = dict(text)
            self.rows.append(r)

        extra(a, date="2026-02-30")  # DQ001
        extra(b, lease="L9990")  # DQ003
        extra(c, lease="L9991")  # DQ003
        extra(d, amount="1O5.00")  # DQ004
        extra(e, type="refund")  # DQ004
        extra(f, dup="1")  # DQ005: the same entry exported twice
        g, h = rng.sample([r for r in live if r not in (a, b, c, d, e, f)], 2)
        extra(g, type="nsf", ref="E999999")  # DQ006: no such payment
        extra(h, type="nsf", amount=plain(h.amount + 1000), ref="@" + str(h.seq))  # DQ006

    def number(self) -> None:
        def text_day(r: Row) -> date:
            return r.day
        self.rows.sort(key=lambda r: (text_day(r), r.lease, r.seq))
        n = 0
        for r in self.rows:
            if r.text.get("dup"):
                continue
            n += 1
            r.entry = f"E{n:06d}"
        by_seq = {r.seq: r for r in self.rows}
        for r in self.rows:
            if r.text.get("dup"):
                src = next(s for s in self.rows if s is not r and not s.text and s.day == r.day
                           and s.lease == r.lease and s.amount == r.amount and s.type == r.type)
                r.entry = src.entry
            ref = r.text.get("ref", "")
            if ref.startswith("@"):
                r.text["ref"] = by_seq[int(ref[1:])].entry

    # ---- output ---------------------------------------------------------------------------

    def run(self) -> None:
        self.make_units()
        for i, u in enumerate(self.units):
            self.simulate_unit(u, i)
        self.ensure_vacancies(3)
        self.plant_schedule()
        for x in self.leases:
            self.ledger_for(x)
        self.plant_ledger()
        self.plant_bad_rows()
        self.number()


@dataclass
class _Ref:
    lid: str
    row: Row


def _csv(header: list[str], rows: list[list[str]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def _d(v: date | None) -> str:
    return v.isoformat() if v else ""


@dataclass
class Demo:
    units: str
    leases: str
    ledger: str
    roll: str
    facts: dict[str, Any]


def _units_csv(g: Gen) -> str:
    return _csv(["unit", "property", "floor_plan", "bedrooms", "sqft", "market_rent", "status",
                 "status_from", "status_to"],
                [[u.unit, u.property, u.plan, str(u.bedrooms), str(u.sqft), plain(u.market),
                  u.status if u.status != "rentable" else "", _d(u.status_from),
                  _d(u.status_to)] for u in g.units])


def _lease_row(x: L) -> list[str]:
    return [x.lid, x.unit, x.tenant, _d(x.start), _d(x.end), plain(x.rent), plain(x.deposit),
            x.ctype, plain(x.camount) if x.camount else "", str(x.cmonths) if x.cmonths else "",
            "y" if x.mtm else "n", _d(x.move_in), _d(x.move_out), _d(x.notice), x.renewal_of]


def _leases_csv(g: Gen) -> str:
    rng = g.rng
    rows = [_lease_row(x) for x in g.leases]
    dup_at = rng.randrange(5, len(rows) - 5)
    bad_date = _lease_row(g.leases[rng.randrange(len(g.leases))])
    bad_date[0], bad_date[3] = "L9980", "2026-13-01"
    bad_unit = _lease_row(g.leases[rng.randrange(len(g.leases))])
    bad_unit[0], bad_unit[1] = "L9981", "Z-901"
    rows.insert(dup_at + 1, list(rows[dup_at]))  # DQ005: the same lease exported twice
    rows.insert(rng.randrange(len(rows)), bad_date)  # DQ001
    rows.insert(rng.randrange(len(rows)), bad_unit)  # DQ002
    return _csv(["lease", "unit", "tenant", "start", "end", "rent", "deposit",
                 "concession_type", "concession_amount", "concession_months", "month_to_month",
                 "move_in", "move_out", "notice_date", "renewal_of"], rows)


def _ledger_csv(g: Gen) -> str:
    out = []
    for r in g.rows:
        row = {"entry": r.entry, "date": _d(r.day), "lease": r.lease, "type": r.type,
               "code": r.code, "amount": plain(r.amount), "ref": r.ref.entry if r.ref else ""}
        row.update({k: v for k, v in r.text.items() if k != "dup"})
        out.append([row[k] for k in ("entry", "date", "lease", "type", "code", "amount",
                                     "ref")])
    return _csv(["entry", "date", "lease", "type", "code", "amount", "ref"], out)


def _roll_csv(g: Gen) -> tuple[str, dict[str, Any]]:
    rng = g.rng
    rows: dict[str, list[str]] = {}
    current: dict[str, L] = {}
    for x in g.leases:
        if g.active(x) and (x.unit not in current or x.move_in > current[x.unit].move_in):
            current[x.unit] = x
    for u in g.units:
        x = current.get(u.unit)
        nonrev = u.status != "rentable" and u.status_from and u.status_from <= AS_OF and (
            u.status_to is None or AS_OF <= u.status_to)
        if x:
            rows[u.unit] = [_d(AS_OF), u.unit, "occupied", x.lid, x.tenant, plain(x.rent),
                            plain(g.deposit_held(x.lid)), plain(g.balance(x.lid)), _d(x.end)]
        else:
            rows[u.unit] = [_d(AS_OF), u.unit, u.status if nonrev else "vacant", "", "", "",
                            "", "", ""]
    act = [x for x in current.values()]
    # RR001: the rent roll still shows the rent from before the renewal
    by_id = {x.lid: x for x in g.leases}
    renewed = [x for x in act if x.renewal_of and abs(by_id[x.renewal_of].rent - x.rent) > 100]
    for x in g.pick(renewed, PLANTED["RR001"], "RR001"):
        rows[x.unit][5] = plain(by_id[x.renewal_of].rent)
    # RR002: the rent roll balance is off from the ledger
    for k, x in enumerate(g.pick(act, PLANTED["RR002"], "RR002")):
        rows[x.unit][7] = plain(g.balance(x.lid) + (7500 if k % 2 == 0 else -12000))
    # RR003: an active lease shown vacant, and a vacant unit shown occupied by the last lease
    (x,) = g.pick(act, 1, "RR003")
    rows[x.unit] = [_d(AS_OF), x.unit, "vacant", "", "", "", "", "", ""]
    vacant = [u for u in g.units if rows[u.unit][2] == "vacant" and u.unit not in current
              and any(y.unit == u.unit and y.move_out for y in g.leases)]
    (u,) = g.pick(vacant, 1, "RR003 vacant")
    y = max((y for y in g.leases if y.unit == u.unit and y.move_out),
            key=lambda y: y.move_out or AS_OF)
    rows[u.unit] = [_d(AS_OF), u.unit, "occupied", y.lid, y.tenant, plain(y.rent),
                    plain(g.deposit_held(y.lid)), plain(g.balance(y.lid)), _d(y.end)]
    out = [rows[u.unit] for u in g.units]
    out.insert(rng.randrange(len(out)), [_d(AS_OF), "Z-902", "occupied", "", "", "1200.00",
                                         "", "0.00", ""])  # DQ002
    facts = {"seed_leases": len(g.leases), "rows": len(g.rows)}
    return _csv(["as_of", "unit", "status", "lease", "tenant", "rent", "deposit", "balance",
                 "lease_end"], out), facts


@lru_cache(maxsize=8)
def generate(seed: int = SEED) -> Demo:
    g = Gen(seed)
    g.run()
    roll, facts = _roll_csv(g)
    return Demo(_units_csv(g), _leases_csv(g), _ledger_csv(g), roll, facts)


def write_demo(folder: str | Path, inputs_only: bool = False, seed: int = SEED) -> list[Path]:
    from rent_roll.analysis import analyze
    from rent_roll.html_report import to_html
    from rent_roll.loader import load_text
    from rent_roll.policy import POLICY_TOML, default_policy
    from rent_roll.reports import findings_csv, to_json, to_text

    d = generate(seed)
    root = Path(folder)
    root.mkdir(parents=True, exist_ok=True)
    files = {"units.csv": d.units, "leases.csv": d.leases, "ledger.csv": d.ledger,
             "rent_roll.csv": d.roll, "policy.toml": POLICY_TOML}
    if not inputs_only:
        pol = default_policy()
        an = analyze(load_text(d.units, d.leases, d.ledger, d.roll), pol)
        files.update({"out/findings.csv": findings_csv(an), "out/report.txt": to_text(an),
                      "out/report.json": to_json(an), "out/report.html": to_html(an)})
    out = []
    for name, text in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
        out.append(p)
    return out
