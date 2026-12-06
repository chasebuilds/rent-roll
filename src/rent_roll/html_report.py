"""Self-contained HTML report: inline SVG charts, tabs, light and dark, no external assets.

Tabs are chosen with a ?tab= query (and ?theme=light or dark), never a #hash, so a link or a
headless screenshot can open any tab directly. Every chart prints its values or marks its
series with shapes and line styles as well as colour, and sits in its own horizontal scroller.
"""

from __future__ import annotations

from html import escape
from typing import Any

from rent_roll import __version__
from rent_roll._style import CSS as BASE_CSS
from rent_roll.analysis import Analysis, rule_counts
from rent_roll.measures import ALL
from rent_roll.reports import NOTE, all_findings, property_of
from rent_roll.rules import DATA_RULES, REVIEW_RULES, RULES
from rent_roll.story import trend
from rent_roll.values import money, num

TABS = (("overview", "Overview"), ("occupancy", "Occupancy"), ("lease", "Loss to lease"),
        ("balances", "Balances"), ("leases", "Leases"), ("findings", "Findings"),
        ("data", "Data quality"))

EXTRA_CSS = """
.ln.dash{stroke-dasharray:6 4}.ln.dot{stroke-dasharray:2 3}
.mk0{fill:var(--accent)}.mk1{fill:var(--blue)}.mk2{fill:var(--ok)}.mk3{fill:var(--warn)}
.vtabs{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px}
.vtabs button{border:1px solid var(--edge);background:var(--pill);color:var(--ink);
border-radius:999px;padding:4px 12px;font:inherit;font-size:12px;cursor:pointer}
.vtabs button.on{background:var(--pill-on);color:var(--pill-on-ink)}
.callout{border-left:4px solid var(--accent);padding:8px 14px;margin:0 0 14px;font-size:14px}
.chart{overflow-x:auto}.chart svg{display:block;min-width:640px;max-width:860px}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,640px),1fr));gap:16px}
.two>div{min-width:0}
.two h3,.chartbox h3{font-size:14px;margin:0 0 8px}
.tile .n{font-size:12px;color:var(--muted);margin-top:4px}
"""

JS = """
(function(){
var p=new URLSearchParams(location.search),t=p.get('theme');
if(t==='dark'||t==='light'){document.documentElement.setAttribute('data-theme',t);}
var tabs=%TABS%;
function show(id){if(tabs.indexOf(id)<0)id='overview';
tabs.forEach(function(x){var s=document.getElementById(x);if(s)s.hidden=(x!==id);
var a=document.querySelector('nav a[data-tab="'+x+'"]');if(a)a.classList.toggle('on',x===id);});}
document.querySelectorAll('nav a[data-tab]').forEach(function(a){
a.addEventListener('click',function(ev){ev.preventDefault();var id=a.getAttribute('data-tab');
var q=new URLSearchParams(location.search);q.set('tab',id);
history.replaceState(null,'','?'+q.toString());show(id);window.scrollTo(0,0);});});
show(p.get('tab')||'overview');window.scrollTo(0,0);
setTimeout(function(){window.scrollTo(0,0);},0);
document.getElementById('theme').addEventListener('click',function(){
var r=document.documentElement,d=r.getAttribute('data-theme');
var dark=d?d==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
r.setAttribute('data-theme',dark?'light':'dark');});
function group(sel,panel){document.querySelectorAll(sel+' button').forEach(function(b){
b.addEventListener('click',function(){var k=b.getAttribute('data-k');
document.querySelectorAll(sel+' button').forEach(function(x){x.classList.toggle('on',x===b);});
document.querySelectorAll(panel).forEach(function(pn){pn.hidden=pn.getAttribute('data-k')!==k;});});});}
group('#pfilter','.ppanel');group('#xfilter','.xpanel');
document.querySelectorAll('#rfilter button').forEach(function(b){
b.addEventListener('click',function(){var r=b.getAttribute('data-k');
document.querySelectorAll('#rfilter button').forEach(function(x){x.classList.toggle('on',x===b);});
document.querySelectorAll('#findtable tbody tr').forEach(function(tr){
tr.hidden=!(r==='all'||tr.getAttribute('data-rule')===r);});});});
})();
""".replace("%TABS%", "[" + ",".join(f"'{k}'" for k, _ in TABS) + "]")

