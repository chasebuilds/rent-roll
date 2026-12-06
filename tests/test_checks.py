"""Review rules RR001 to RR010: each fires on its case and stays quiet on the ordinary ones."""

from dataclasses import replace

import pytest
from helpers import POLICY, auto_roll, counts_of, entry, lease, rent_months, rules_of, run

from rent_roll.checks import active_on, link_leases, span_end
from rent_roll.loader import parse_leases
from rent_roll.rules import DATA_RULES, REVIEW_RULES, RULES

JAN_MAR = ("2026-01", "2026-02", "2026-03")


def test_rule_ids_and_titles():
    assert REVIEW_RULES == tuple(f"RR{n:03d}" for n in range(1, 11))
    assert DATA_RULES == tuple(f"DQ{n:03d}" for n in range(1, 7))
    assert all(RULES[r].severity == "review" for r in REVIEW_RULES)
    assert all(RULES[r].severity == "error" for r in DATA_RULES)


def test_clean_history_has_no_findings():
    assert rules_of([lease()], rent_months()) == []


def test_clean_two_property_history_has_no_findings():
    ls = [lease(), lease("L2", "U4", "T0002", rent="1200.00")]
    es = rent_months() + rent_months("L2", amount="1200.00")
    assert rules_of(ls, es) == []


# RR001 ------------------------------------------------------------------------------------

@pytest.mark.parametrize("rent,fires", [("950.00", True), ("1000.50", False),
                                        ("1001.00", False), ("1001.01", True),
                                        ("", True), ("1000.00", False)])
def test_rr001_rent(rent, fires):
    roll = auto_roll([lease()], rent_months())
    roll[0]["rent"] = rent
    assert (counts_of([lease()], rent_months(), roll)["RR001"] == 1) is fires


def test_rr001_text_and_dollars():
    roll = auto_roll([lease()], rent_months())
    roll[0]["rent"] = "950.00"
    f = run([lease()], rent_months(), roll).findings[0]
    assert f.file == "rent_roll.csv" and f.line == 2 and f.dollars == 5000
    assert "$950.00" in f.text and "$1,000.00" in f.text


# RR002 ------------------------------------------------------------------------------------

@pytest.mark.parametrize("bal,fires", [("25.00", True), ("0.75", False), ("-1.00", False),
                                       ("-1.01", True), ("1000.00", True)])
def test_rr002_balance(bal, fires):
    roll = auto_roll([lease()], rent_months())
    roll[0]["balance"] = bal
    assert (counts_of([lease()], rent_months(), roll)["RR002"] == 1) is fires


def test_rr002_compares_with_the_ledger_balance():
    es = rent_months()[:-1]  # June unpaid
    roll = auto_roll([lease()], es)
    assert roll[0]["balance"] == "1000.00" and rules_of([lease()], es, roll) == []


# RR003 ------------------------------------------------------------------------------------

def test_rr003_active_lease_shown_vacant():
    roll = auto_roll([lease()], rent_months())
    roll[0] = {"as_of": roll[0]["as_of"], "unit": "U1", "status": "vacant"}
    an = run([lease()], rent_months(), roll)
    assert [(f.rule, f.file, f.line) for f in an.findings] == [("RR003", "rent_roll.csv", 2)]


def test_rr003_occupied_without_a_lease():
    roll = auto_roll([lease()], rent_months())
    roll[1]["status"] = "occupied"
    assert rules_of([lease()], rent_months(), roll) == ["RR003"]


def test_rr003_occupied_by_a_lease_that_moved_out():
    ls = [lease(move_out="2026-04-01", notice_date="2026-03-01")]
    es = rent_months(months=JAN_MAR)
    roll = auto_roll(ls, es)
    roll[0].update({"status": "occupied", "lease": "L1", "rent": "1000.00", "balance": "0.00"})
    assert rules_of(ls, es, roll) == ["RR003"]


def test_rr003_lease_on_another_unit():
    ls = [lease(), lease("L2", "U2", "T0002")]
    es = rent_months() + rent_months("L2")
    roll = auto_roll(ls, es)
    roll[1]["lease"] = "L1"
    roll[1]["balance"] = "0.00"
    assert counts_of(ls, es, roll)["RR003"] == 1


def test_rr003_no_roll_row_for_an_active_lease():
    roll = [r for r in auto_roll([lease()], rent_months()) if r["unit"] != "U1"]
    an = run([lease()], rent_months(), roll)
    assert [(f.rule, f.file) for f in an.findings] == [("RR003", "leases.csv")]


def test_rr003_down_and_model_rows_are_fine():
    roll = auto_roll([lease()], rent_months(), as_of="2026-03-15")
    assert {r["status"] for r in roll} == {"occupied", "vacant", "down", "model"}
    es = rent_months(months=JAN_MAR)
    assert rules_of([lease()], es, auto_roll([lease()], es, "2026-03-15"),
                    as_of="2026-03-15") == []


# RR004 ------------------------------------------------------------------------------------

