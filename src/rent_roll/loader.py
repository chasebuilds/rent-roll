"""Read units.csv, leases.csv, ledger.csv and rent_roll.csv and run the data-quality checks.

units.csv is reference data: anything wrong in it stops the run with a line number, and so does
a rent roll whose as-of date is missing or not the same on every row. The leases, the ledger
and the rent roll are checked row by row. A row with a data-quality error (DQ001 to DQ006) is
listed once, under its first error, and leaves the analysis; every other row stays. Ledger and
rent roll rows that belong to a lease which left the analysis are dropped with it and counted,
not listed again.
"""

from __future__ import annotations

import csv
import io
from datetime import date
from pathlib import Path

from rent_roll.model import (
    CODES,
    CONCESSION_TYPES,
    ENTRY_TYPES,
    LEDGER_COLUMNS,
    ROLL_STATUSES,
    UNIT_COLUMNS,
    UNIT_STATUSES,
    Entry,
    Finding,
    Inputs,
    Lease,
    RollRow,
    Unit,
)
from rent_roll.values import ValueParseError, parse_cents, parse_date

REQUIRED_UNITS = UNIT_COLUMNS[:6]
REQUIRED_LEASES = ("lease", "unit", "tenant", "start", "end", "rent", "deposit")
REQUIRED_LEDGER = LEDGER_COLUMNS[:6]
REQUIRED_ROLL = ("as_of", "unit", "status", "lease", "rent", "balance")
FILES = ("units.csv", "leases.csv", "ledger.csv", "rent_roll.csv")
YES = {"y", "yes", "true", "1"}
NO = {"", "n", "no", "false", "0"}


class InputError(ValueError):
    """A file cannot be read as the table it should be."""


class _RowError(Exception):
    def __init__(self, rule: str, field: str, text: str) -> None:
        super().__init__(text)
        self.rule, self.field, self.text = rule, field, text


def _table(text: str, required: tuple[str, ...], what: str) -> list[tuple[int, dict[str, str]]]:
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿"), newline=""))
    names = [n.strip().lower() for n in reader.fieldnames or []]
    missing = [c for c in required if c not in names]
    if missing:
        raise InputError(f"{what}: missing column(s): " + ", ".join(missing))
    reader.fieldnames = names
    rows = []
    for r in reader:
        rows.append((reader.line_num, {k: (v or "").strip() for k, v in r.items()
                                       if k is not None}))
    return rows


def _date(row: dict[str, str], key: str, optional: bool = False) -> date | None:
    v = row.get(key, "")
    if not v and optional:
        return None
    try:
        return parse_date(v)
    except ValueParseError as e:
        raise _RowError("DQ001", key, f"{key}: {e}") from e


def _cents(row: dict[str, str], key: str, optional: bool = False,
           positive: bool = False) -> int | None:
    v = row.get(key, "")
    if not v and optional:
        return None
    try:
        c = parse_cents(v)
    except ValueParseError as e:
        raise _RowError("DQ004", key, f"{key}: {e}") from e
    if positive and c <= 0:
        raise _RowError("DQ004", key, f"{key}: must be more than zero, got {v}")
    if not positive and c < 0 and key not in ("balance",):
        raise _RowError("DQ004", key, f"{key}: cannot be negative, got {v}")
    return c


def _need(row: dict[str, str], key: str) -> str:
    v = row.get(key, "")
    if not v:
        raise _RowError("DQ004", key, f"{key} is blank")
    return v


def parse_units(text: str) -> dict[str, Unit]:
    units: dict[str, Unit] = {}
    for line, r in _table(text, REQUIRED_UNITS, "units.csv"):
        where = f"units.csv line {line}"
        try:
            uid = r["unit"]
            if not uid or not r["property"]:
                raise InputError(f"{where}: unit and property cannot be blank")
            if uid in units:
                raise InputError(f"{where}: duplicate unit {uid}")
            status = (r.get("status") or "rentable").lower()
            if status not in UNIT_STATUSES:
                raise InputError(f"{where}: status must be one of {', '.join(UNIT_STATUSES)}")
            frm = parse_date(r["status_from"]) if r.get("status_from") else None
            to = parse_date(r["status_to"]) if r.get("status_to") else None
            if status != "rentable" and frm is None:
                raise InputError(f"{where}: a {status} unit needs status_from")
            if frm and to and to < frm:
                raise InputError(f"{where}: status_to is before status_from")
            market = parse_cents(r["market_rent"])
            if market <= 0:
                raise InputError(f"{where}: market_rent must be more than zero")
            units[uid] = Unit(uid, r["property"], r.get("floor_plan") or "-",
                              int(r["bedrooms"]), int(r["sqft"]), market, status, frm, to)
        except (ValueError, KeyError) as e:
            if isinstance(e, InputError):
                raise
            raise InputError(f"{where}: {e}") from e
    if not units:
        raise InputError("units.csv has no units")
    return units


