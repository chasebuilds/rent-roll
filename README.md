# rent-roll

[![ci](https://github.com/chasebuilds/rent-roll/actions/workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/rent-roll/actions) ![python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![license MIT](https://img.shields.io/badge/license-MIT-green)

Rent roll and tenant ledger review for small landlords and property managers, run on four files
a property system already has: the unit list (market rent, floor plan, down and model dates),
the leases (term, rent, deposit, concession, month-to-month flag, move-in, move-out, notice),
the tenant ledger (charges, payments, credits, NSF reversals and late fees) and the rent roll
the system printed for an as-of date. It measures physical and economic occupancy with every
part of gross potential rent shown, loss to lease by unit and floor plan, the aging of open
balances, a lease expiration ladder with concentration warnings, renewals against move-outs,
days vacant between leases and the concession burn-off schedule. Ten review rules `RR001` to
`RR010` and six data-quality rules `DQ001` to `DQ006` say where the rent roll, the leases and
the ledger disagree. Output is text, JSON, CSV and a single-file HTML report with inline SVG
charts, tabs, and light and dark themes.

**Who it's for:** small landlords, property managers and bookkeepers who keep a rent roll and
a tenant ledger, and want to check that the two agree and see where rent is being lost before
a month-end close, a refinance or a portfolio review.

**All data in this repository is synthetic.** The demo comes from a seeded generator in the
repo and describes Synthetic Property Co. (fictional): three invented properties (Alder Court,
Birchwood Commons and Cedar Row Flats), units such as A-104, and tenants known only by ids such
as T0142. There are no names, no street addresses, no phone numbers and no e-mail addresses.
Do not put a real tenant's name or a real ledger into the demo folders, an issue or a pull
request.

**This is a review tool, not legal or accounting advice.** A finding is a difference in the
records worth a second look, not a conclusion about a tenant or anyone else: a rent roll can
lag a renewal by a day, a late fee can be a manual correction, and a payment after move-out can
be a mix-up between two leases. Outputs never label or characterize a tenant. Every threshold
in `policy.toml` is a local example, not a statute; check your own leases and local rules.

![Overview of the rent-roll report, light theme](docs/overview-light.png)

![Occupancy tab with economic occupancy and its parts, dark theme](docs/occupancy-dark.png)

[Live example report](https://chasebuilds.github.io/rent-roll/example-report.html) (the committed demo, rendered from synthetic data).

## What it answers

Numbers below are from the committed synthetic demo (`examples/demo`, ledger from 2024-11-01,
rent roll as of 2026-10-31, 108 units at three properties).

- How clean are the files? 197 lease rows and 5,159 ledger rows; 12 rows have a data-quality error and leave the analysis, which keeps 194 leases and 5,151 ledger rows. Every rule fires exactly the number of times the generator planted it, and nothing else fires, on the main seed and on seeds 1 to 4.
- How full is it? 104 of 107 rentable units are occupied on 2026-10-31, a physical occupancy of 97.2% (one model unit is left out of rentable). Economic occupancy for 2026-10 is 91.7%: rent collected over gross potential rent at market.
- Where is rent being lost? Over 2025-11 to 2026-10, gross potential rent was $2,005,800.00 and rent collected $1,871,624.97. The occupancy tab splits the gap every month into vacancy loss, non-revenue units, loss to lease, concessions and uncollected rent.
- What changed, and why? Alder Court's economic occupancy fell from 96.7% to 89.8% (2025-11 to 2026-01 against 2026-08 to 2026-10) while its physical occupancy stayed at or above 96.9% in every month. Concessions rose from 0.0% to 2.3% of gross potential rent and loss to lease from 2.4% to 6.7%; 11 of its 12 renewals from 2026-05 on were signed more than 5% below market, against 8 of 11 before. Separately, Birchwood Commons has 12 leases (34.3% of its 35 rentable units) ending in 2027-02, over the 20% concentration limit. Its economic occupancy went from 95.8% to 94.5% over the same months, so this is a question of when leases end, not of rent levels. The code finds both from the files; neither property is named in the story finder.
- Who owes what? $2,557.67 is open on 9 leases, all of it past due (expected at a month-end as-of date, when every open charge was posted on or before the 1st); $935.00 of it is over 90 days old. Credit balances come to $7,140.00: $4,055.00 on current leases (prepaid rent) and $3,085.00 on former leases, money to refund or move. Each stays on its own lease; none is netted against another lease's balance.
- What should be reviewed? 22 review findings on 21 leases.

Planted in the demo: two rows each for `DQ001` to `DQ006`; `RR001` 2, `RR002` 2, `RR003` 2, `RR004` 2, `RR005` 2, `RR006` 3, `RR007` 3, `RR008` 2, `RR009` 2 and `RR010` 2. Noise that must not fire is planted too: partial payments, prepayments, NSF reversals followed by a repayment and an NSF fee, mid-month move-ins and move-outs with prorated rent, skipped payments on month-to-month leases paid the next month, late fees after the grace period, final balances settled after move-out and some never settled, a unit down for renovation and a model unit, deposits moved from a lease to its renewal, rent increases at renewal that vary by unit, and about one renewal in five at every property held 6% to 13% under market (Birchwood Commons 5 of 20 and Cedar Row Flats 2 of 18 in the window).

- Stdlib only at runtime (Python 3.11+). No dependencies.
- 1052 tests (the suite collects 1052 when this was written), ruff clean.
- Everything is deterministic: the generator is seeded with `random.Random(int)`, money is whole cents from end to end, and every check is plain code.
- Related: [ar-aging](https://github.com/chasebuilds/ar-aging), receivables aging, and
  [lease-sched](https://github.com/chasebuilds/lease-sched), lease accounting schedules, built
  the same way.

## Quickstart

```text
pip install -e ".[dev]"
rent-roll demo examples/demo
rent-roll check examples/demo
rent-roll check examples/demo --rule RR002
rent-roll report examples/demo
rent-roll report examples/demo --format html -o report.html
rent-roll report examples/demo --format json
rent-roll policy -o my-policy.toml
rent-roll report rent_roll.csv --units units.csv --leases leases.csv --ledger ledger.csv --policy my-policy.toml
rent-roll rules
```

`check` writes every finding as CSV and exits 1 when any data-quality error exists; review
findings alone exit 0. The path is a folder holding `units.csv`, `leases.csv`, `ledger.csv` and
`rent_roll.csv`, or a rent roll file with the others beside it; `--units`, `--leases`,
`--ledger` and `--rent-roll` override one file each. The HTML report opens a tab from the query
string, such as `report.html?tab=occupancy&theme=dark`.

## Input

All money is written with up to two decimals (`1450.00`; commas and a leading `$` are
allowed) and read straight into whole cents. Dates are `YYYY-MM-DD`.

`units.csv` (reference data; any error stops the run with its line number): `unit, property,
floor_plan, bedrooms, sqft, market_rent` and optional `status, status_from, status_to`, where
status is blank (rentable), `down` or `model` between the two dates (inclusive; a blank
`status_to` means still in that status).

`leases.csv`: `lease, unit, tenant, start, end, rent, deposit` and optional `concession_type`
(`none`, `upfront` or `recurring`), `concession_amount`, `concession_months` (for recurring),
`month_to_month` (y or n), `move_in` (defaults to start), `move_out` (the first day the unit is
no longer occupied), `notice_date` and `renewal_of` (the lease this one renews).

`ledger.csv`: `entry, date, lease, type, code, amount` and optional `ref`. `type` is `charge`,
`payment`, `credit`, `nsf` (an NSF reversal; `ref` names the payment it reverses) or
`late_fee`. `code` is `rent`, `fee` or `deposit`. Amounts are positive; the type gives the
direction.

`rent_roll.csv`: `as_of, unit, status, lease, rent, balance` and optional `tenant, deposit,
lease_end`, one row per unit, with status `occupied`, `vacant`, `down` or `model`. The as-of
date must be the same on every row; it is the date the whole review is run for.

## Definitions

| Term | Meaning |
| --- | --- |
| rentable unit | a unit that is not down or a model unit on that day. Physical occupancy leaves down and model units out of its denominator |
| occupied | a lease covers the day: from move-in up to the move-out date, or up to the start of the lease that renewed it, or still open |
| physical occupancy | occupied rentable units over rentable units on the as-of date; by month, occupied rentable unit-days over rentable unit-days |
| gross potential rent | GPR: every unit at its market rent for every day of the month, rounded half up on the cent. `units.csv` holds one market rent per unit, so GPR is the same in every full month of the window and past months are measured against today's market; a dated market rent schedule is not supported |
| economic occupancy | rent collected for the month over GPR. GPR = vacancy loss + non-revenue units + loss to lease + concessions + uncollected (bad debt / credit loss) + rent collected, exactly, in cents |
| vacancy loss | market rent of rentable days with no lease |
| non-revenue units | market rent of the days a unit is down or a model (the "other" part) |
| loss to lease | market rent of occupied days less the rent charged in the month; by unit, market rent less the current lease rent |
| concessions | rent credits matched to the month's rent charges. A concession counts in the month its credit is posted (an upfront concession all in the first month, a recurring one month by month); it is not spread over the lease term as straight-line rent accounting would |
| uncollected | rent of the month still open on the as-of date after payments; for recent months this is past due, not yet written off |
| proration | rent times the days occupied in the month over the days in the month, rounded half up on the cent |
| payment application | rent credits go to the rent charge of their own month, then the oldest; payments then go to the oldest open charge first (rent before fees on the same day). An NSF reversal takes its payment back out, so the charges it paid are open again from their own dates |
| aging | open charges by days from the charge date to the as-of date, in the buckets of `aging_buckets` (30, 60, 90); past due balance is the part of the open balance at least `grace_days` (5) days old, so rent charged on the 1st is past due from the 6th, the first day RR006 accepts a late fee. Cash or credits no charge needs are a credit balance of that lease (prepaid rent on a current lease, money to refund or move on a former one), never netted against another lease |
| expiration ladder | active leases with no renewal signed yet by the month their term ends, for the next `ladder_months` (12) months, with a warning when one month holds more than `expiration_max_pct` (20%) of a property's rentable units |
| renewal | a lease whose `renewal_of` names the lease before it; a renewal more than `below_market_pct` (5%) under market rent is below market |
| days vacant | days from a move-out to the next move-in on the unit, less days the unit was down. It holds make-ready and marketing together, because the files do not say where one ends |
| concession burn-off | recurring concessions run on the lease's first `concession_months` rent charges, counted from the move-in month, and end the month after |
| story | the property whose economic occupancy fell most (first three months of the window against the last three, at least `story_min_drop_pts` (4) points) while its physical occupancy stayed at or above `story_min_physical_pct` (90%) every month and concessions plus loss to lease explain at least half the fall; and, separately, the largest expiration ladder month over the limit |

A row with a data-quality error leaves the analysis: it is in no measure and no check. Ledger
and rent roll rows that belong to a lease which left the analysis are dropped with it and
counted on the data tab. A review finding never removes a row. Dollars and unit counts are
never added together, and a tile note explains where counts overlap (units, leases and
findings).

## Rules

| Rule | Severity | What it flags |
| --- | --- | --- |
| DQ001 | error | Unreadable date (not a real date, or not `YYYY-MM-DD`) |
| DQ002 | error | Unknown unit: a lease or rent roll row names a unit not in `units.csv` |
| DQ003 | error | Unknown lease: a ledger or rent roll row, or a `renewal_of`, names a lease not in `leases.csv` |
| DQ004 | error | Unreadable value: a blank id, an amount that does not read or is not positive, an unknown type, code, status or concession type, an end before the start |
| DQ005 | error | Duplicate id: a lease id, ledger entry id or rent roll unit seen earlier in the file (the later row) |
| DQ006 | error | NSF reversal of an unknown payment, or of a payment with another amount or code |
| RR001 | review | Rent roll rent differs from lease rent by more than `tolerance` ($1.00) |
| RR002 | review | Rent roll balance differs from the ledger balance on the as-of date by more than `tolerance` ($1.00) |
| RR003 | review | Rent roll occupancy disagrees with the leases: a unit shown occupied with no active lease on it, or an active lease on a unit the rent roll shows vacant or leaves out |
| RR004 | review | Overlapping leases on one unit: a move-in before the earlier lease on the unit moved out (a renewal that starts the day after is not an overlap) |
| RR005 | review | Lease past its end, still occupied, with no renewal, no move-out and no month-to-month flag |
| RR006 | review | Late fee dated on or before day `grace_days` (5) of the month, inside the grace period, or above the smaller of `late_fee_cap` ($75.00) and `late_fee_cap_pct` (10%) of the monthly rent |
| RR007 | review | Rent charge missing for a month the lease occupies the unit |
| RR008 | review | Deposit held (deposit payments less NSF reversals and deposit credits) differs from the lease deposit on an active lease |
| RR009 | review | Payment dated after move-out that leaves the lease in credit; a payment that settles a final balance is not flagged |
| RR010 | review | Concession worth more than `concession_max_months` (1) month of the lease's rent |

## Scope

This is an analytics sketch built from general knowledge of how small landlords and property
managers reconcile a rent roll with a tenant ledger. It is not a property management system,
not an accounting system, not legal or accounting advice and not a judgment about any tenant.
It reads four files and points at differences; people with the context decide what they mean.

## Development

```text
python -m venv .venv
.venv/bin/pip install -e ".[dev]"     # on Windows: .venv\Scripts\pip
ruff check .
python -m pytest
```

The tests also run without installing: `pyproject.toml` puts `src` on the path, and the tests
that start `python -m rent_roll` set `PYTHONPATH` for the child. The demo is regenerated byte
for byte by `rent-roll demo examples/demo`; a test compares it with the committed files, and
`docs/example-report.html` is the same file as `examples/demo/out/report.html`.
