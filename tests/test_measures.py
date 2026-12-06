"""Occupancy, economic occupancy parts, loss to lease, ladder, renewals, days vacant, burn-off."""

from dataclasses import replace

import pytest
from helpers import POLICY, entry, lease, rent_months, run

from rent_roll.measures import ALL, PARTS, month_label, window
from rent_roll.values import parse_date


def month(an, prop, m):
    return next(r for r in an.monthly[prop] if r["month"] == m)


BASE = run([lease(rent="950.00")], rent_months(amount="950.00"))


def test_window_is_twelve_months_ending_with_the_as_of_month():
    assert BASE.months == window(parse_date("2026-06-30"), POLICY)
    assert BASE.months[0] == "2025-07" and BASE.months[-1] == "2026-06" and len(BASE.months) == 12


def test_window_follows_policy():
    assert len(window(parse_date("2026-06-30"), replace(POLICY, window_months=6))) == 6


@pytest.mark.parametrize("prop,gpr", [("Test Place", 350000), ("Other Place", 400000),
                                      (ALL, 750000)])
def test_gpr_is_every_unit_at_market(prop, gpr):
    assert all(r["gpr"] == gpr for r in BASE.monthly[prop])


@pytest.mark.parametrize("prop", ["Test Place", "Other Place", ALL])
def test_parts_add_back_to_gpr_exactly(prop):
    for r in BASE.monthly[prop]:
        assert sum(r[k] for k in PARTS) == r["gpr"]


def test_model_unit_is_non_revenue_every_month():
    assert all(r["nonrev"] >= 160000 for r in BASE.monthly["Other Place"])


def test_down_unit_is_non_revenue_only_while_down():
    assert month(BASE, "Other Place", "2026-03")["nonrev"] == 280000
    assert month(BASE, "Other Place", "2026-04")["nonrev"] == 160000


def test_rentable_days_leave_out_down_and_model():
    r = month(BASE, "Other Place", "2026-03")
    assert r["unit_days"] == 93 and r["rentable_days"] == 31


def test_loss_to_lease_in_a_full_month():
    r = month(BASE, "Test Place", "2026-05")
    assert r["ltl"] == 5000 and r["collected"] == 95000 and r["vacancy"] == 250000


def test_physical_occupancy_by_days():
    r = month(BASE, "Test Place", "2026-05")
    assert r["occupied_days"] == 31 and r["rentable_days"] == 93
    assert r["physical_pct"] == 33.3


def test_months_before_the_lease_are_vacant():
    r = month(BASE, "Test Place", "2025-10")
    assert r["vacancy"] == 350000 and r["collected"] == 0 and r["physical_pct"] == 0.0


def test_proration_mid_month_move_in():
    ls = [lease(start="2026-06-16")]
    es = [entry("2026-06-16", amount="500.00"), entry("2026-06-16", type="payment",
                                                      amount="500.00")]
    r = month(run(ls, es), "Test Place", "2026-06")
    assert r["occupied_days"] == 15 and r["ltl"] == 0 and r["collected"] == 50000
    assert r["vacancy"] == 50000 + 100000 + 150000


def test_concessions_and_uncollected():
    es = rent_months(months=("2026-01", "2026-02", "2026-03", "2026-04", "2026-05"))
    es += [entry("2026-06-01"), entry("2026-06-01", type="credit", amount="100.00"),
           entry("2026-06-04", type="payment", amount="600.00")]
    r = month(run([lease()], es), "Test Place", "2026-06")
    assert r["concessions"] == 10000 and r["collected"] == 60000 and r["uncollected"] == 30000
    assert r["economic_pct"] == round(100 * 60000 / 350000, 1)


def test_uncollected_is_the_newest_month_under_oldest_first():
    es = rent_months()
    es = [e for e in es if e["date"] != "2026-03-03"]
    an = run([lease()], es)
    assert month(an, "Test Place", "2026-03")["uncollected"] == 0
    assert month(an, "Test Place", "2026-06")["uncollected"] == 100000


def test_snapshot():
    snap = {s["property"]: s for s in BASE.snapshot}
    assert snap["Test Place"]["rentable"] == 3 and snap["Test Place"]["occupied"] == 1
    assert snap["Other Place"]["non_revenue"] == 1 and snap["Other Place"]["rentable"] == 2
    assert snap[ALL]["physical_pct"] == 20.0


