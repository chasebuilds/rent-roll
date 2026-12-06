"""The story finder works on numbers, not names: it finds a pricing fall and an expiry cluster."""

from dataclasses import replace
from pathlib import Path

import pytest
from helpers import POLICY

from rent_roll.measures import ALL
from rent_roll.story import find_story, trend

MONTHS = [f"2026-{m:02d}" for m in range(1, 13)]


def rows(conc=(0,) * 12, ltl=(2,) * 12, phys=(97,) * 12, unc=(0,) * 12, vac=(1,) * 12):
    out = []
    for i, m in enumerate(MONTHS):
        gpr = 100000
        parts = {"vacancy": vac[i] * 1000, "nonrev": 0, "ltl": ltl[i] * 1000,
                 "concessions": conc[i] * 1000, "uncollected": unc[i] * 1000}
        out.append({"month": m, "gpr": gpr, **parts,
                    "collected": gpr - sum(parts.values()), "physical_pct": float(phys[i])})
    return out


RAMP = (0, 0, 0, 1, 2, 3, 4, 4, 5, 5, 6, 6)
LTL = (2, 2, 2, 2, 3, 4, 5, 5, 6, 7, 7, 8)
NO_LADDER = {"warnings": []}
REN = {"months": MONTHS, "signed": [
    {"property": "North", "month": "2026-02", "below_market": False},
    {"property": "North", "month": "2026-08", "below_market": True},
    {"property": "North", "month": "2026-09", "below_market": True},
    {"property": "South", "month": "2026-09", "below_market": False}]}


def test_trend_first_and_last_three():
    t = trend(rows(conc=RAMP, ltl=LTL))
    assert t["concessions"]["first"] == 0.0 and t["concessions"]["last"] == 5.7
    assert t["ltl"]["last"] == 7.3 and t["drop_pts"] == 11.0


def test_finds_the_pricing_fall():
    s = find_story({"North": rows(conc=RAMP, ltl=LTL), "South": rows(), ALL: rows()},
                   NO_LADDER, REN, POLICY)
    p = s["pricing"]
    assert p["property"] == "North" and p["below_late"] == 2 and p["renewals_late"] == 2
    assert p["below_early"] == 0 and p["renewals_early"] == 1
    assert s["text"].startswith("North's economic occupancy fell from")
    assert s["expiring"] is None


def test_ignores_a_fall_when_physical_occupancy_also_fell():
    phys = (97, 96, 95, 93, 91, 89, 88, 88, 87, 87, 86, 85)
    s = find_story({"North": rows(conc=RAMP, ltl=LTL, phys=phys)}, NO_LADDER, REN, POLICY)
    assert s is None


def test_ignores_a_fall_from_vacancy_or_collections():
    vac = (1, 1, 1, 2, 4, 6, 8, 9, 10, 10, 11, 12)
    s = find_story({"North": rows(vac=vac)}, NO_LADDER, REN, POLICY)
    assert s is None
    unc = (0, 0, 0, 0, 1, 2, 4, 6, 8, 9, 10, 10)
    assert find_story({"North": rows(unc=unc)}, NO_LADDER, REN, POLICY) is None


def test_small_fall_is_not_a_story():
    s = find_story({"North": rows(conc=(0,) * 9 + (1, 1, 1))}, NO_LADDER, REN, POLICY)
    assert s is None


def test_threshold_comes_from_policy():
    pol = replace(POLICY, story_min_drop_pts=20)
    assert find_story({"North": rows(conc=RAMP, ltl=LTL)}, NO_LADDER, REN, pol) is None


def test_picks_the_largest_fall():
    s = find_story({"North": rows(conc=RAMP, ltl=LTL),
                    "South": rows(conc=tuple(2 * x for x in RAMP), ltl=LTL)},
                   NO_LADDER, REN, POLICY)
    assert s["pricing"]["property"] == "South"


LADDER = {"warnings": [
    {"property": "South", "month": "2027-01", "leases": 9, "rentable": 30, "pct": 30.0},
    {"property": "South", "month": "2027-02", "leases": 7, "rentable": 30, "pct": 23.3},
    {"property": "North", "month": "2027-05", "leases": 7, "rentable": 30, "pct": 23.3}]}


def test_expiration_cluster_told_separately():
    s = find_story({"North": rows(conc=RAMP, ltl=LTL), "South": rows()}, LADDER, REN, POLICY)
    e = s["expiring"]
    assert e["property"] == "South" and e["month"] == "2027-01" and e["months_over"] == 2
    assert not e["same_property"]
    assert "Separately, South has 9 leases (30.0% of its 30 rentable units) ending in " \
        "2027-01" in s["text"] and "and 1 other month over it" in s["text"]
    assert "not of rent levels" in s["text"]


def test_expiration_only():
    s = find_story({"North": rows(), "South": rows()}, LADDER, REN, POLICY)
    assert s["pricing"] is None and s["text"].startswith("South has 9 leases")


def test_story_module_names_no_property():
    src = (Path(__file__).resolve().parents[1] / "src" / "rent_roll" / "story.py").read_text(
        encoding="utf-8")
    for name in ("Alder", "Birchwood", "Cedar"):
        assert name not in src


@pytest.mark.parametrize("key", ["collected", "concessions", "ltl", "vacancy", "uncollected"])
def test_trend_changes_are_never_negative_zero(key):
    t = trend(rows())
    assert str(t[key]["change"]) == "0.0"
