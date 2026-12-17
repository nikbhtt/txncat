"""Command line: txncat statement.csv [--rules my_rules.csv] [--labels fixes.csv] ..."""
from __future__ import annotations

import argparse
import sys

from .categorize import categorize, load_labels
from .loaders import StatementError, load_statement
from .recurring import find_recurring
from .rules import load_rules
from .summary import coverage, monthly_summary, render_text, to_json, write_summary, write_transactions


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="txncat", description="Categorize bank statement transactions: rules first, similarity fallback, monthly summary.")
    p.add_argument("statements", nargs="+", help="bank statement CSV file(s)")
    p.add_argument("--rules", help="your rules CSV (checked before the built-in rules)")
    p.add_argument("--no-default-rules", action="store_true", help="use only your rules")
    p.add_argument("--labels", help="corrections CSV with merchant,category")
    p.add_argument("--threshold", type=float, default=0.45, help="minimum similarity score to auto-assign (default 0.45)")
    p.add_argument("--out", help="write categorized transactions to this CSV")
    p.add_argument("--summary", help="write the monthly category summary to this CSV")
    p.add_argument("--json", action="store_true", help="print a JSON report instead of text")
    p.add_argument("--max-review", type=float, default=None, help="exit 1 if more than this share (0-1) of transactions need review")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        txns = [t for path in args.statements for t in load_statement(path)]
        rules = load_rules(args.rules, use_defaults=not args.no_default_rules)
        labels = load_labels(args.labels)
    except (StatementError, OSError, ValueError) as exc:
        print(f"txncat: {exc}", file=sys.stderr)
        return 2
    txns.sort(key=lambda t: (t.date, t.row))
    categorize(txns, rules, labels, threshold=args.threshold)
    rows = monthly_summary(txns)
    recurring = find_recurring(txns)
    if args.out:
        write_transactions(txns, args.out)
    if args.summary:
        write_summary(rows, args.summary)
    print(to_json(txns, rows, recurring) if args.json else render_text(txns, rows, recurring))
    if args.max_review is not None:
        share = coverage(txns)["review"] / len(txns)
        if share > args.max_review:
            print(f"\n{share:.0%} of transactions need review (limit {args.max_review:.0%})", file=sys.stderr)
            return 1
    return 0