SHAPES = ("circle", "square", "triangle", "diamond")
STYLES = ("", "dash", "dot", "")


def _e(v: object) -> str:
    return escape(str(v), quote=True)


def _tile(k: str, v: str, hi: bool = False, note: str = "") -> str:
    n = f'<div class="n">{_e(note)}</div>' if note else ""
    return (f'<div class="tile{" hi" if hi else ""}"><div class="k">{_e(k)}</div>'
            f'<div class="v">{_e(v)}</div>{n}</div>')


def _table(headers: list[str], rows: list[list[Any]], left: int = 1,
           ids: list[str] | None = None, table_id: str = "") -> str:
    head = "".join(f'<th scope="col" class="{"" if i < left else "n"}">{_e(h)}</th>'
                   for i, h in enumerate(headers))
    body = []
    for k, r in enumerate(rows):
        cells = "".join(f'<td class="{"" if i < left else "n"}">{_e(c)}</td>'
                        for i, c in enumerate(r))
        attr = f' data-rule="{_e(ids[k])}"' if ids else ""
        body.append(f"<tr{attr}>{cells}</tr>")
    tid = f' id="{table_id}"' if table_id else ""
    return (f'<div class="scroll"><table{tid}><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def _svg(w: int, h: int, aria: str, body: str) -> str:
    return (f'<div class="chart"><svg viewBox="0 0 {w} {h}" width="100%" role="img" '
            f'aria-label="{_e(aria)}" xmlns="http://www.w3.org/2000/svg">{body}</svg></div>')


def hbar(items: list[tuple[str, float, int, str]], aria: str, left: int = 120,
         right: int = 160) -> str:
    """Horizontal bars from zero. Each item is (label, value, colour index, value text); the
    value text is printed beside every bar, so colour is never the only signal."""
    if not items or max(v for _, v, _, _ in items) <= 0:
        return '<p class="note">Nothing to show.</p>'
    w, row = 640, 24
    top = max(v for _, v, _, _ in items)
    p = []
    for i, (label, v, c, text) in enumerate(items):
        y = 4 + row * i
        bw = (w - left - right) * max(v, 0) / top
        p.append(f'<text class="muted" x="{left - 8}" y="{y + 15}" text-anchor="end">'
                 f'{_e(label)}</text><rect class="bar b{c}" x="{left}" y="{y + 3}" '
                 f'width="{max(bw, 1.5):.1f}" height="{row - 8}" rx="4"><title>{_e(label)}: '
                 f'{_e(text)}</title></rect><text x="{left + bw + 6:.1f}" y="{y + 15}">'
                 f'{_e(text)}</text>')
    return _svg(w, 8 + row * len(items), aria, "".join(p))


def columns(values: list[tuple[str, float, str, int]], aria: str) -> str:
    """Vertical bars with the value printed above each one; (label, value, text, colour)."""
    if not values or max(v for _, v, _, _ in values) <= 0:
        return '<p class="note">Nothing to show.</p>'
    w, h, left, bottom, top_pad = 640, 210, 16, 26, 24
    peak = max(v for _, v, _, _ in values) * 1.08
    plot = h - bottom - top_pad
    step = (w - left - 8) / len(values)
    p = [f'<line class="axis" x1="{left}" x2="{w - 8}" y1="{top_pad + plot}" '
         f'y2="{top_pad + plot}"/>']
    for i, (label, v, text, c) in enumerate(values):
        x = left + i * step
        bh = plot * max(v, 0) / peak
        p.append(f'<rect class="bar b{c}" x="{x + 5:.1f}" y="{top_pad + plot - bh:.1f}" '
                 f'width="{max(step - 10, 1):.1f}" height="{bh:.1f}" rx="3"><title>'
                 f'{_e(label)}: {_e(text)}</title></rect>'
                 f'<text x="{x + step / 2:.1f}" y="{top_pad + plot - bh - 6:.1f}" '
                 f'text-anchor="middle">{_e(text)}</text>'
                 f'<text class="muted" x="{x + step / 2:.1f}" y="{h - 8}" '
                 f'text-anchor="middle">{_e(label)}</text>')
    return _svg(w, h, aria, "".join(p))


def _marker(shape: str, cls: str, x: float, y: float, tip: str) -> str:
    t = f"<title>{_e(tip)}</title>"
    if shape == "square":
        return (f'<rect class="{cls}" x="{x - 4:.1f}" y="{y - 4:.1f}" width="8" '
                f'height="8">{t}</rect>')
    if shape == "triangle":
        return (f'<path class="{cls}" d="M{x:.1f},{y - 5:.1f}L{x + 5:.1f},{y + 4:.1f}'
                f'L{x - 5:.1f},{y + 4:.1f}Z">{t}</path>')
    if shape == "diamond":
        return (f'<path class="{cls}" d="M{x:.1f},{y - 5:.1f}L{x + 5:.1f},{y:.1f}'
                f'L{x:.1f},{y + 5:.1f}L{x - 5:.1f},{y:.1f}Z">{t}</path>')
    return f'<circle class="{cls}" cx="{x:.1f}" cy="{y:.1f}" r="3.8">{t}</circle>'


def lines(months: list[str], series: list[tuple[str, list[float]]], aria: str,
          unit: str = "%") -> str:
    """Line chart over months. Each series has its own colour, line style and marker shape,
    and its name and last value are printed at the right end of the line."""
    if not months or not series:
        return '<p class="note">Nothing to show.</p>'
    w, h, left, right, top_pad, bottom = 720, 260, 44, 170, 14, 28
    vals = [v for _, vs in series for v in vs]
    lo, hi = min(vals), max(vals)
    pad = max((hi - lo) * 0.12, 1.0)
    ymin, ymax = lo - pad, hi + pad
    plot = h - top_pad - bottom
    step = (w - left - right) / max(len(months) - 1, 1)

    def y(v: float) -> float:
        return top_pad + plot * (1 - (v - ymin) / (ymax - ymin))

    p = []
    span = ymax - ymin
    tick_step = next(s for s in (0.5, 1, 2, 5, 10, 20, 25, 50) if span / s <= 6)
    tick = (int(ymin / tick_step) + 1) * tick_step
    while tick < ymax:
        p.append(f'<line class="axis" x1="{left}" x2="{w - right}" y1="{y(tick):.1f}" '
                 f'y2="{y(tick):.1f}"/><text class="muted" x="{left - 6}" '
                 f'y="{y(tick) + 4:.1f}" text-anchor="end">{tick:g}{unit}</text>')
        tick += tick_step
    for i, m in enumerate(months):
        if i % 2 == 0 or i == len(months) - 1:
            p.append(f'<text class="muted" x="{left + i * step:.1f}" y="{h - 8}" '
                     f'text-anchor="middle">{_e(m)}</text>')
    ends: list[float] = []
    for k, (name, vs) in enumerate(series):
        c = k % 4
        path = " ".join(f'{"M" if i == 0 else "L"}{left + i * step:.1f},{y(v):.1f}'
                        for i, v in enumerate(vs))
        p.append(f'<path class="ln l{c} {STYLES[c]}" d="{path}"/>')
        for i, v in enumerate(vs):
            p.append(_marker(SHAPES[c], f"mk{c}", left + i * step, y(v),
                             f"{name}, {months[i]}: {num(v)}{unit}"))
        ly = y(vs[-1]) + 4
        while any(abs(ly - e) < 14 for e in ends):
            ly += 14
        ends.append(ly)
        p.append(_marker(SHAPES[c], f"mk{c}", w - right + 12, ly - 4, name)
                 + f'<text x="{w - right + 22}" y="{ly:.1f}">{_e(name)} {num(vs[-1])}'
                 f"{unit}</text>")
    return _svg(w, h, aria, "".join(p))


def _pct(v: float) -> str:
    return f"{num(v)}%"


def _short(p: str) -> str:
    return p.split()[0]


def to_html(an: Analysis) -> str:
    t, pol = an.totals, an.policy
    props = [p for p in an.monthly if p != ALL]
    story_p = an.story["pricing"]["property"] if an.story and an.story["pricing"] else ""
    order = ([story_p] if story_p else []) + [p for p in props if p != story_p]
    last = an.monthly[ALL][-1]
    tiles = "".join([
        _tile("Units", f"{t['units']:,}", note=f"{t['non_revenue']} down or model"),
        _tile("Rentable units", f"{t['rentable']:,}", note="excludes down and model units"),
        _tile("Occupied units", f"{t['occupied']:,}", note=f"on {t['as_of']}"),
        _tile("Physical occupancy", _pct(t["physical_pct"]), True,
              note="occupied / rentable units"),
        _tile(f"Economic occupancy {an.months[-1]}", _pct(last["economic_pct"]), True,
              note="rent collected / GPR"),
        _tile("Review findings", str(t["review_findings"]), True,
              note=f"on {t['leases_with_findings']} leases"),
        _tile("Data-quality errors", str(t["data_issues"]), note="rows left out")])
    money_tiles = "".join([
        _tile("Gross potential rent", money(t["window_gpr"]),
              note=f"{an.months[0]} to {an.months[-1]}"),
        _tile("Rent collected", money(t["window_collected"]), note="same months"),
        _tile("Open balance", money(t["open"]),
              note=f"{t['leases_open']} leases, {money(t['open'] - t['past_due'])} "
                   "still inside grace"),
        _tile("Past due balance", money(t["past_due"]), True,
              note=f"{t['leases_past_due']} leases, part of the open balance"),
        _tile("Credit balances", money(t["credit"]),
              note=f"{money(t['credit_current'])} current leases, "
                   f"{money(t['credit_former'])} former"),
        _tile("Loss to lease", money(t["ltl"]), note="a month, occupied units"),
        _tile("Concessions running", money(t["concession_running"]),
              note="a month, recurring")])
    overlap = (
        f'<p class="note">Counts and dollars are kept apart and never added together. Units, '
        f"leases and findings are different counts that overlap: one unit can have several "
        f"leases over time, and one lease can carry more than one finding, so "
        f"{t['review_findings']} findings sit on {t['leases_with_findings']} leases and "
        f"{t['units_with_findings']} units. Physical occupancy counts units on the as-of date "
        "and leaves down and model units out of the denominator; economic occupancy counts "
        "dollars for the month.</p>")
    story = (f'<p class="callout"><b>Story found.</b> {_e(an.story["text"])}</p>'
             if an.story else '<p class="note">No story found by the story finder.</p>')
    econ = lines(an.months, [(p, [r["economic_pct"] for r in an.monthly[p]]) for p in props],
                 "Economic occupancy by property and month")
    counts = rule_counts(an)
    rule_bars = hbar([(f"{r} {RULES[r].title[:30]}", counts[r], 0, str(counts[r]))
                      for r in REVIEW_RULES], "Review findings by rule", 270, 60)
    # occupancy tab
    pbuttons = "".join(f'<button class="{"on" if i == 0 else ""}" data-k="{_e(p)}">{_e(p)}'
                       "</button>" for i, p in enumerate(order + [ALL]))
    panels = []
    for i, p in enumerate(order + [ALL]):
        rows = an.monthly[p]
        tr = trend(rows)
        ch = lines(an.months, [("Physical", [r["physical_pct"] for r in rows]),
                               ("Economic", [r["economic_pct"] for r in rows])],
                   f"Physical and economic occupancy, {p}")
        parts = lines(an.months, [("Concessions", [r["concessions_pct"] for r in rows]),
                                  ("Loss to lease", [r["ltl_pct"] for r in rows]),
                                  ("Vacancy loss", [r["vacancy_pct"] for r in rows]),
                                  ("Uncollected", [r["uncollected_pct"] for r in rows])],
                      f"Parts of gross potential rent, percent, {p}")
        comp = _table(["Month", "Physical", "Economic", "GPR", "Vacancy loss", "Non-revenue",
                       "Loss to lease", "Concessions", "Uncollected", "Collected"],
                      [[r["month"], _pct(r["physical_pct"]), _pct(r["economic_pct"]),
                        money(r["gpr"]), money(r["vacancy"]), money(r["nonrev"]),
                        money(r["ltl"]), money(r["concessions"]), money(r["uncollected"]),
                        money(r["collected"])] for r in rows], 1)
        panels.append(
            f'<div class="ppanel" data-k="{_e(p)}"{"" if i == 0 else " hidden"}>'
            f'<p class="note">First three months against the last three: economic '
            f"{_pct(tr['collected']['first'])} to {_pct(tr['collected']['last'])}, lowest "
            f"physical {_pct(tr['min_physical_pct'])}, concessions "
            f"{_pct(tr['concessions']['first'])} to {_pct(tr['concessions']['last'])} of GPR, "
            f"loss to lease {_pct(tr['ltl']['first'])} to {_pct(tr['ltl']['last'])}.</p>"
            f'<div class="two"><div><h3>Physical (circles) and economic (squares, dashed)'
            f"</h3>{ch}</div><div><h3>Parts of GPR, percent</h3>{parts}</div></div>"
            f"{comp}</div>")
    snap_rows = [[s["property"], s["units"], s["non_revenue"], s["rentable"], s["occupied"],
                  s["vacant"], _pct(s["physical_pct"])] for s in an.snapshot]
    # loss to lease
    plan_bars = hbar([(f"{_short(g['property'])} {g['floor_plan']}", g["ltl"],
                       4 if g["property"] == story_p else 1,
                       f"{money(g['ltl'])} ({_pct(g['ltl_pct'])})") for g in an.ltl_plans],
                     "Loss to lease by property and floor plan, a month", 130, 170)
    plan_rows = [[g["property"], g["floor_plan"], g["units"], money(g["market"]),
                  money(g["rent"]), money(g["ltl"]), _pct(g["ltl_pct"]), g["below_market"]]
                 for g in an.ltl_plans]
    unit_rows = [[u["unit"], u["property"], u["floor_plan"], u["lease"], money(u["market"]),
                  money(u["rent"]), money(u["ltl"]), _pct(u["ltl_pct"]),
                  "yes" if u["below_market"] else "no"]
                 for u in sorted(an.ltl_units, key=lambda u: (-u["ltl"], u["unit"]))]
    # balances
    names = pol.bucket_names()
    age_bars = hbar([(f"{n} days", v, 4 if k == len(names) - 1 else 3 if k else 1, money(v))
                     for k, (n, v) in enumerate(zip(names, t["buckets"], strict=True))],
                    "Open balance by age bucket", 110, 120)
    age_rows = [[r["lease"], r["unit"], r["property"], r["tenant"], r["status"],
                 money(r["balance"]), *(money(b) for b in r["buckets"]), money(r["past_due"]),
                 money(r["credit"])] for r in an.aging]
    # leases tab
    lad = an.ladder
    xbuttons = "".join(f'<button class="{"on" if i == 0 else ""}" data-k="{_e(r["property"])}">'
                       f'{_e(r["property"])}</button>' for i, r in enumerate(lad["rows"]))
    xpanels = "".join(
        f'<div class="xpanel" data-k="{_e(r["property"])}"{"" if i == 0 else " hidden"}>'
        + columns([(c["month"][2:], c["leases"],
                    f"{c['leases']}{' over' if c['warn'] else ''}", 4 if c["warn"] else 1)
                   for c in r["months"]], f"Leases ending by month, {r['property']}")
        + f'<p class="note">{r["active"]} active leases on {r["rentable"]} rentable units; '
        f'{r["past_end"]} already past their end (month-to-month or not yet renewed), '
        f'{r["later"]} ending later than the ladder, {r["renewed"]} with a renewal already '
        "signed that starts after the as-of date (left out of the ladder).</p></div>"
        for i, r in enumerate(lad["rows"]))
    warn_rows = [[w["property"], w["month"], w["leases"], w["rentable"], _pct(w["pct"])]
                 for w in lad["warnings"]]
    ren = an.renewals
    ren_rows = []
    for p in [*props, ALL]:
        tot = {k: sum(ren["table"][(p, m)][k] for m in ren["months"])
               for k in ("ended", "renewed", "moved_out", "month_to_month", "past_end")}
        ren_rows.append([p, tot["ended"], tot["renewed"], tot["moved_out"],
                         tot["month_to_month"], tot["past_end"],
                         _pct(100 * tot["renewed"] / tot["ended"]) if tot["ended"] else "-"])
    signed_rows = [[s["lease"], s["prior"], s["unit"], s["property"], s["start"],
                    money(s["old_rent"]), money(s["rent"]), _pct(s["change_pct"]),
                    _pct(s["vs_market_pct"]), "yes" if s["below_market"] else "no",
                    money(s["concession"])] for s in ren["signed"]]
    vac = an.vacancy
    vac_rows = [[v["property"], v["turns"], num(v["avg_days"]),
                 "-" if v["max_days"] is None else v["max_days"]] for v in vac["by_property"]]
    burn = an.burnoff
    burn_cols = columns([(r["month"][2:], r["running"], money(r["running"]), 2)
                         for r in burn["months"]], "Recurring concessions still running")
    burn_rows = [[r["month"], r["leases"], money(r["running"]), r["burning_off"],
                  money(r["burn_dollars"])] for r in burn["months"]]
    # findings and data
    filt = '<button class="on" data-k="all">all</button>' + "".join(
        f'<button data-k="{r}">{r}</button>' for r in REVIEW_RULES if counts[r])
    f_rows = [[f.rule, f.file, f.line, property_of(an, f), f.unit, f.lease, f.field, f.text,
               money(f.dollars)] for f in an.findings]
    rule_rows = [[r, RULES[r].title, counts[r]] for r in REVIEW_RULES]
    dq_rows = [[r, RULES[r].title, counts[r]] for r in DATA_RULES]
    dq_list = [[i.file, i.line, i.rule, i.unit or "-", i.lease or "-", i.field, i.text]
               for i in an.issues]
    gaps = [["Ledger rows of a lease that left the analysis", t["dropped_entries"],
             "dropped with the lease, not listed again"],
            ["Rent roll rows of a lease that left the analysis", t["dropped_roll"],
             "dropped with the lease"],
            ["Turns with a recorded overlap", vac["overlaps"],
             "left out of days vacant (see RR004)"],
            ["Open balance on former leases", money(t["former_open"]),
             "moved out with a balance still open"]]
    nav = "".join(f'<a href="?tab={k}" data-tab="{k}">{v}</a>' for k, v in TABS)
    head = ('<header><div><h1>rent-roll report</h1><div class="sub">Synthetic Property Co. '
            f'(fictional), {_e(pol.name)}, as of {_e(t["as_of"])}, rent-roll {__version__}'
            f'</div></div><nav>{nav}<button id="theme" type="button">Theme</button></nav>'
            "</header>")
    sections = f"""
<section id="overview"><div class="panel"><h2>Overview</h2>{overlap}
<div class="tiles">{tiles}</div>
<div class="tiles" style="margin-top:12px">{money_tiles}</div></div>
<div class="panel"><h2>Story</h2>{story}</div>
<div class="panel"><h2>Economic occupancy by property</h2><p class="note">Rent collected over
gross potential rent at market, by month. Each property has its own line style and marker
shape, and its name and last value are printed at the end of its line.</p>{econ}</div>
<div class="panel"><h2>Findings to review</h2><p class="note">Each finding is a difference in
the records worth a second look, not a conclusion about a tenant or anyone else.</p>
{rule_bars}</div>
</section>
<section id="occupancy" hidden><div class="panel"><h2>Physical occupancy on {_e(t["as_of"])}
</h2><p class="note">Occupied units over rentable units. Rentable leaves out units that are
down (being renovated) or a model on that date.</p>
{_table(["Property", "Units", "Down or model", "Rentable", "Occupied", "Vacant",
         "Physical"], snap_rows, 1)}</div>
<div class="panel"><h2>Economic occupancy and its parts</h2><p class="note">GPR = vacancy
loss + non-revenue units + loss to lease + concessions + uncollected (bad debt / credit loss)
+ rent collected, exactly, in cents, every month. Uncollected is rent of the month still open
on {_e(t["as_of"])} after payments were applied oldest charge first; for recent months it is
past due, not yet written off.</p><div class="vtabs" id="pfilter">{pbuttons}</div>
{"".join(panels)}</div></section>
<section id="lease" hidden><div class="panel"><h2>Loss to lease by floor plan</h2><p
class="note">Market rent less lease rent on occupied units on {_e(t["as_of"])}, a month.
Below market means more than {pol.below_market_pct:g}% under market.</p>{plan_bars}
{_table(["Property", "Floor plan", "Units", "Market", "Lease rent", "Loss to lease",
         "Percent", "Below market"], plan_rows, 2)}</div>
<div class="panel"><h2>Every occupied unit</h2>
{_table(["Unit", "Property", "Floor plan", "Lease", "Market", "Lease rent", "Loss to lease",
         "Percent", "Below market"], unit_rows, 4)}</div></section>
<section id="balances" hidden><div class="panel"><h2>Open balance by age</h2><p class="note">
Payments are applied to the oldest open charge first, after rent credits are matched to rent
charges; an NSF reversal takes its payment back out, so the charges it paid are open again from
their own dates. Age is days from the charge date to {_e(t["as_of"])}. Past due balance is
the part of the open balance at least {pol.grace_days} days old (rent charged on the 1st is
past due from day {pol.grace_days + 1}); at a month-end as-of date nearly every open charge is
past due. A credit balance on a current lease is mostly prepaid rent; on a former lease it is
money to refund or move, and is not netted against any other lease.</p>
{age_bars}</div>
<div class="panel"><h2>Every lease with an open or credit balance</h2>
{_table(["Lease", "Unit", "Property", "Tenant id", "Status", "Balance",
         *(f"{n} days" for n in names), "Past due", "Credit"], age_rows, 5)}</div>
</section>
<section id="leases" hidden><div class="panel"><h2>Lease expiration ladder</h2><p
class="note">Active leases by the month their term ends, for the next {pol.ladder_months}
months. A month is marked "over" when it holds more than {pol.expiration_max_pct:g}% of the
property's rentable units.</p><div class="vtabs" id="xfilter">{xbuttons}</div>{xpanels}
{_table(["Property", "Month", "Leases ending", "Rentable units", "Share"], warn_rows, 2)}
</div>
<div class="panel"><h2>Renewals and move-outs</h2><p class="note">Leases whose term ended from
{an.months[0]} to {an.months[-1]}, by what happened next.</p>
{_table(["Property", "Ended", "Renewed", "Moved out", "Month-to-month",
         "Past end, no flag", "Renewal rate"], ren_rows, 1)}
{_table(["Lease", "Prior", "Unit", "Property", "Start", "Old rent", "New rent", "Change",
         "Vs market", "Below market", "Concession"], signed_rows, 5)}</div>
<div class="panel"><h2>Days vacant between leases</h2><p class="note">Move-out to the next
move-in, for move-ins from {an.months[0]} on, less days the unit was down. It holds
make-ready and marketing together; the files do not say where one ends.</p>
{_table(["Property", "Turns", "Average days", "Longest"], vac_rows, 1)}</div>
<div class="panel"><h2>Concession burn-off</h2><p class="note">Recurring concessions on active
leases, by month: dollars still credited each month, and leases whose concession ends (rent
rises by that amount).</p>{burn_cols}
{_table(["Month", "Leases with a concession", "Running", "Burning off", "Rent regained"],
        burn_rows, 1)}</div></section>
<section id="findings" hidden><div class="panel"><h2>Review rules</h2>
{_table(["Rule", "Title", "Findings"], rule_rows, 2)}</div>
<div class="panel"><h2>Every finding</h2><p class="note">Dollars is the size of the difference
where the rule has one. A finding is a pattern to review in the records.</p>
<div class="filters" id="rfilter">{filt}</div>
{_table(["Rule", "File", "Line", "Property", "Unit", "Lease", "Field", "Text", "Dollars"],
        f_rows, 8, [f.rule for f in an.findings], "findtable")}</div></section>
<section id="data" hidden><div class="panel"><h2>Data-quality rules</h2><p class="note">A row
with one of these errors cannot be trusted and leaves every measure and check.</p>
{_table(["Rule", "Title", "Rows"], dq_rows, 2)}
{_table(["File", "Line", "Rule", "Unit", "Lease", "Field", "Text"], dq_list, 7)}</div>
<div class="panel"><h2>What else to know</h2>
{_table(["What", "Count", "Effect"], gaps, 1)}</div></section>"""
    findings_note = len(all_findings(an))
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>rent-roll report</title><style>{BASE_CSS}{EXTRA_CSS}</style></head><body>"
            f'<div class="wrap">{head}{sections}<footer>{_e(NOTE)} {findings_note} rows in '
            f"findings.csv.</footer></div><script>{JS}</script></body></html>\n")
