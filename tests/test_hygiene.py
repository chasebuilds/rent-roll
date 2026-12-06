"""Repo hygiene: rental domain only, neutral language about tenants, no em dash, packaging."""

import csv
import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", "build", "dist", "__pycache__", ".pytest_cache", ".ruff_cache", ".venv"}
TEXT_EXT = {".py", ".md", ".toml", ".csv", ".json", ".txt", ".html", ".yml", ".yaml", ".cfg", ""}
EM_DASH = chr(0x2014)
LOCAL_PATH = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]|[\\/](Users|home)[\\/]")


def text_files():
    out = []
    for p in ROOT.rglob("*"):
        if not p.is_file() or any(part in SKIP_DIRS or part.endswith(".egg-info")
                                  for part in p.relative_to(ROOT).parts):
            continue
        if p.suffix in TEXT_EXT or p.name in {"LICENSE", ".gitignore", ".gitattributes"}:
            out.append(p)
    return sorted(out)


FILES = text_files()
ID = {"ids": lambda p: p.relative_to(ROOT).as_posix()}


def test_found_text_files():
    names = {p.name for p in FILES}
    assert {"README.md", "pyproject.toml", "LICENSE", "ci.yml", "findings.csv", "units.csv",
            "leases.csv", "ledger.csv", "rent_roll.csv", "policy.toml", "report.html",
            "report.json", "report.txt", "example-report.html", "_style.py"} <= names


@pytest.mark.parametrize("path", FILES, **ID)
def test_no_em_dash(path):
    assert EM_DASH not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", FILES, **ID)
def test_unix_line_endings(path):
    assert b"\r" not in path.read_bytes()


# Words from the project this repo was cut from. Built in pieces so this file does not trip
# its own check.
OLD_WORDS = [re.compile(x, re.I) for x in (
    "fu" + "el", "fle" + "et", "vehi" + "cle", "telem" + "atics", r"\bm" + r"pg\b",
    "odo" + "meter", "gall" + "on", "dri" + "ver", "merch" + "ant", "tank" + " capacity",
    "fu" + "el_audit", "fu" + "el-audit")]
DOMAIN = [p for p in FILES if p.relative_to(ROOT).parts[0] in ("src", "tests", "docs",
                                                                "examples")
          or p.name == "README.md"]


@pytest.mark.parametrize("path", DOMAIN, **ID)
def test_no_words_from_the_old_domain(path):
    text = path.read_text(encoding="utf-8")
    for rx in OLD_WORDS:
        assert not rx.search(text), (rx.pattern, path.name)


def test_old_word_check_catches_them():
    sample = ("the " + "Fu" + "el card for the " + "fle" + "et " + "vehi" + "cle with "
              + "telem" + "atics and " + "M" + "PG")
    assert sum(bool(rx.search(sample)) for rx in OLD_WORDS) >= 5
    assert not any(rx.search("rent roll tenant ledger lease unit occupancy") for rx in
                   OLD_WORDS)


def test_css_is_free_of_the_old_domain():
    from rent_roll._style import CSS
    from rent_roll.html_report import EXTRA_CSS

    for rx in OLD_WORDS:
        assert not rx.search(CSS + EXTRA_CSS)


# Outputs never characterize a tenant. Built in pieces for the same reason as above.
LABELS = re.compile(r"\b(" + "|".join((
    "dead" + "beat\\w*", "evict\\w*", "delin" + "quen\\w*", "bad " + "tenants?",
    "problem " + "tenants?", "scoff" + "laws?", "free" + "load\\w*", "trouble" + "makers?",
    "deli" + "nquent tenants?", "skip" + "pers?", "non-" + "payers?", "nonpay" + "ers?",
    "irrespon" + "sible", "lia" + "rs?", "chea" + "ts?", "the" + "ft", "fra" + "ud\\w*",
    "sto" + "len", "ste" + "al(?:s|ing)?", "guil" + "ty", "cul" + "prit")) + r")\b", re.I)
SPEAKS = [p for p in FILES if p.relative_to(ROOT).parts[0] in ("src", "docs", "examples")
          or p.name == "README.md"]


@pytest.mark.parametrize("path", SPEAKS, **ID)
def test_no_words_that_label_a_tenant(path):
    m = LABELS.search(path.read_text(encoding="utf-8"))
    assert not m, (m.group(0) if m else "", path.name)


