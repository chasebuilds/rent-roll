"""The policy file: defaults, validation and aging buckets."""

import pytest

from rent_roll.policy import (
    POLICY_TOML,
    PolicyError,
    default_policy,
    load_policy,
    load_policy_text,
)

P = default_policy()


@pytest.mark.parametrize("key,val", [
    ("grace_days", 5), ("late_fee_cap", 7500), ("late_fee_cap_pct", 10.0),
    ("aging_buckets", (30, 60, 90)), ("tolerance", 100), ("concession_max_months", 1.0),
    ("below_market_pct", 5.0), ("ladder_months", 12), ("expiration_max_pct", 20.0),
    ("window_months", 12), ("story_min_drop_pts", 4.0), ("story_min_physical_pct", 90.0)])
def test_defaults(key, val):
    assert getattr(P, key) == val


def test_policy_text_says_it_is_an_example_and_not_advice():
    flat = " ".join(POLICY_TOML.split())
    assert "LOCAL POLICY EXAMPLES" in flat and "not legal or accounting advice" in flat
    assert "Synthetic Property Co. (fictional)" in flat


def test_bucket_names():
    assert P.bucket_names() == ["0-30", "31-60", "61-90", "over 90"]


@pytest.mark.parametrize("age,bucket", [(0, 0), (30, 0), (31, 1), (60, 1), (61, 2), (90, 2),
                                        (91, 3), (400, 3)])
def test_bucket_of(age, bucket):
    assert P.bucket_of(age) == bucket


def test_custom_buckets():
    p = load_policy_text("[policy]\naging_buckets = [15, 45]\n")
    assert p.bucket_names() == ["0-15", "16-45", "over 45"] and p.bucket_of(46) == 2


def _bad(body):
    with pytest.raises(PolicyError):
        load_policy_text("[policy]\n" + body + "\n")


@pytest.mark.parametrize("body", [
    "grace_days = -1", "grace_days = 1.5", "grace_days = true", 'late_fee_cap = "abc"',
    'late_fee_cap = "-5.00"', "late_fee_cap = 1.5", "late_fee_cap_pct = 101",
    "late_fee_cap_pct = -1", "aging_buckets = []", "aging_buckets = [30, 30]",
    "aging_buckets = [60, 30]", "aging_buckets = [0, 30]", 'aging_buckets = ["30"]',
    "aging_buckets = 30", 'tolerance = "x"', "concession_max_months = -1",
    "below_market_pct = 200", "ladder_months = 0", "expiration_max_pct = 0",
    "window_months = 3", "story_min_drop_pts = 0", "story_min_physical_pct = 101",
    'story_min_physical_pct = "90"'])
def test_rejects(body):
    _bad(body)


def test_policy_must_be_a_table():
    with pytest.raises(PolicyError):
        load_policy_text('policy = "x"\n')


def test_bad_toml():
    with pytest.raises(PolicyError, match="not valid TOML"):
        load_policy_text("[policy\n")


def test_missing_file(tmp_path):
    with pytest.raises(PolicyError, match="cannot read"):
        load_policy(tmp_path / "nope.toml")


def test_load_from_file(tmp_path):
    f = tmp_path / "p.toml"
    f.write_text('[policy]\nname = "Mine"\ngrace_days = 3\n', encoding="utf-8")
    p = load_policy(f)
    assert p.name == "Mine" and p.grace_days == 3 and p.late_fee_cap == 7500


def test_none_is_default():
    assert load_policy(None) == P


def test_empty_file_gives_defaults():
    p = load_policy_text("")
    assert p.grace_days == 5 and p.name == "local policy"


def test_amount_as_integer_text():
    assert load_policy_text("[policy]\nlate_fee_cap = 50\n").late_fee_cap == 5000
