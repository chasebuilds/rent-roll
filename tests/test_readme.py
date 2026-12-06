"""README claims are backed by real output: demo numbers, links, counts and the rule table."""

import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from rent_roll import demo
from rent_roll.analysis import analyze
from rent_roll.loader import (
    REQUIRED_LEASES,
    REQUIRED_LEDGER,
    REQUIRED_ROLL,
    REQUIRED_UNITS,
    load_text,
)
from rent_roll.measures import ALL
from rent_roll.policy import default_policy
from rent_roll.rules import RULES
from rent_roll.values import money

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
FLAT = " ".join(README.split())
POLICY = default_policy()
D = demo.generate()
AN = analyze(load_text(D.units, D.leases, D.ledger, D.roll), POLICY)
T = AN.totals


def test_first_line():
    assert README.splitlines()[0] == "# rent-roll"


def test_badge_line_is_second_block():
    badge = README.split("\n\n")[1]
    assert badge.startswith("[![ci](https://github.com/chasebuilds/rent-roll/actions/"
                            "workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/"
                            "rent-roll/actions)")


def test_top_section_order():
    order = ["**Who it's for:**", "**All data in this repository is synthetic.**",
             "**This is a review tool, not legal or accounting advice.**",
             "![Overview of the rent-roll report, light theme](docs/overview-light.png)",
             "(docs/occupancy-dark.png)",
             "[Live example report](https://chasebuilds.github.io/rent-roll/"
             "example-report.html)", "## What it answers"]
    at = [README.index(s) for s in order]
    assert at == sorted(at)


def test_who_its_for():
    who = README.split("**Who it's for:**")[1].split("\n\n")[0].lower()
    assert "small landlords" in who and "property managers" in who and "rent roll" in who


def test_related_repos_line():
    assert "[ar-aging](https://github.com/chasebuilds/ar-aging)" in README
    assert "[lease-sched](https://github.com/chasebuilds/lease-sched)" in README


def test_framing():
    assert "not a conclusion about a tenant or anyone else" in FLAT
    assert "Outputs never label or characterize a tenant" in FLAT
    assert "not legal or accounting advice" in FLAT


def test_fictional_company_and_properties():
    assert "Synthetic Property Co. (fictional)" in FLAT
    for name, *_ in demo.PROPERTIES:
        assert name in FLAT
    assert "no street addresses" in FLAT and "T0142" in FLAT


def test_feed_claim():
    lease_rows, rows = D.leases.count("\n") - 1, D.ledger.count("\n") - 1
    assert f"{lease_rows} lease rows and {rows:,} ledger rows; {T['data_issues']} rows have a " \
        f"data-quality error and leave the analysis, which keeps {T['leases']} leases and " \
        f"{T['entries']:,} ledger rows" in FLAT


def test_every_rule_fires_exactly_planted():
    found = Counter(i.rule for i in AN.inputs.issues) + Counter(f.rule for f in AN.findings)
    assert dict(found) == demo.PLANTED


def test_occupancy_claim():
    last = AN.monthly[ALL][-1]
    assert f"{T['occupied']} of {T['rentable']} rentable units are occupied on " \
        f"{T['as_of']}, a physical occupancy of {T['physical_pct']:.1f}%" in FLAT
    assert f"Economic occupancy for {AN.months[-1]} is {last['economic_pct']:.1f}%" in FLAT


def test_gpr_claim():
    assert f"Over {AN.months[0]} to {AN.months[-1]}, gross potential rent was " \
        f"{money(T['window_gpr'])} and rent collected {money(T['window_collected'])}" in FLAT


def test_story_claim_is_the_story_text():
    assert AN.story["text"] in FLAT


def test_balance_claim():
    assert f"{money(T['open'])} is open on {T['leases_open']} leases" in FLAT
    assert T["open"] == T["past_due"] and "all of it past due" in FLAT
    assert f"{money(T['buckets'][-1])} of it is over 90 days old" in FLAT
    assert f"Credit balances come to {money(T['credit'])}: {money(T['credit_current'])} on " \
        f"current leases (prepaid rent) and {money(T['credit_former'])} on former leases" in FLAT


def test_held_renewals_claim():
    for name in ("Birchwood Commons", "Cedar Row Flats"):
        mine = [s for s in AN.renewals["signed"] if s["property"] == name]
        below = sum(s["below_market"] for s in mine)
        assert f"{name} {below} of {len(mine)}" in FLAT