def _bool(row: dict[str, str], key: str) -> bool:
    v = row.get(key, "").lower()
    if v in YES:
        return True
    if v in NO:
        return False
    raise _RowError("DQ004", key, f"{key}: {row.get(key)!r} is not y or n")


def _lease(line: int, r: dict[str, str], units: dict[str, Unit]) -> Lease:
    lid, uid = _need(r, "lease"), _need(r, "unit")
    if uid not in units:
        raise _RowError("DQ002", "unit", f"unit {uid} is not in units.csv")
    start, end = _date(r, "start"), _date(r, "end")
    move_in = _date(r, "move_in", True) or start
    move_out, notice = _date(r, "move_out", True), _date(r, "notice_date", True)
    tenant = _need(r, "tenant")
    rent = _cents(r, "rent", positive=True)
    deposit = _cents(r, "deposit") or 0
    ctype = (r.get("concession_type") or "none").lower()
    if ctype not in CONCESSION_TYPES:
        raise _RowError("DQ004", "concession_type", f"concession_type {ctype!r} is not one of "
                        + ", ".join(CONCESSION_TYPES))
    camount = _cents(r, "concession_amount", True) or 0
    months_text = r.get("concession_months") or "0"
    if not months_text.isdigit():
        raise _RowError("DQ004", "concession_months", f"concession_months {months_text!r} is "
                        "not a whole number")
    cmonths = int(months_text)
    if ctype == "recurring" and cmonths < 1:
        raise _RowError("DQ004", "concession_months", "a recurring concession needs months")
    if ctype == "none" and camount:
        raise _RowError("DQ004", "concession_amount", "an amount without a concession type")
    assert start and end and rent is not None
    if end < start:
        raise _RowError("DQ004", "end", "end is before start")
    if move_out and move_out < move_in:
        raise _RowError("DQ004", "move_out", "move_out is before move_in")
    return Lease(line, lid, uid, tenant, start, end, rent, deposit, ctype, camount, cmonths,
                 _bool(r, "month_to_month"), move_in, move_out, notice,
                 r.get("renewal_of", ""))


def _issue(file: str, line: int, e: _RowError, unit: str = "", lease: str = "") -> Finding:
    return Finding(file, line, e.rule, "error", unit, lease, e.field, e.text)


def parse_leases(text: str, units: dict[str, Unit]) -> tuple[list[Lease], list[Finding],
                                                             set[str]]:
    """Accepted leases, their issues, and the ids of leases that left the analysis."""
    leases: list[Lease] = []
    issues: list[Finding] = []
    seen: set[str] = set()
    left: set[str] = set()
    rows = _table(text, REQUIRED_LEASES, "leases.csv")
    for line, r in rows:
        lid = r.get("lease", "")
        try:
            if lid and lid in seen:
                raise _RowError("DQ005", "lease", f"lease id {lid} appears earlier in the file")
            seen.add(lid)
            leases.append(_lease(line, r, units))
        except _RowError as e:
            issues.append(_issue("leases.csv", line, e, r.get("unit", ""), lid))
            if lid and e.rule != "DQ005":
                left.add(lid)
    known = {x.lease for x in leases}
    ok = []
    for x in leases:
        if x.renewal_of and x.renewal_of not in known:
            issues.append(Finding("leases.csv", x.line, "DQ003", "error", x.unit, x.lease,
                                  "renewal_of", f"renewal_of {x.renewal_of} is not a lease"))
            left.add(x.lease)
        else:
            ok.append(x)
    return ok, issues, left


