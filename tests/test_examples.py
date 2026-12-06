"""The committed examples are exactly what the generator writes, byte for byte."""

import csv
import json
import re
from pathlib import Path

import pytest

from rent_roll import demo
from rent_roll.cli import main

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "demo"
COMMITTED = sorted(p.relative_to(EX).as_posix() for p in EX.rglob("*") if p.is_file())


def test_expected_files_are_committed():
    assert COMMITTED == ["leases.csv", "ledger.csv", "out/findings.csv", "out/report.html",
                         "out/report.json", "out/report.txt", "policy.toml", "rent_roll.csv",
                         "units.csv"]


@pytest.fixture(scope="module")
def fresh(tmp_path_factory):
    d = tmp_path_factory.mktemp("fresh") / "demo"
    assert main(["demo", str(d)]) == 0
    return d


@pytest.mark.parametrize("name", COMMITTED)
def test_committed_file_matches_regenerated_bytes(fresh, name):
    assert (EX / name).read_bytes() == (fresh / name).read_bytes()


@pytest.mark.parametrize("name", COMMITTED)
def test_no_carriage_returns_in_committed_files(name):
    assert b"\r" not in (EX / name).read_bytes()


@pytest.mark.parametrize("name", COMMITTED)
def test_committed_files_end_with_newline(name):
    assert (EX / name).read_bytes().endswith(b"\n")


def test_docs_report_is_byte_identical_to_the_demo_report():
    assert (ROOT / "docs" / "example-report.html").read_bytes() == \
        (EX / "out" / "report.html").read_bytes()


def test_report_json_parses_and_matches_planted():
    data = json.loads((EX / "out" / "report.json").read_text(encoding="utf-8"))
    for rule, n in demo.PLANTED.items():
        assert data["rules"][rule]["count"] == n
    assert data["tool"] == "rent-roll" and "synthetic" in data["note"].lower()
    assert data["story"]["pricing"]["property"] == demo.STORY_PROPERTY
    assert data["story"]["expiring"]["property"] == demo.LEASEUP_PROPERTY


def _floats(v):
    if isinstance(v, dict):
        for x in v.values():
            yield from _floats(x)
    elif isinstance(v, list):
        for x in v:
            yield from _floats(x)
    elif isinstance(v, float):
        yield v


def test_json_numbers_have_no_float_noise():
    data = json.loads((EX / "out" / "report.json").read_text(encoding="utf-8"))
    for v in _floats(data):
        assert round(v, 2) == v and len(repr(v).split(".")[-1]) <= 2, v


def test_json_money_is_dollars():
    data = json.loads((EX / "out" / "report.json").read_text(encoding="utf-8"))
    all_rows = data["monthly"]["All properties"]
    for r in all_rows:
        assert round(sum(r[k] for k in ("vacancy", "nonrev", "ltl", "concessions",
                                        "uncollected", "collected")), 2) == r["gpr"]
    assert all_rows[0]["gpr"] > 100000


NEG_ZERO = re.compile(r"-\$?0(\.0+)?(?![\d.])")


@pytest.mark.parametrize("name", ["out/report.json", "out/report.txt", "out/report.html",
                                  "out/findings.csv"])
def test_no_negative_zero_anywhere(name):
    m = NEG_ZERO.search((EX / name).read_text(encoding="utf-8"))
    assert not m, m.group(0) if m else ""


def test_negative_zero_regex_works():
    assert NEG_ZERO.search("x -0.0 y") and NEG_ZERO.search("-$0.00,") and NEG_ZERO.search("-0%")
    assert not NEG_ZERO.search("-0.05 -$0.01 -10 2026-04-01 rgba(0,0,0,.4)")


def test_findings_csv_lists_every_finding():
    with (EX / "out" / "findings.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == sum(demo.PLANTED.values())
    assert {r["rule"] for r in rows} == set(demo.PLANTED)


def test_policy_example_is_the_built_in_policy():
    from rent_roll.policy import POLICY_TOML

    assert (EX / "policy.toml").read_text(encoding="utf-8") == POLICY_TOML


def test_check_on_committed_files(capsys):
    assert main(["check", str(EX), "--policy", str(EX / "policy.toml")]) == 1
    assert capsys.readouterr().out == (EX / "out" / "findings.csv").read_text(encoding="utf-8")


def test_text_report_on_committed_files(capsys):
    assert main(["report", str(EX / "rent_roll.csv")]) == 0
    assert capsys.readouterr().out == (EX / "out" / "report.txt").read_text(encoding="utf-8")


def test_gitattributes_forces_lf():
    attrs = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "* text=auto eol=lf" in attrs and "*.png binary" in attrs
