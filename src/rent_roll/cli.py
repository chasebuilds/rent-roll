"""Command line: demo, check, report, policy, rules."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from rent_roll import __version__
from rent_roll.analysis import Analysis, analyze
from rent_roll.demo import write_demo
from rent_roll.html_report import to_html
from rent_roll.loader import InputError, load
from rent_roll.policy import POLICY_TOML, PolicyError, load_policy
from rent_roll.reports import findings_csv, to_json, to_text
from rent_roll.rules import RULES


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="rent-roll", description="Rent roll and tenant ledger "
                                "review on units, leases, a ledger and a rent roll.")
    p.add_argument("--version", action="version", version=f"rent-roll {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("path", help="a folder holding the four CSV files, or a rent_roll.csv")
        sp.add_argument("--units", help="units CSV (default: units.csv in the folder)")
        sp.add_argument("--leases", help="leases CSV (default: leases.csv in the folder)")
        sp.add_argument("--ledger", help="ledger CSV (default: ledger.csv in the folder)")
        sp.add_argument("--rent-roll", dest="roll",
                        help="rent roll CSV (default: rent_roll.csv in the folder)")
        sp.add_argument("--policy", help="policy TOML (default: the built-in example policy)")
        sp.add_argument("-o", "--output", help="write to this file instead of stdout")

    d = sub.add_parser("demo", help="write the synthetic inputs and every output")
    d.add_argument("folder")
    d.add_argument("--inputs-only", action="store_true")
    d.add_argument("--seed", type=int, default=None, help="generator seed (default: the "
                   "committed demo's)")
    c = sub.add_parser("check", help="list findings as CSV, exit 1 if any data error")
    common(c)
    c.add_argument("--rule", help="only this rule, such as RR002 or DQ003")
    r = sub.add_parser("report", help="the full report")
    common(r)
    r.add_argument("--format", choices=["text", "json", "html"], default="text")
    po = sub.add_parser("policy", help="print the built-in example policy")
    po.add_argument("-o", "--output")
    sub.add_parser("rules", help="list the data-quality rules and review rules")
    return p


def _emit(text: str, output: str | None) -> None:
    if output:
        Path(output).write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)


def _analysis(args: argparse.Namespace) -> Analysis:
    policy = load_policy(args.policy)
    return analyze(load(args.path, args.units, args.leases, args.ledger, args.roll), policy)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "demo":
            kw = {} if args.seed is None else {"seed": args.seed}
            files = write_demo(args.folder, args.inputs_only, **kw)
            print(f"wrote {len(files)} files under {args.folder}")
            return 0
        if args.cmd == "policy":
            _emit(POLICY_TOML, args.output)
            return 0
        if args.cmd == "rules":
            for x in RULES.values():
                print(f"{x.id}  {x.severity:<6} {x.title}")
            return 0
        if args.cmd == "check" and args.rule and args.rule.upper() not in RULES:
            print(f"error: unknown rule {args.rule}", file=sys.stderr)
            return 2
        an = _analysis(args)
        if args.cmd == "check":
            if args.rule:
                rid = args.rule.upper()
                an.inputs.issues[:] = [i for i in an.inputs.issues if i.rule == rid]
                an.findings[:] = [f for f in an.findings if f.rule == rid]
            _emit(findings_csv(an), args.output)
            return 1 if an.inputs.issues else 0
        fmt = args.format
        _emit(to_html(an) if fmt == "html" else to_json(an) if fmt == "json" else to_text(an),
              args.output)
        return 0
    except (InputError, PolicyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    sys.exit(main())
