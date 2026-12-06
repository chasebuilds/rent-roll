"""The generator: exact planted counts on every seed, realistic noise, and the story found."""

import csv
import io
import re
from collections import Counter
from functools import lru_cache

import pytest
from helpers import POLICY

from rent_roll import demo
from rent_roll.analysis import analyze
from rent_roll.loader import load_text
from rent_roll.rules import RULES
from rent_roll.values import parse_cents

SEEDS = [demo.SEED, 1, 2, 3, 4]


@lru_cache(maxsize=8)
def analysis(seed):
    d = demo.generate(seed)
    return analyze(load_text(d.units, d.leases, d.ledger, d.roll), POLICY)


def found(seed):
    an = analysis(seed)
    return Counter(f.rule for f in an.inputs.issues) + Counter(f.rule for f in an.findings)


def table(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_planted_covers_every_rule():
    assert set(demo.PLANTED) == set(RULES)


@pytest.mark.parametrize("seed", SEEDS)
def test_every_property_has_below_market_renewals_and_the_story_one_most(seed):
    """Renewals under market happen everywhere, not only at the story property."""
    signed = analysis(seed).renewals["signed"]
    share, pooled = {}, [0, 0]
    for name, *_ in demo.PROPERTIES:
        mine = [s for s in signed if s["property"] == name]
        below = sum(s["below_market"] for s in mine)
        assert below >= 1, name
        share[name] = below / len(mine)
        if name != demo.STORY_PROPERTY:
            pooled[0] += below
            pooled[1] += len(mine)
    story = share.pop(demo.STORY_PROPERTY)
    assert 0.1 <= pooled[0] / pooled[1] <= 0.35 and max(share.values()) <= 0.4, share
    assert story > max(share.values()) + 0.2, (story, share)
    depths = {s["vs_market_pct"] for s in signed if s["below_market"]
              and s["property"] != demo.STORY_PROPERTY}
    assert len(depths) >= 3, depths  # held renewals vary in depth


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("rule", list(RULES))
def test_rule_fires_exactly_its_planted_count(seed, rule):
    assert found(seed)[rule] == demo.PLANTED[rule]


@pytest.mark.parametrize("seed", SEEDS)
def test_nothing_else_fires(seed):
    assert dict(found(seed)) == demo.PLANTED


@pytest.mark.parametrize("seed", SEEDS)
def test_story_finds_the_pricing_property(seed):
    s = analysis(seed).story
    assert s and s["pricing"]["property"] == demo.STORY_PROPERTY
    assert s["pricing"]["drop_pts"] >= POLICY.story_min_drop_pts
    assert s["pricing"]["min_physical_pct"] >= POLICY.story_min_physical_pct


def test_main_seed_finds_the_expiration_cluster_elsewhere():
    s = analysis(demo.SEED).story
    assert s["expiring"]["property"] == demo.LEASEUP_PROPERTY and not s["expiring"][
        "same_property"]


@pytest.mark.parametrize("seed", SEEDS)
def test_story_is_not_a_straight_line(seed):
    rows = analysis(seed).monthly[demo.STORY_PROPERTY]
    steps = [b["economic_pct"] - a["economic_pct"] for a, b in zip(rows, rows[1:],
                                                                  strict=False)]
    assert len({round(s, 1) for s in steps}) > 5 and any(s > 0 for s in steps)


def test_generation_is_deterministic():
    a, b = demo.Gen(7), demo.Gen(7)
    a.run()
    b.run()
    assert [(r.day, r.lease, r.type, r.amount) for r in a.rows] == [
        (r.day, r.lease, r.type, r.amount) for r in b.rows]


def test_seeds_differ():
    assert demo.generate(1).ledger != demo.generate(2).ledger


D = demo.generate()
UNITS, LEASES, LEDGER, ROLL = (table(D.units), table(D.leases), table(D.ledger),
                               table(D.roll))


def test_sizes():
    assert len(UNITS) == 108 and len({u["property"] for u in UNITS}) == 3
    assert len(LEASES) > 150 and len(LEDGER) > 4000 and len(ROLL) == 109


def test_property_names_are_the_fictional_ones():
    assert {u["property"] for u in UNITS} == {p[0] for p in demo.PROPERTIES}


def test_tenant_ids_are_synthetic():
    assert all(re.fullmatch(r"T\d{4}", r["tenant"]) for r in LEASES)
    assert all(re.fullmatch(r"(T\d{4})?", r["tenant"]) for r in ROLL)


def test_amounts_are_plain_cents():
    for r in LEDGER:
        if r["amount"] != "1O5.00":
            assert re.fullmatch(r"\d+\.\d{2}", r["amount"]), r


def test_a_model_and_down_units():
    st = Counter(u["status"] for u in UNITS)
    assert st["model"] == 1 and 1 <= st["down"] <= len(demo.DOWN_UNITS)
    for u in UNITS:
        if u["status"] == "down":
            assert u["status_from"] < u["status_to"] < "2026-10-31"


def test_as_of_date():
    assert {r["as_of"] for r in ROLL} == {"2026-10-31"}


def _types(lease_ids=None):
    return Counter((r["type"], r["code"]) for r in LEDGER
                   if lease_ids is None or r["lease"] in lease_ids)


def test_noise_nsf_and_repay():
    t = _types()
    assert t[("nsf", "rent")] >= 3 and t[("charge", "fee")] >= 3


def test_noise_late_fees_and_partial_payments():
    assert _types()[("late_fee", "fee")] > 20
    by = Counter((r["lease"], r["date"][:7]) for r in LEDGER if r["type"] == "payment"
                 and r["code"] == "rent")
    assert sum(1 for v in by.values() if v >= 2) > 10


def test_noise_prepayments():
    rent_days = {(r["lease"], r["date"][:7]) for r in LEDGER if r["type"] == "charge"
                 and r["code"] == "rent"}
    early = [r for r in LEDGER if r["type"] == "payment" and r["code"] == "rent"
             and int(r["date"][8:]) >= 25 and (r["lease"], r["date"][:7]) in rent_days]
    assert len(early) > 5


def test_noise_mid_month_moves_with_proration():
    mid = [r for r in LEASES if r["move_in"] and not r["move_in"].endswith("-01")]
    assert len(mid) > 40
    odd = [r for r in LEDGER if r["type"] == "charge" and r["code"] == "rent"
           and r["date"][8:] != "01"]
    assert len(odd) > 40


def test_proration_method_on_a_real_move_in():
    rows = {r["lease"]: r for r in LEASES}
    from rent_roll.values import days_in, share
    checked = 0
    for r in LEDGER:
        if r["type"] == "charge" and r["code"] == "rent" and r["date"][8:] != "01" \
                and r["lease"] in rows and rows[r["lease"]]["move_in"] == r["date"]:
            x = rows[r["lease"]]
            m = r["date"][:7]
            days = days_in(m) - int(r["date"][8:]) + 1
            assert parse_cents(r["amount"]) == share(parse_cents(x["rent"]), days, days_in(m))
            checked += 1
    assert checked > 20


def test_noise_month_to_month_and_renewals():
    assert sum(1 for r in LEASES if r["month_to_month"] == "y") >= 3
    renewals = [r for r in LEASES if r["renewal_of"]]
    assert len(renewals) > 30
    by = {r["lease"]: r for r in LEASES}
    changes = {round(parse_cents(r["rent"]) / parse_cents(by[r["renewal_of"]]["rent"]), 3)
               for r in renewals if r["renewal_of"] in by}
    assert len(changes) > 15


def test_noise_settled_and_unsettled_final_balances():
    an = analysis(demo.SEED)
    former = [r for r in an.aging if r["status"] == "former" and r["open"]]
    assert former and an.totals["former_open"] > 0


def test_concessions_present_and_recurring_at_the_story_property():
    units = {u["unit"]: u["property"] for u in UNITS}
    rec = [r for r in LEASES if r["concession_type"] == "recurring"]
    assert sum(1 for r in rec if units.get(r["unit"]) == demo.STORY_PROPERTY) >= 8


def test_planted_rows_are_flagged_where_planted():
    an = analysis(demo.SEED)
    files = Counter((i.file, i.rule) for i in an.inputs.issues)
    assert files[("leases.csv", "DQ001")] == 1 and files[("ledger.csv", "DQ001")] == 1
    assert files[("leases.csv", "DQ002")] == 1 and files[("rent_roll.csv", "DQ002")] == 1
    assert files[("ledger.csv", "DQ006")] == 2


def test_write_demo_inputs_only(tmp_path):
    files = demo.write_demo(tmp_path, inputs_only=True)
    assert sorted(p.name for p in files) == ["leases.csv", "ledger.csv", "policy.toml",
                                             "rent_roll.csv", "units.csv"]
    assert not (tmp_path / "out").exists()


def test_plant_error_when_too_few_candidates():
    g = demo.Gen(1)
    with pytest.raises(demo.PlantError):
        g.pick([], 1, "nothing")