def parse_ledger(text: str, leases: dict[str, Lease], left: set[str]
                 ) -> tuple[list[Entry], list[Finding], int]:
    entries: list[Entry] = []
    issues: list[Finding] = []
    seen: set[str] = set()
    dropped = 0
    for line, r in _table(text, REQUIRED_LEDGER, "ledger.csv"):
        eid, lid = r.get("entry", ""), r.get("lease", "")
        try:
            if eid and eid in seen:
                raise _RowError("DQ005", "entry", f"entry id {eid} appears earlier in the file")
            seen.add(eid)
            _need(r, "entry")
            if lid in left:
                dropped += 1
                continue
            if lid not in leases:
                raise _RowError("DQ003", "lease", f"lease {lid or '(blank)'} is not in "
                                "leases.csv")
            day = _date(r, "date")
            typ, code = r.get("type", "").lower(), r.get("code", "").lower()
            if typ not in ENTRY_TYPES:
                raise _RowError("DQ004", "type", f"type {typ!r} is not one of "
                                + ", ".join(ENTRY_TYPES))
            if code not in CODES:
                raise _RowError("DQ004", "code", f"code {code!r} is not one of "
                                + ", ".join(CODES))
            if typ == "late_fee" and code != "fee":
                raise _RowError("DQ004", "code", "a late fee must have code fee")
            amount = _cents(r, "amount", positive=True)
            assert day and amount is not None
            entries.append(Entry(line, eid, day, lid, typ, code, amount, r.get("ref", "")))
        except _RowError as e:
            unit = leases[lid].unit if lid in leases else ""
            issues.append(_issue("ledger.csv", line, e, unit, lid))
    payments = {(e.entry, e.lease): e for e in entries if e.type == "payment"}
    ok = []
    for e in entries:
        if e.type == "nsf" and ((e.ref, e.lease) not in payments
                                or payments[(e.ref, e.lease)].code != e.code
                                or payments[(e.ref, e.lease)].amount != e.amount):
            issues.append(Finding("ledger.csv", e.line, "DQ006", "error", leases[e.lease].unit,
                                  e.lease, "ref", f"NSF reversal of {e.ref or '(blank)'}, which "
                                  "is not a payment of the same amount and code on this lease"))
        else:
            ok.append(e)
    return ok, issues, dropped


def parse_roll(text: str, units: dict[str, Unit], known: set[str], left: set[str]
               ) -> tuple[date, list[RollRow], list[Finding], int]:
    rows = _table(text, REQUIRED_ROLL, "rent_roll.csv")
    if not rows:
        raise InputError("rent_roll.csv has no rows")
    stamps = {r.get("as_of", "") for _, r in rows}
    if len(stamps) != 1:
        raise InputError("rent_roll.csv: as_of must be the same date on every row, found "
                         + ", ".join(sorted(stamps)))
    try:
        as_of = parse_date(stamps.pop())
    except ValueParseError as e:
        raise InputError(f"rent_roll.csv: as_of: {e}") from e
    out: list[RollRow] = []
    issues: list[Finding] = []
    seen: set[str] = set()
    dropped = 0
    for line, r in rows:
        uid, lid = r.get("unit", ""), r.get("lease", "")
        try:
            if uid and uid in seen:
                raise _RowError("DQ005", "unit", f"unit {uid} appears earlier in the rent roll")
            seen.add(uid)
            if uid not in units:
                raise _RowError("DQ002", "unit", f"unit {uid or '(blank)'} is not in units.csv")
            if lid in left:
                dropped += 1
                continue
            if lid and lid not in known:
                raise _RowError("DQ003", "lease", f"lease {lid} is not in leases.csv")
            status = r.get("status", "").lower()
            if status not in ROLL_STATUSES:
                raise _RowError("DQ004", "status", f"status {status!r} is not one of "
                                + ", ".join(ROLL_STATUSES))
            out.append(RollRow(line, uid, status, lid, r.get("tenant", ""),
                               _cents(r, "rent", True), _cents(r, "deposit", True),
                               _cents(r, "balance", True), _date(r, "lease_end", True)))
        except _RowError as e:
            issues.append(_issue("rent_roll.csv", line, e, uid, lid))
    return as_of, out, issues, dropped


def load_text(units_csv: str, leases_csv: str, ledger_csv: str, roll_csv: str) -> Inputs:
    units = parse_units(units_csv)
    leases, issues, left = parse_leases(leases_csv, units)
    by_id = {x.lease: x for x in leases}
    entries, led_issues, dropped = parse_ledger(ledger_csv, by_id, left)
    as_of, roll, roll_issues, dropped_roll = parse_roll(roll_csv, units, set(by_id), left)
    return Inputs(units, leases, entries, roll, as_of, issues + led_issues + roll_issues,
                  dropped, dropped_roll)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as e:
        raise InputError(f"cannot read {path}: {e}") from e
    except UnicodeDecodeError as e:
        raise InputError(f"{path} is not UTF-8 text: {e}") from e


def resolve(path: str | Path, units: str | None = None, leases: str | None = None,
            ledger: str | None = None, roll: str | None = None) -> list[Path]:
    """The four input paths: a folder holding them, or a rent_roll.csv with its siblings,
    each overridable."""
    p = Path(path)
    folder = p if p.is_dir() else p.parent
    default_roll = p if p.is_file() else folder / "rent_roll.csv"
    given = (units, leases, ledger, None)
    out = [Path(g) if g else folder / name for g, name in zip(given, FILES, strict=True)]
    out[3] = Path(roll) if roll else default_roll
    return out


def load(path: str | Path, units: str | None = None, leases: str | None = None,
         ledger: str | None = None, roll: str | None = None) -> Inputs:
    paths = resolve(path, units, leases, ledger, roll)
    if not Path(path).exists():
        raise InputError(f"cannot read {path}: no such file or folder")
    return load_text(*(_read(p) for p in paths))