def test_findings_claim():
    assert f"{T['review_findings']} review findings on {T['leases_with_findings']} leases" \
        in FLAT


def test_planted_sentence_matches_generator():
    p = demo.PLANTED
    assert all(p[f"DQ00{n}"] == 2 for n in range(1, 7))
    for n in range(1, 11):
        rule = f"RR{n:03d}"
        assert f"`{rule}` {p[rule]}" in FLAT, rule


def test_demo_span_claim():
    assert "ledger from 2024-11-01, rent roll as of 2026-10-31, 108 units at three " \
        "properties" in FLAT
    assert demo.LEDGER_START.isoformat() == "2024-11-01" and T["units"] == 108


def _collected():
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(
        p for p in (str(ROOT / "src"), os.environ.get("PYTHONPATH")) if p)}
    r = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p",
                        "no:cacheprovider", str(ROOT / "tests")], capture_output=True, text=True,
                       cwd=ROOT, check=False, env=env)
    m = re.search(r"(\d+) tests? collected", r.stdout)
    assert m, r.stdout[-500:]
    return int(m.group(1))


def test_test_count_line_form_and_truth():
    m = re.search(r"- (\d+) tests \(the suite collects (\d+) when this was written\), ruff "
                  r"clean\.", README)
    assert m and m.group(1) == m.group(2)
    stated = int(m.group(1))
    assert stated >= 700 and _collected() == stated


@pytest.mark.parametrize("rid", list(RULES))
def test_rule_table_matches_rules(rid):
    m = re.search(rf"\| {rid} \| (\w+) \| (.+?) \|", README)
    assert m and m.group(1) == RULES[rid].severity


def test_rule_ranges_stated():
    assert "`RR001` to `RR010`" in FLAT and "`DQ001` to `DQ006`" in FLAT


@pytest.mark.parametrize("cmd", ["demo", "check", "report", "policy", "rules"])
def test_quickstart_commands_exist(cmd):
    assert f"rent-roll {cmd}" in README


@pytest.mark.parametrize("name", ["units.csv", "leases.csv", "ledger.csv", "rent_roll.csv",
                                  "policy.toml", "out/report.html", "out/findings.csv"])
def test_committed_example_paths_exist(name):
    assert (ROOT / "examples" / "demo" / name).exists()


@pytest.mark.parametrize("col", sorted(set(REQUIRED_UNITS + REQUIRED_LEASES + REQUIRED_LEDGER
                                           + REQUIRED_ROLL)))
def test_readme_input_columns_match_the_loader(col):
    section = README.split("## Input")[1].split("## Definitions")[0]
    assert col in section


@pytest.mark.parametrize("term", [
    "rentable unit", "occupied", "physical occupancy", "gross potential rent",
    "economic occupancy", "vacancy loss", "non-revenue units", "loss to lease", "concessions",
    "uncollected", "proration", "payment application", "aging", "expiration ladder", "renewal",
    "days vacant", "concession burn-off", "story"])
def test_definitions_table_has_term(term):
    assert f"| {term} |" in README


@pytest.mark.parametrize("key,val", [("grace_days", 5), ("ladder_months", 12),
                                     ("expiration_max_pct", 20), ("below_market_pct", 5),
                                     ("story_min_drop_pts", 4), ("story_min_physical_pct", 90),
                                     ("concession_max_months", 1)])
def test_definitions_quote_policy_defaults(key, val):
    assert getattr(POLICY, key) == val and f"`{key}` ({val}" in FLAT


@pytest.mark.parametrize("text,value", [
    ("`tolerance` ($1.00)", POLICY.tolerance == 100),
    ("`late_fee_cap` ($75.00)", POLICY.late_fee_cap == 7500),
    ("`late_fee_cap_pct` (10%)", POLICY.late_fee_cap_pct == 10),
    ("`aging_buckets` (30, 60, 90)", POLICY.aging_buckets == (30, 60, 90))])
def test_rule_text_matches_policy(text, value):
    assert text in FLAT and value


def test_proration_method_stated():
    assert "rent times the days occupied in the month over the days in the month" in FLAT


def test_rentable_definition_says_down_and_model_are_excluded():
    assert "leaves down and model units out of its denominator" in FLAT
