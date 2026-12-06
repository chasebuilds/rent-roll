"""The story finder: patterns the measures show, found by plain rules, never named in advance.

1. Pricing: the property whose economic occupancy fell most, first three months of the window
   against the last three, by at least story_min_drop_pts points, while its physical occupancy
   stayed at or above story_min_physical_pct in every month, and where the rise in concessions
   and loss to lease (as shares of GPR) covers at least half of the fall.
2. Expirations: the largest expiration ladder month over expiration_max_pct of a property's
   rentable units, with that property's own economic occupancy change for contrast.
"""

from __future__ import annotations

from typing import Any

from rent_roll.measures import ALL
from rent_roll.policy import Policy
from rent_roll.values import pct


def _p(v: float) -> str:
    return f"{v:.1f}%"


def _share(rows: list[dict[str, Any]], key: str) -> float:
    return pct(sum(r[key] for r in rows), sum(r["gpr"] for r in rows))


def trend(rows: list[dict[str, Any]]) -> dict[str, Any]:
    head, tail = rows[:3], rows[-3:]
    out: dict[str, Any] = {"first_months": [r["month"] for r in head],
                           "last_months": [r["month"] for r in tail],
                           "min_physical_pct": min(r["physical_pct"] for r in rows)}
    for key in ("collected", "concessions", "ltl", "vacancy", "uncollected"):
        a, b = _share(head, key), _share(tail, key)
        out[key] = {"first": a, "last": b, "change": round(b - a, 1) + 0.0}
    out["drop_pts"] = round(out["collected"]["first"] - out["collected"]["last"], 1) + 0.0
    return out


def find_story(monthly: dict[str, list[dict[str, Any]]], ladder: dict[str, Any],
               renewals: dict[str, Any], pol: Policy) -> dict[str, Any] | None:
    trends = {p: trend(rows) for p, rows in monthly.items() if p != ALL and len(rows) >= 6}
    pricing = None
    for p, t in sorted(trends.items(), key=lambda kv: (-kv[1]["drop_pts"], kv[0])):
        lift = t["concessions"]["change"] + t["ltl"]["change"]
        if (t["drop_pts"] >= pol.story_min_drop_pts
                and t["min_physical_pct"] >= pol.story_min_physical_pct
                and lift >= t["drop_pts"] / 2):
            months = renewals["months"]
            half = months[len(months) // 2]
            mine = [s for s in renewals["signed"] if s["property"] == p]
            early = [s for s in mine if s["month"] < half]
            late = [s for s in mine if s["month"] >= half]
            pricing = {"property": p, **t, "lift_pts": round(lift, 1) + 0.0,
                       "half_from": half,
                       "renewals_late": len(late),
                       "below_late": sum(s["below_market"] for s in late),
                       "renewals_early": len(early),
                       "below_early": sum(s["below_market"] for s in early)}
            break
    expiring = None
    warns = sorted(ladder["warnings"], key=lambda w: (-w["pct"], w["property"], w["month"]))
    if warns:
        w = warns[0]
        t = trends.get(w["property"])
        expiring = {**w, "months_over": sum(1 for x in ladder["warnings"]
                                            if x["property"] == w["property"]),
                    "same_property": bool(pricing and pricing["property"] == w["property"]),
                    "econ_first": t["collected"]["first"] if t else None,
                    "econ_last": t["collected"]["last"] if t else None}
    if not pricing and not expiring:
        return None
    parts = []
    if pricing:
        x = pricing
        parts.append(
            f"{x['property']}'s economic occupancy fell from {_p(x['collected']['first'])} to "
            f"{_p(x['collected']['last'])} ({x['first_months'][0]} to {x['first_months'][-1]} "
            f"against {x['last_months'][0]} to {x['last_months'][-1]}) while its physical "
            f"occupancy stayed at or above {_p(x['min_physical_pct'])} in every month. "
            f"Concessions rose from {_p(x['concessions']['first'])} to "
            f"{_p(x['concessions']['last'])} of gross potential rent and loss to lease from "
            f"{_p(x['ltl']['first'])} to {_p(x['ltl']['last'])}; {x['below_late']} of its "
            f"{x['renewals_late']} renewals from {x['half_from']} on were signed more than "
            f"{pol.below_market_pct:g}% below market, against {x['below_early']} of "
            f"{x['renewals_early']} before.")
    if expiring:
        e = expiring
        lead = "Separately, " if pricing and not e["same_property"] else ""
        contrast = ""
        if e["econ_first"] is not None:
            contrast = (f" Its economic occupancy went from {_p(e['econ_first'])} to "
                        f"{_p(e['econ_last'])} over the same months, so this is a question of "
                        "when leases end, not of rent levels.")
        noun = "lease" if e["leases"] == 1 else "leases"
        parts.append(
            f"{lead}{e['property']} has {e['leases']} {noun} ({_p(e['pct'])} of its "
            f"{e['rentable']} rentable units) ending in {e['month']}, over the "
            f"{pol.expiration_max_pct:g}% concentration limit"
            + (f", and {e['months_over'] - 1} other month{'s' if e['months_over'] != 2 else ''}"
               " over it" if e["months_over"] > 1 else "") + "." + contrast)
    return {"pricing": pricing, "expiring": expiring, "text": " ".join(parts)}