def test_snapshot_on_a_down_day():
    an = run([lease()], rent_months(months=("2026-01", "2026-02", "2026-03")),
             as_of="2026-03-15")
    snap = {s["property"]: s for s in an.snapshot}
    assert snap["Other Place"]["rentable"] == 1 and snap["Other Place"]["non_revenue"] == 2


def test_loss_to_lease_by_unit_and_plan():
    assert BASE.ltl_units == [{"unit": "U1", "property": "Test Place", "floor_plan": "1x1",
                               "lease": "L1", "market": 100000, "rent": 95000, "ltl": 5000,
                               "ltl_pct": 5.0, "below_market": False}]
    (g,) = BASE.ltl_plans
    assert g["units"] == 1 and g["ltl"] == 5000 and g["ltl_pct"] == 5.0


@pytest.mark.parametrize("rent,below", [("950.00", False), ("949.99", True),
                                        ("1050.00", False)])
def test_below_market_edge(rent, below):
    an = run([lease(rent=rent)], rent_months(amount=rent))
    assert an.ltl_units[0]["below_market"] is below


def _ladder_case():
    ls = [lease(end="2026-09-30"), lease("L2", "U4", "T0002", rent="1200.00",
                                         end="2027-03-31")]
    es = rent_months() + rent_months("L2", amount="1200.00")
    return run(ls, es)


def test_ladder_counts_and_warning():
    an = _ladder_case()
    rows = {r["property"]: r for r in an.ladder["rows"]}
    tp = {c["month"]: c for c in rows["Test Place"]["months"]}
    assert an.ladder["months"][0] == "2026-07" and len(an.ladder["months"]) == 12
    assert tp["2026-09"]["leases"] == 1 and tp["2026-09"]["pct"] == 33.3 and tp["2026-09"]["warn"]
    op = {c["month"]: c for c in rows["Other Place"]["months"]}
    assert op["2027-03"]["pct"] == 50.0 and op["2027-03"]["warn"]
    assert {(w["property"], w["month"]) for w in an.ladder["warnings"]} == {
        ("Test Place", "2026-09"), ("Other Place", "2027-03")}


def test_ladder_all_row_never_warns_and_counts_past_end():
    ls = [lease(end="2026-03-31", month_to_month="y")]
    an = run(ls, rent_months())
    rows = {r["property"]: r for r in an.ladder["rows"]}
    assert rows["Test Place"]["past_end"] == 1 and not any(
        c["warn"] for c in rows[ALL]["months"])


def test_ladder_leaves_out_a_lease_whose_renewal_is_already_signed():
    """L1 ends 2026-09-30 but its renewal L2 is signed and starts 2026-10-01: nothing expires."""
    ls = [lease(end="2026-09-30"),
          lease("L2", start="2026-10-01", end="2027-09-30", renewal_of="L1")]
    an = run(ls, rent_months())
    tp = next(r for r in an.ladder["rows"] if r["property"] == "Test Place")
    assert sum(c["leases"] for c in tp["months"]) == 0 and tp["renewed"] == 1
    assert an.ladder["warnings"] == []


def test_credit_balances_split_current_and_former_leases():
    """A credit left on a former lease is money to refund, not a prepayment; keep it apart."""
    ls = [lease(end="2026-03-31", move_out="2026-04-01"), lease("L2", "U2", "T0002")]
    es = (rent_months(months=("2026-01", "2026-02", "2026-03"))
          + [entry("2026-05-10", "L1", "payment", "rent", "400.00")]
          + rent_months("L2") + [entry("2026-06-28", "L2", "payment", "rent", "1000.00")])
    t = run(ls, es).totals
    assert t["credit_former"] == 40000 and t["credit_current"] == 100000
    assert t["credit"] == t["credit_current"] + t["credit_former"]


def test_ladder_limit_from_policy():
    an = run([lease(end="2026-09-30")], rent_months(), policy=replace(
        POLICY, expiration_max_pct=50))
    assert an.ladder["warnings"] == []


