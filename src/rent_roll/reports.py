"""Text, JSON and CSV outputs. Money stays in whole cents until it is printed."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from rent_roll import __version__
from rent_roll.analysis import Analysis, rule_counts
from rent_roll.measures import ALL
from rent_roll.model import Finding
from rent_roll.rules import RULES
from rent_roll.story import trend
from rent_roll.values import dollars, money, plain

NOTE = ("All data is synthetic: Synthetic Property Co. (fictional), with tenant ids and no "
        "names. This is a review tool, not legal or accounting advice. Every finding is a "
        "difference in the records to review, not a conclusion about a tenant or anyone else. "
        "Thresholds are local policy examples.")

# Keys whose integer values are cents; JSON prints them as dollars with at most two decimals.
MONEY_KEYS = frozenset((
    "gpr", "vacancy", "nonrev", "ltl", "concessions", "uncollected", "collected", "charged",
    "market", "rent", "open", "past_due", "credit", "balance", "window_gpr",
    "window_collected", "buckets", "former_open", "market_occupied", "concession_running",
    "amount", "running", "burn_dollars", "now", "old_rent", "concession", "dollars"))


def all_findings(an: Analysis) -> list[Finding]:
    return sorted(an.inputs.issues + an.findings, key=lambda f: (f.file, f.line, f.rule))


def property_of(an: Analysis, f: Finding) -> str:
    u = an.inputs.units.get(f.unit)
    return u.property if u else ""


def findings_csv(an: Analysis) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["file", "line", "rule", "severity", "property", "unit", "lease", "field",
                "dollars", "text"])
    for f in all_findings(an):
        w.writerow([f.file, f.line, f.rule, f.severity, property_of(an, f), f.unit, f.lease,
                    f.field, plain(f.dollars), f.text])
    return buf.getvalue()


def to_money(v: Any, key: str = "") -> Any:
    """Turn cents into dollars under the money keys, recursively."""
    if isinstance(v, dict):
        return {k: to_money(x, k) for k, x in v.items()}
    if isinstance(v, list):
        return [to_money(x, key) for x in v]
    if key in MONEY_KEYS and isinstance(v, int) and not isinstance(v, bool):
        return dollars(v)
    return v


def to_json(an: Analysis) -> str:
    counts = rule_counts(an)
    ren = an.renewals
    data: dict[str, Any] = {
        "tool": "rent-roll", "version": __version__, "note": NOTE, "policy": an.policy.name,
        "as_of": an.totals["as_of"], "months": an.months,
        "buckets": an.policy.bucket_names(),
        "totals": an.totals,
        "rules": {r: {"severity": RULES[r].severity, "title": RULES[r].title,
                      "count": counts[r]} for r in RULES},
        "story": an.story, "monthly": an.monthly, "snapshot": an.snapshot,
        "loss_to_lease": {"units": an.ltl_units, "floor_plans": an.ltl_plans},
        "aging": an.aging, "ladder": an.ladder,
        "renewals": {"table": [{"property": p, "month": m, **v}
                               for (p, m), v in ren["table"].items()],
                     "signed": ren["signed"]},
        "days_vacant": an.vacancy, "burnoff": an.burnoff,
        "findings": [{"file": f.file, "line": f.line, "rule": f.rule,
                      "severity": f.severity, "property": property_of(an, f), "unit": f.unit,
                      "lease": f.lease, "field": f.field, "dollars": f.dollars,
                      "text": f.text} for f in all_findings(an)],
    }
    return json.dumps(to_money(data), indent=2, ensure_ascii=False) + "\n"


def _table(headers: list[str], rows: list[list[object]]) -> list[str]:
    cells = [[str(c) for c in r] for r in rows]
    widths = [max(len(h), *(len(r[i]) for r in cells)) if cells else len(h)
              for i, h in enumerate(headers)]
    out = ["  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True)).rstrip()]
    for r in cells:
        out.append("  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip())
    return out


def to_text(an: Analysis) -> str:
    t, pol = an.totals, an.policy
    win = an.monthly[ALL]
    out = [f"rent-roll {__version__}", NOTE, "", f"Policy: {pol.name}",
           f"As of {t['as_of']}: {t['units']} units, {t['rentable']} rentable "
           f"({t['non_revenue']} down or model left out), {t['occupied']} occupied, physical "
           f"occupancy {t['physical_pct']:.1f}%",
           f"Leases {t['leases']} ({t['active_leases']} active), ledger rows {t['entries']}; "
           f"data-quality errors {t['data_issues']} (rows left out), review findings "
           f"{t['review_findings']} on {t['leases_with_findings']} leases",
           f"Window {an.months[0]} to {an.months[-1]}: gross potential rent "
           f"{money(t['window_gpr'])}, rent collected {money(t['window_collected'])}",
           f"Open balance {money(t['open'])} on {t['leases_open']} leases, of which past due "
           f"balance {money(t['past_due'])}; credit balances {money(t['credit'])} "
           f"({money(t['credit_current'])} on current leases, {money(t['credit_former'])} on "
           "former leases)", ""]
    if an.story:
        out += ["Story: " + an.story["text"], ""]
    out.append("Occupancy by month, all properties (economic = rent collected / GPR)")
    out += _table(["month", "physical %", "economic %", "GPR", "vacancy", "non-revenue",
                   "loss to lease", "concessions", "uncollected", "collected"],
                  [[r["month"], f"{r['physical_pct']:.1f}", f"{r['economic_pct']:.1f}",
                    money(r["gpr"]), money(r["vacancy"]), money(r["nonrev"]), money(r["ltl"]),
                    money(r["concessions"]), money(r["uncollected"]), money(r["collected"])]
                   for r in win]) + [""]
    out.append("Economic occupancy by property, first three months against last three")
    out += _table(["property", "first %", "last %", "min physical %", "concessions %",
                   "loss to lease %"],
                  [[p, f"{tr['collected']['first']:.1f}", f"{tr['collected']['last']:.1f}",
                    f"{tr['min_physical_pct']:.1f}",
                    f"{tr['concessions']['first']:.1f} to {tr['concessions']['last']:.1f}",
                    f"{tr['ltl']['first']:.1f} to {tr['ltl']['last']:.1f}"]
                   for p, tr in ((p, trend(rows)) for p, rows in an.monthly.items()
                                 if p != ALL)]) + [""]
    out.append("Aging of open balances (days since the charge date)")
    out += _table(["bucket", "open"], [[b, money(v)] for b, v in zip(
        pol.bucket_names(), t["buckets"], strict=True)]) + [""]
    out.append(f"Expiration ladder, next {pol.ladder_months} months (warning over "
               f"{pol.expiration_max_pct:g}% of rentable units)")
    out += [f"  {w['property']} {w['month']}: {w['leases']} leases, {w['pct']:.1f}% of "
            f"{w['rentable']}" for w in an.ladder["warnings"]] or ["  no month over the limit"]
    out.append("")
    out.append("Findings by rule (a record can carry more than one)")
    counts = rule_counts(an)
    out += _table(["rule", "severity", "count", "title"],
                  [[r, RULES[r].severity, counts[r], RULES[r].title] for r in RULES])
    return "\n".join(out) + "\n"
