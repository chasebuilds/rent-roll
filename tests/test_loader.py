"""Reading the four files: reference errors stop the run, row errors leave the analysis."""

import pytest
from helpers import UNITS_CSV, auto_roll, entry, lease, leases_csv, ledger_csv, load, rent_months
from helpers import roll_csv as make_roll

from rent_roll.loader import InputError, load_text, parse_units, resolve
from rent_roll.loader import load as load_files

HEAD = "unit,property,floor_plan,bedrooms,sqft,market_rent,status,status_from,status_to\n"


def test_units_parse():
    u = parse_units(UNITS_CSV)
    assert len(u) == 6 and u["U1"].market_rent == 100000 and u["U6"].status == "model"
    assert u["U5"].non_revenue(u["U5"].status_from) and not u["U1"].non_revenue(
        u["U5"].status_from)


@pytest.mark.parametrize("row,msg", [
    ("U1,P,1x1,1,600,1000.00,,,\nU1,P,1x1,1,600,1000.00,,,", "duplicate unit"),
    (",P,1x1,1,600,1000.00,,,", "cannot be blank"),
    ("U1,,1x1,1,600,1000.00,,,", "cannot be blank"),
    ("U1,P,1x1,1,600,abc,,,", "line 2"),
    ("U1,P,1x1,1,600,0,,,", "more than zero"),
    ("U1,P,1x1,x,600,1000,,,", "line 2"),
    ("U1,P,1x1,1,600,1000,closed,,", "status must be"),
    ("U1,P,1x1,1,600,1000,down,,", "needs status_from"),
    ("U1,P,1x1,1,600,1000,down,2026-03-01,2026-02-01", "before status_from"),
    ("U1,P,1x1,1,600,1000,down,2026-02-30,", "line 2")])
def test_units_errors_stop_the_run(row, msg):
    with pytest.raises(InputError, match=msg):
        parse_units(HEAD + row + "\n")


def test_units_missing_column():
    with pytest.raises(InputError, match="missing column"):
        parse_units("unit,property\nU1,P\n")


def test_units_empty():
    with pytest.raises(InputError, match="no units"):
        parse_units(HEAD)


def test_header_is_case_and_bom_tolerant():
    u = parse_units("﻿" + HEAD.upper() + "U1,P,1x1,1,600,1000,,,\n")
    assert "U1" in u


def _issues(leases, entries, roll=None):
    inp = load(leases, entries, roll)
    return [(i.file, i.rule, i.field) for i in inp.issues]


@pytest.mark.parametrize("over,rule,field", [
    ({"start": "2026-02-30"}, "DQ001", "start"), ({"end": "12/31/2026"}, "DQ001", "end"),
    ({"move_out": "2026-13-01"}, "DQ001", "move_out"),
    ({"notice_date": "soon"}, "DQ001", "notice_date"),
    ({"unit": "Z9"}, "DQ002", "unit"), ({"rent": "abc"}, "DQ004", "rent"),
    ({"rent": "0"}, "DQ004", "rent"), ({"deposit": "-5"}, "DQ004", "deposit"),
    ({"tenant": ""}, "DQ004", "tenant"), ({"concession_type": "gift"}, "DQ004",
                                          "concession_type"),
    ({"concession_type": "recurring", "concession_amount": "50"}, "DQ004",
     "concession_months"),
    ({"concession_amount": "50"}, "DQ004", "concession_amount"),
    ({"concession_months": "two"}, "DQ004", "concession_months"),
    ({"month_to_month": "maybe"}, "DQ004", "month_to_month"),
    ({"end": "2025-12-01"}, "DQ004", "end"),
    ({"move_out": "2025-12-01"}, "DQ004", "move_out"),
    ({"renewal_of": "L404"}, "DQ003", "renewal_of")])
def test_lease_row_errors(over, rule, field):
    bad = lease("L2", **{"unit": "U2", **over})
    assert ("leases.csv", rule, field) in _issues([lease(), bad], rent_months())


def test_lease_with_error_takes_its_ledger_and_roll_rows_with_it():
    bad = lease("L2", unit="U2", start="2026-02-30")
    inp = load([lease(), bad], rent_months() + rent_months("L2", deposit=False),
               auto_roll([lease()], rent_months()) + [])
    assert [i.rule for i in inp.issues] == ["DQ001"]
    assert inp.dropped_entries == 12 and all(e.lease == "L1" for e in inp.entries)


def test_duplicate_lease_keeps_the_first():
    inp = load([lease(), lease(rent="900.00")], rent_months())
    assert [(i.rule, i.line) for i in inp.issues] == [("DQ005", 3)]
    assert len(inp.leases) == 1 and inp.leases[0].rent == 100000 and inp.dropped_entries == 0