def test_renewals_table_and_signed():
    ls = [lease(end="2026-02-28"), lease("L2", start="2026-03-01", rent="1030.00",
                                         renewal_of="L1"),
          lease("L3", "U2", "T0002", end="2026-03-31", move_out="2026-04-01"),
          lease("L4", "U3", "T0003", rent="1500.00", end="2026-04-30", month_to_month="y")]
    es = (rent_months(months=("2026-01", "2026-02"))
          + rent_months("L2", months=("2026-03", "2026-04", "2026-05", "2026-06"),
                        amount="1030.00", deposit=False)
          + [entry("2026-03-01", "L1", "credit", "deposit"),
             entry("2026-03-01", "L2", "payment", "deposit")]
          + rent_months("L3", months=("2026-01", "2026-02", "2026-03"))
          + rent_months("L4", amount="1500.00"))
    an = run(ls, es)
    t = an.renewals["table"]
    assert t[("Test Place", "2026-02")]["renewed"] == 1
    assert t[("Test Place", "2026-03")]["moved_out"] == 1
    assert t[("Test Place", "2026-04")]["month_to_month"] == 1
    assert t[(ALL, "2026-02")]["ended"] == 1
    (s,) = an.renewals["signed"]
    assert s["lease"] == "L2" and s["change_pct"] == 3.0 and s["vs_market_pct"] == 3.0
    assert not s["below_market"] and an.findings == []


def test_days_vacant_between_leases():
    ls = [lease(end="2026-02-28", move_out="2026-03-01"),
          lease("L2", tenant="T0002", start="2026-03-21")]
    es = (rent_months(months=("2026-01", "2026-02"))
          + [entry("2026-03-21", "L2", amount="354.84"),
             entry("2026-03-21", "L2", "payment", amount="354.84")]
          + rent_months("L2", months=("2026-04", "2026-05", "2026-06"), deposit=False))
    an = run(ls, es)
    (t,) = an.vacancy["turns"]
    assert t["days"] == 20 and t["down_days"] == 0
    tp = {v["property"]: v for v in an.vacancy["by_property"]}
    assert tp["Test Place"]["avg_days"] == 20.0 and tp["Other Place"]["avg_days"] is None


def test_days_vacant_leave_out_down_days():
    ls = [lease(unit="U5", rent="1200.00", end="2026-02-19", move_out="2026-02-20"),
          lease("L2", "U5", "T0002", rent="1200.00", start="2026-04-10")]
    es = (rent_months(months=("2026-01",), amount="1200.00")
          + [entry("2026-02-01", amount="814.29"),
             entry("2026-02-02", type="payment", amount="814.29"),
             entry("2026-04-10", "L2", amount="840.00"),
             entry("2026-04-10", "L2", "payment", amount="840.00")]
          + rent_months("L2", months=("2026-05", "2026-06"), amount="1200.00",
                        deposit=False))
    (t,) = run(ls, es).vacancy["turns"]
    assert t["down_days"] == 31 and t["days"] == 49 - 31


def test_burnoff_schedule():
    ls = [lease(start="2026-03-01", concession_type="recurring", concession_amount="100.00",
                concession_months="6")]
    an = run(ls, rent_months(months=("2026-03", "2026-04", "2026-05", "2026-06")))
    b = {r["month"]: r for r in an.burnoff["months"]}
    assert b["2026-07"]["running"] == 10000 and b["2026-08"]["running"] == 10000
    assert b["2026-09"]["burning_off"] == 1 and b["2026-09"]["burn_dollars"] == 10000
    assert b["2026-09"]["running"] == 0 and an.burnoff["now"] == 10000
    assert an.burnoff["leases"][0]["burns_off"] == "2026-09"


def test_burnoff_skips_finished_concessions():
    ls = [lease(concession_type="recurring", concession_amount="100.00",
                concession_months="3")]
    assert run(ls, rent_months()).burnoff["leases"] == []


def test_aging_rows():
    es = [e for e in rent_months() if e["date"] != "2026-06-03"]
    (r,) = run([lease()], es).aging
    assert r["status"] == "current" and r["open"] == 100000 and r["buckets"][0] == 100000
    assert r["tenant"] == "T0001" and r["past_due"] == 100000


def test_month_label():
    assert month_label("2026-03") == "Mar 2026"