def _turn(move_out, move_in):
    ls = [lease(end="2026-03-31", move_out=move_out),
          lease("L2", tenant="T0002", start=move_in, end="2027-03-31")]
    m2 = move_in[:7]
    es = rent_months(months=("2026-01", "2026-02", "2026-03")) + [
        entry(move_in, "L2", "charge", "rent", "500.00"),
        entry(move_in, "L2", "payment", "rent", "500.00")] + rent_months(
        "L2", months=tuple(m for m in ("2026-04", "2026-05", "2026-06") if m > m2),
        deposit=False)
    return ls, es


@pytest.mark.parametrize("move_out,move_in,fires", [
    ("2026-04-01", "2026-04-15", False), ("2026-04-01", "2026-04-01", False),
    ("2026-04-20", "2026-04-15", True), ("2026-04-16", "2026-04-15", True)])
def test_rr004_overlap(move_out, move_in, fires):
    ls, es = _turn(move_out, move_in)
    an = run(ls, es)
    hits = [f for f in an.findings if f.rule == "RR004"]
    assert (len(hits) == 1) is fires
    if fires:
        assert hits[0].lease == "L2" and "before lease L1" in hits[0].text


def test_rr004_open_lease_overlapped():
    ls = [lease(), lease("L2", tenant="T0002", start="2026-05-10")]
    es = rent_months() + rent_months("L2", months=("2026-05", "2026-06"), deposit=False)
    assert counts_of(ls, es)["RR004"] == 1


def test_rr004_renewal_is_not_an_overlap():
    ls = [lease(end="2026-03-31"),
          lease("L2", start="2026-04-01", end="2027-03-31", renewal_of="L1")]
    es = rent_months(months=JAN_MAR) + rent_months(
        "L2", months=("2026-04", "2026-05", "2026-06"), deposit=False) + [
        entry("2026-04-01", "L1", "credit", "deposit"),
        entry("2026-04-01", "L2", "payment", "deposit")]
    assert rules_of(ls, es) == []


# RR005 ------------------------------------------------------------------------------------

@pytest.mark.parametrize("over,fires", [
    ({"end": "2026-03-31"}, True), ({"end": "2026-03-31", "month_to_month": "y"}, False),
    ({"end": "2026-03-31", "month_to_month": "yes"}, False),
    ({"end": "2026-06-30"}, False), ({"end": "2026-06-29"}, True)])
def test_rr005_past_end(over, fires):
    assert (counts_of([lease(**over)], rent_months())["RR005"] == 1) is fires


def test_rr005_not_when_moved_out_or_renewed():
    ls = [lease(end="2026-03-31", move_out="2026-04-01")]
    assert counts_of(ls, rent_months(months=JAN_MAR))["RR005"] == 0
    ls = [lease(end="2026-03-31"), lease("L2", start="2026-04-01", renewal_of="L1")]
    es = rent_months(months=JAN_MAR) + rent_months(
        "L2", months=("2026-04", "2026-05", "2026-06"), deposit=False)
    assert counts_of(ls, es)["RR005"] == 0


# RR006 ------------------------------------------------------------------------------------

@pytest.mark.parametrize("day,amount,rent,fires", [
    ("2026-03-06", "50.00", "1000.00", False), ("2026-03-05", "50.00", "1000.00", True),
    ("2026-03-02", "50.00", "1000.00", True), ("2026-03-07", "75.00", "1000.00", False),
    ("2026-03-07", "75.01", "1000.00", True), ("2026-03-07", "60.00", "600.00", False),
    ("2026-03-07", "60.01", "600.00", True), ("2026-03-07", "125.00", "2000.00", True),
    ("2026-03-03", "125.00", "1000.00", True)])
def test_rr006_late_fee(day, amount, rent, fires):
    es = rent_months(amount=rent) + [entry(day, type="late_fee", code="fee", amount=amount)]
    an = run([lease(rent=rent)], es)
    hits = [f for f in an.findings if f.rule == "RR006"]
    assert (len(hits) == 1) is fires


def test_rr006_one_finding_for_both_reasons():
    es = rent_months() + [entry("2026-03-03", type="late_fee", code="fee", amount="125.00")]
    (f,) = [f for f in run([lease()], es).findings if f.rule == "RR006"]
    assert "grace" in f.text and "above the cap" in f.text and f.field == "date"


def test_rr006_custom_grace():
    pol = replace(POLICY, grace_days=2)
    es = rent_months() + [entry("2026-03-03", type="late_fee", code="fee", amount="50.00")]
    assert run([lease()], es, policy=pol).findings == []


# RR007 ------------------------------------------------------------------------------------

def test_rr007_missing_month():
    es = [e for e in rent_months() if not (e["date"] == "2026-04-01" and e["type"] == "charge"
                                           and e["code"] == "rent")]
    an = run([lease()], es)
    hits = [f for f in an.findings if f.rule == "RR007"]
    assert len(hits) == 1 and "2026-04" in hits[0].text and hits[0].dollars == 100000


def test_rr007_mid_month_move_in_and_out():
    ls = [lease(start="2026-01-15", move_out="2026-05-10")]
    es = [entry("2026-01-15", amount="548.39")] + rent_months(
        months=("2026-02", "2026-03", "2026-04"), deposit=False) + [
        entry("2026-05-01", amount="290.32")]
    assert counts_of(ls, es)["RR007"] == 0