@pytest.mark.parametrize("over,rule,field", [
    ({"date": "2026-02-30"}, "DQ001", "date"), ({"lease": "L999"}, "DQ003", "lease"),
    ({"lease": ""}, "DQ003", "lease"), ({"type": "refund"}, "DQ004", "type"),
    ({"code": "parking"}, "DQ004", "code"), ({"amount": "1O5.00"}, "DQ004", "amount"),
    ({"amount": "0"}, "DQ004", "amount"), ({"amount": "-5.00"}, "DQ004", "amount"),
    ({"type": "late_fee", "code": "rent"}, "DQ004", "code"),
    ({"entry": ""}, "DQ004", "entry")])
def test_ledger_row_errors(over, rule, field):
    e = {**entry("2026-03-10", type="payment", amount="5.00"), **over}
    assert ("ledger.csv", rule, field) in _issues([lease()], rent_months() + [e])


def test_duplicate_entry_id_is_the_later_row():
    rows = rent_months()
    dup = dict(rows[3])
    inp = load([lease()], rows + [dup])
    assert [(i.rule, i.line) for i in inp.issues] == [("DQ005", len(rows) + 2)]


@pytest.mark.parametrize("ref,amount,code", [("E404404", "1000.00", "rent"),
                                             (None, "999.00", "rent"),
                                             (None, "1000.00", "fee")])
def test_nsf_must_reverse_a_real_payment(ref, amount, code):
    rows = rent_months()
    pay = rows[3]
    assert pay["type"] == "payment"
    nsf = entry("2026-01-09", type="nsf", code=code, amount=amount, ref=ref or pay["entry"])
    assert ("ledger.csv", "DQ006", "ref") in _issues([lease()], rows + [nsf])


def test_good_nsf_is_accepted():
    rows = rent_months()
    nsf = entry("2026-01-09", type="nsf", amount="1000.00", ref=rows[3]["entry"])
    assert _issues([lease()], rows + [nsf]) == []


def _roll(rows):
    return load_text(UNITS_CSV, leases_csv([lease()]), ledger_csv(rent_months()),
                     make_roll(rows))


def test_roll_as_of_must_be_one_date():
    rows = auto_roll([lease()], rent_months())
    rows[2]["as_of"] = "2026-07-01"
    with pytest.raises(InputError, match="same date"):
        _roll(rows)


def test_roll_as_of_must_be_a_date():
    rows = auto_roll([lease()], rent_months())
    for r in rows:
        r["as_of"] = "2026-06-31"
    with pytest.raises(InputError, match="as_of"):
        _roll(rows)


def test_roll_empty():
    with pytest.raises(InputError, match="no rows"):
        _roll([])


@pytest.mark.parametrize("over,rule", [({"unit": "Z1"}, "DQ002"), ({"unit": "U1"}, "DQ005"),
                                       ({"lease": "L77"}, "DQ003"),
                                       ({"status": "leased"}, "DQ004"),
                                       ({"balance": "x"}, "DQ004"), ({"rent": "-5"}, "DQ004")])
def test_roll_row_errors(over, rule):
    rows = auto_roll([lease()], rent_months())
    rows[1] = {**rows[1], **over}
    inp = _roll(rows)
    assert [i.rule for i in inp.issues] == [rule]


def test_roll_negative_balance_is_a_credit_not_an_error():
    rows = auto_roll([lease()], rent_months())
    rows[0]["balance"] = "-25.00"
    inp = _roll(rows)
    assert inp.issues == [] and inp.roll[0].balance == -2500


def test_resolve_folder_and_overrides(tmp_path):
    p = resolve(tmp_path)
    assert [x.name for x in p] == ["units.csv", "leases.csv", "ledger.csv", "rent_roll.csv"]
    f = tmp_path / "rr.csv"
    f.write_text("x", encoding="utf-8")
    p = resolve(f, leases="other.csv")
    assert p[3] == f and p[1].name == "other.csv" and p[0].parent == tmp_path


def test_load_missing_path(tmp_path):
    with pytest.raises(InputError, match="no such"):
        load_files(tmp_path / "nothing")


def test_load_missing_file_in_folder(tmp_path):
    with pytest.raises(InputError, match="cannot read"):
        load_files(tmp_path)


def test_load_non_utf8(tmp_path):
    for name in ("units.csv", "leases.csv", "ledger.csv", "rent_roll.csv"):
        (tmp_path / name).write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(InputError):
        load_files(tmp_path)


def test_line_numbers_count_the_header():
    rows = rent_months()
    rows.append(entry("2026-02-30", type="payment"))
    inp = load([lease()], rows)
    assert inp.issues[0].line == len(rows) + 1