@pytest.mark.parametrize("word", ["dead" + "beat", "Evic" + "tion", "evict" + "ed",
                                  "Delin" + "quent", "delin" + "quency", "bad " + "tenant",
                                  "problem " + "tenants", "Fra" + "ud"])
def test_label_check_catches_them(word):
    assert LABELS.search(f"a {word} here")


def test_label_check_allows_neutral_terms():
    assert not LABELS.search("past due balance, open balance, former lease, uncollected rent, "
                             "bad debt, credit loss, skipped month, stealth")


def test_outputs_frame_findings_as_differences_to_review():
    for name in ("report.txt", "report.html"):
        text = " ".join((ROOT / "examples" / "demo" / "out" / name).read_text(
            encoding="utf-8").split())
        assert "not a conclusion about a tenant or anyone else" in text
        assert "not legal or accounting advice" in text


def test_past_due_wording_is_used():
    assert "past due balance" in (ROOT / "examples" / "demo" / "out" / "report.txt").read_text(
        encoding="utf-8").lower()


PUBLIC = [p for p in FILES
          if p.relative_to(ROOT).parts[0] in ("docs", "examples") or p.name == "README.md"]


@pytest.mark.parametrize("path", PUBLIC, **ID)
def test_no_local_paths_in_public_files(path):
    assert not LOCAL_PATH.search(path.read_text(encoding="utf-8"))


def test_local_path_regex_works():
    assert LOCAL_PATH.search("C:" + chr(92) + "x") and LOCAL_PATH.search("/" + "home" + "/x")
    assert not LOCAL_PATH.search("https://github.com/chasebuilds/rent-roll")


SRC = sorted((ROOT / "src" / "rent_roll").glob("*.py"))


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_no_builtin_hash_or_global_seed(path):
    text = path.read_text(encoding="utf-8")
    assert "hash" + "(" not in text and "random.seed(" not in text


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_stdlib_only_imports(path):
    allowed = set(sys.stdlib_module_names) | {"rent_roll", "__future__"}
    for m in re.finditer(r"^\s*(?:from|import)\s+([A-Za-z_]\w*)",
                         path.read_text(encoding="utf-8"), re.M):
        assert m.group(1) in allowed, m.group(1)


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_source_is_typed_with_future_annotations(path):
    if path.name in ("__init__.py", "__main__.py"):
        pytest.skip("no annotations here")
    assert "from __future__ import annotations" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_functions_have_return_annotations(path):
    text = path.read_text(encoding="utf-8")
    for m in re.finditer(r"^\s*def \w+\((?:[^()]|\([^()]*\))*\)(\s*->)?", text, re.M):
        assert m.group(1), m.group(0)[:60]


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_source_has_a_docstring_or_is_tiny(path):
    text = path.read_text(encoding="utf-8")
    assert text.startswith('"""') or len(text) < 100


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_money_is_never_a_float_in_source(path):
    text = path.read_text(encoding="utf-8")
    assert "float(row" not in text and "Decimal" not in text


def test_generator_uses_an_explicit_seeded_random():
    text = (ROOT / "src" / "rent_roll" / "demo.py").read_text(encoding="utf-8")
    assert "random.Random(seed)" in text
    assert "import time" not in text and "datetime.now" not in text and "today(" not in text