def test_rr007_move_out_on_the_first_needs_no_charge_that_month():
    ls = [lease(move_out="2026-04-01")]
    assert counts_of(ls, rent_months(months=JAN_MAR))["RR007"] == 0


def test_rr007_counts_each_missing_month():
    es = rent_months(months=("2026-01", "2026-02"))
    assert counts_of([lease()], es)["RR007"] == 4


def test_rr007_month_to_month_still_needs_rent():
    ls = [lease(end="2026-03-31", month_to_month="y")]
    assert counts_of(ls, rent_months(months=JAN_MAR))["RR007"] == 3


# RR008 ------------------------------------------------------------------------------------

@pytest.mark.parametrize("paid,fires", [("1000.00", False), ("999.00", False),
                                        ("998.99", True), ("900.00", True),
                                        ("1100.00", True)])
def test_rr008_deposit(paid, fires):
    es = rent_months()
    es[1]["amount"] = paid
    assert (counts_of([lease()], es)["RR008"] == 1) is fires


def test_rr008_not_checked_after_move_out():
    ls = [lease(move_out="2026-04-01")]
    es = rent_months(months=JAN_MAR) + [entry("2026-04-15", type="credit", code="deposit")]
    assert counts_of(ls, es)["RR008"] == 0


def test_rr008_no_deposit_paid_at_all():
    es = rent_months(deposit=False)
    assert counts_of([lease()], es)["RR008"] == 1


# RR009 ------------------------------------------------------------------------------------

def _moved(extra):
    ls = [lease(move_out="2026-04-01")]
    return run(ls, rent_months(months=JAN_MAR) + extra)


def test_rr009_payment_after_move_out_into_credit():
    an = _moved([entry("2026-05-05", type="payment")])
    (f,) = [f for f in an.findings if f.rule == "RR009"]
    assert f.file == "ledger.csv" and "leaves a credit of $1,000.00" in f.text


def test_rr009_settling_a_final_balance_is_fine():
    es = rent_months(months=JAN_MAR)
    es = [e for e in es if e["date"] != "2026-03-03"]
    an = run([lease(move_out="2026-04-01")], es + [entry("2026-04-20", type="payment")])
    assert [f.rule for f in an.findings] == []


def test_rr009_overpaying_a_final_balance_fires():
    es = [e for e in rent_months(months=JAN_MAR) if e["date"] != "2026-03-03"]
    an = run([lease(move_out="2026-04-01")], es + [entry("2026-04-20", type="payment",
                                                         amount="1200.00")])
    assert [f.rule for f in an.findings] == ["RR009"]


def test_rr009_payment_before_move_out_is_fine():
    assert _moved([entry("2026-03-28", type="payment")]).findings == []


def test_rr009_deposit_return_is_not_a_payment():
    assert _moved([entry("2026-04-20", type="credit", code="deposit")]).findings == []


# RR010 ------------------------------------------------------------------------------------

@pytest.mark.parametrize("over,fires", [
    ({"concession_type": "upfront", "concession_amount": "1000.00"}, False),
    ({"concession_type": "upfront", "concession_amount": "1000.01"}, True),
    ({"concession_type": "upfront", "concession_amount": "2000.00"}, True),
    ({"concession_type": "recurring", "concession_amount": "150.00",
      "concession_months": "6"}, False),
    ({"concession_type": "recurring", "concession_amount": "200.00",
      "concession_months": "6"}, True),
    ({"concession_type": "recurring", "concession_amount": "100.00",
      "concession_months": "10"}, False),
    ({"concession_type": "none"}, False)])
def test_rr010_concession(over, fires):
    assert (counts_of([lease(**over)], rent_months())["RR010"] == 1) is fires


def test_rr010_custom_policy():
    pol = replace(POLICY, concession_max_months=2.0)
    ls = [lease(concession_type="upfront", concession_amount="1500.00")]
    assert counts_of(ls, rent_months(), policy=pol)["RR010"] == 0


# helpers --------------------------------------------------------------------------------

def test_link_leases_and_spans():
    from helpers import UNITS, leases_csv

    ls, _, _ = parse_leases(leases_csv([
        lease(end="2026-03-31"), lease("L2", start="2026-04-01", renewal_of="L1"),
        lease("L3", "U2", move_out="2026-02-15")]), UNITS)
    link_leases(ls)
    a, b, c = ls
    from datetime import date
    assert a.renewed_by == "L2" and a.occ_end == date(2026, 4, 1) and b.occ_end is None
    assert c.occ_end == date(2026, 2, 15)
    assert active_on(b, date(2026, 6, 30)) and not active_on(a, date(2026, 4, 1))
    assert not active_on(c, date(2026, 2, 15)) and active_on(c, date(2026, 2, 14))
    assert span_end(b, date(2026, 6, 30)) == date(2026, 7, 1)


def test_findings_never_name_a_person():
    ls = [lease(end="2026-03-31")]
    es = rent_months() + [entry("2026-03-03", type="late_fee", code="fee", amount="125.00")]
    for f in run(ls, es).findings:
        assert "T0001" not in f.text
