"""Rule engine: explicit, ordered, explainable.

A rules file is a CSV with columns:
    priority,category,match,pattern,direction,min_amount,max_amount
match is "contains" (case-insensitive substring, default), "regex", or "merchant"
(exact merchant name). direction is "debit", "credit" or "any". Lower priority
numbers win; ties keep file order. The first matching rule decides.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from .loaders import StatementError, Transaction


@dataclass
class Rule:
    priority: int
    category: str
    match: str
    pattern: str
    direction: str = "any"
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    line: int = 0
    source: str = "rules"

    def __post_init__(self) -> None:
        if self.match not in ("contains", "regex", "merchant"):
            raise StatementError(f"rule line {self.line}: unknown match type {self.match!r}")
        if self.direction not in ("debit", "credit", "any"):
            raise StatementError(f"rule line {self.line}: unknown direction {self.direction!r}")
        if self.match == "regex":
            try:
                self._rx = re.compile(self.pattern, re.I)
            except re.error as exc:
                raise StatementError(f"rule line {self.line}: bad regex: {exc}") from exc

    def matches(self, txn: Transaction) -> bool:
        if self.direction != "any" and txn.direction != self.direction:
            return False
        size = abs(txn.amount)
        if self.min_amount is not None and size < self.min_amount:
            return False
        if self.max_amount is not None and size > self.max_amount:
            return False
        if self.match == "contains":
            return self.pattern.lower() in txn.description.lower()
        if self.match == "merchant":
            return txn.merchant == self.pattern.upper()
        return bool(self._rx.search(txn.description))

    def describe(self) -> str:
        return f"{self.source} line {self.line}: {self.match} '{self.pattern}'"


# Built-in starter rules for common Indian narrations. Users extend or override
# them with their own rules file (their rules are checked first).
DEFAULT_RULES = """priority,category,match,pattern,direction,min_amount,max_amount
10,Salary,regex,\\bSAL(ARY)?\\b,credit,,
10,Interest,regex,\\bINT(EREST)?\\.? ?(PD|CR|CREDIT)\\b,credit,,
20,Rent,regex,\\bRENT\\b,debit,,
20,EMI & Loans,regex,\\b(EMI|LOAN)\\b,debit,,
20,Investments,regex,\\b(SIP|MUTUAL FUND|ZERODHA|GROWW|NSE CLEARING|BSE)\\b,debit,,
20,Insurance,regex,\\b(LIC|INSURANCE|POLICYBAZAAR)\\b,debit,,
30,Food Delivery,regex,\\b(SWIGGY|ZOMATO|EATSURE)\\b,debit,,
29,Groceries,regex,\\b(BLINKIT|ZEPTO|BIGBASKET|DMART|INSTAMART|JIOMART)\\b,debit,,
30,Shopping,regex,\\b(AMAZON|FLIPKART|MYNTRA|AJIO|NYKAA|MEESHO)\\b,debit,,
30,Travel,regex,\\b(UBER|OLA|RAPIDO|IRCTC|INDIGO|MAKEMYTRIP|REDBUS|METRO)\\b,debit,,
30,Fuel,regex,\\b(PETROL|FUEL|HPCL|BPCL|IOCL|INDIAN OIL|SHELL)\\b,debit,,
30,Utilities,regex,\\b(ELECTRICITY|BESCOM|TATA POWER|BSES|WATER|GAS|BROADBAND|AIRTEL|JIO|VI )\\b,debit,,
30,Subscriptions,regex,\\b(NETFLIX|SPOTIFY|HOTSTAR|PRIME VIDEO|YOUTUBE|APPLE|GOOGLE PLAY)\\b,debit,,
30,Health,regex,\\b(PHARMACY|APOLLO|PHARMEASY|1MG|HOSPITAL|CLINIC)\\b,debit,,
40,Cash Withdrawal,regex,^(ATW|NWD|ATM)\\b|\\bATM\\b,debit,,
40,Bank Charges,regex,\\b(CHRG|CHARGES|FEE|GST ON)\\b,debit,,
"""


def parse_rules(text: str, source: str = "rules") -> list[Rule]:
    rows = list(csv.DictReader(text.splitlines()))
    needed = {"priority", "category", "pattern"}
    if rows and not needed <= set(rows[0]):
        raise StatementError(f"{source}: needs columns {sorted(needed)}")
    rules: list[Rule] = []
    for i, r in enumerate(rows, start=2):
        if not (r.get("pattern") or "").strip():
            continue

        def amt(key: str) -> Decimal | None:
            v = (r.get(key) or "").strip()
            return Decimal(v) if v else None

        rules.append(
            Rule(
                priority=int(r["priority"]),
                category=r["category"].strip(),
                match=(r.get("match") or "contains").strip().lower(),
                pattern=r["pattern"].strip(),
                direction=(r.get("direction") or "any").strip().lower(),
                min_amount=amt("min_amount"),
                max_amount=amt("max_amount"),
                line=i,
                source=source,
            )
        )
    return rules


def load_rules(path: str | Path | None, use_defaults: bool = True) -> list[Rule]:
    user = parse_rules(Path(path).read_text(encoding="utf-8"), str(path)) if path else []
    # User rules are tried before defaults, each group ordered by priority.
    ordered = sorted(user, key=lambda r: r.priority)
    if use_defaults:
        ordered += sorted(parse_rules(DEFAULT_RULES, "defaults"), key=lambda r: r.priority)
    return ordered


def apply_rules(txn: Transaction, rules: list[Rule]) -> Rule | None:
    for rule in rules:
        if rule.matches(txn):
            return rule
    return None