def _rows(name):
    with (ROOT / "examples" / "demo" / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


@pytest.mark.parametrize("name", ["units.csv", "leases.csv", "ledger.csv", "rent_roll.csv"])
def test_demo_has_no_personal_columns(name):
    head = (ROOT / "examples" / "demo" / name).read_text(
        encoding="utf-8").splitlines()[0].lower().split(",")
    for word in ("name", "address", "street", "phone", "email", "dob", "ssn", "birth",
                 "account_number", "routing"):
        assert not any(word in h for h in head), word


def test_tenants_are_synthetic_ids():
    assert all(re.fullmatch(r"T\d{4}", r["tenant"]) for r in _rows("leases.csv"))


def test_property_names_are_the_fictional_ones():
    assert {r["property"] for r in _rows("units.csv")} == {
        "Alder Court", "Birchwood Commons", "Cedar Row Flats"}


def test_no_email_addresses_or_phone_numbers_in_examples():
    email = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
    phone = re.compile(r"\b\d{3}[-.]\d{3}[-.]\d{4}\b")
    for p in PUBLIC:
        if p.suffix == ".html" or p.name == "README.md":
            continue
        text = p.read_text(encoding="utf-8")
        assert not email.search(text) and not phone.search(text), p.name


@pytest.mark.parametrize("path", PUBLIC + SRC, **ID)
def test_no_street_addresses(path):
    rx = re.compile(r"\b\d{1,5} [A-Z][a-z]+ (Street|St|Avenue|Ave|Road|Rd|Drive|Dr|Lane|Ln|"
                    r"Boulevard|Blvd|Court|Ct|Way|Hwy|Place|Pl)\b")
    assert not rx.search(path.read_text(encoding="utf-8")), path.name


def test_fictional_company_named_plainly():
    assert "Synthetic Property Co. (fictional)" in (ROOT / "README.md").read_text(
        encoding="utf-8")


@pytest.fixture(scope="module")
def pyproject():
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_pyproject_script_and_python(pyproject):
    assert pyproject["project"]["scripts"]["rent-roll"] == "rent_roll.cli:main"
    assert pyproject["project"]["requires-python"] == ">=3.11"
    assert pyproject["project"]["dependencies"] == []


def test_pyproject_identity(pyproject):
    assert pyproject["project"]["authors"] == [{"name": "chasebuilds"}]
    assert pyproject["project"]["name"] == "rent-roll"
    assert pyproject["project"]["urls"]["Homepage"] == "https://github.com/chasebuilds/rent-roll"


@pytest.mark.parametrize("word", ["Rent roll", "tenant ledger", "landlords",
                                  "property managers", "occupancy", "loss to lease",
                                  "concessions", "past due", "not legal or accounting advice"])
def test_pyproject_description_is_rental_domain(pyproject, word):
    d = pyproject["project"]["description"]
    assert word in d
    assert not any(rx.search(d) for rx in OLD_WORDS) and not LABELS.search(d)


def test_pyproject_keywords_are_rental_domain(pyproject):
    kw = pyproject["project"]["keywords"]
    assert {"rent-roll", "property-management", "landlord", "tenant-ledger", "rental"} <= set(kw)
    assert not any(rx.search(" ".join(kw)) for rx in OLD_WORDS)


@pytest.mark.parametrize("word", ["rent roll", "tenant ledger", "landlords",
                                  "property managers", "economic occupancy", "loss to lease",
                                  "gross potential rent", "concession", "lease expiration"])
def test_readme_is_rental_domain(word):
    text = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split()).lower()
    assert text.startswith("# rent-roll") and word in text


def test_pytest_config(pyproject):
    ini = pyproject["tool"]["pytest"]["ini_options"]
    assert ini["pythonpath"] == ["src"] and ini["testpaths"] == ["tests"]


def test_ruff_config(pyproject):
    assert {"build", "dist"} <= set(pyproject["tool"]["ruff"]["extend-exclude"])
    assert pyproject["tool"]["ruff"]["target-version"] == "py311"


def test_license_text():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("MIT License") and "Copyright (c) 2026 chasebuilds" in text


def test_ci_workflow():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for s in ("ubuntu-latest", "windows-latest", '"3.11"', '"3.14"', "actions/checkout@v7",
              "actions/setup-python@v7", "contents: read", "ruff check .", "pytest"):
        assert s in ci, s


def test_gitignore_covers_caches():
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for s in (".venv/", "__pycache__/", ".pytest_cache/", ".ruff_cache/", "*.egg-info/"):
        assert s in text


def test_gitattributes_normalizes_line_endings():
    assert "text=auto eol=lf" in (ROOT / ".gitattributes").read_text(encoding="utf-8")


def test_version_matches(pyproject):
    from rent_roll import __version__

    assert pyproject["project"]["version"] == __version__


def test_readme_urls_are_allowlisted():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for url in re.findall(r"https?://[^\s)\]>\"'`]+", text):
        assert url.startswith(("https://github.com/chasebuilds/", "https://img.shields.io/",
                               "https://chasebuilds.github.io/")), url


def test_docs_folder_contents():
    names = sorted(p.name for p in (ROOT / "docs").iterdir())
    assert names == ["example-report.html", "occupancy-dark.png", "overview-light.png"]
