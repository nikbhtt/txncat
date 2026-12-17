"""Spot recurring debits (subscriptions, rent, EMIs) by merchant cadence."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from statistics import median, pstdev, mean

from .loaders import Transaction

MONTHS = {"monthly": 1, "quarterly": 3, "yearly": 12}
CADENCES = {"weekly": (6, 8), "monthly": (26, 35), "quarterly": (85, 95), "yearly": (355, 375)}


def _add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    raise ValueError(d)


@dataclass
class Recurring:
    merchant: str
    category: str
    cadence: str
    typical_amount: Decimal
    occurrences: int
    last_date: date
    next_expected: date


def find_recurring(txns: list[Transaction], min_occurrences: int = 3, amount_tolerance: float = 0.15) -> list[Recurring]:
    groups: dict[str, list[Transaction]] = defaultdict(list)
    for t in txns:
        if t.amount < 0 and t.merchant:
            groups[t.merchant].append(t)
    found: list[Recurring] = []
    for merchant, items in groups.items():
        if len(items) < min_occurrences:
            continue
        items.sort(key=lambda t: t.date)
        gaps = [(b.date - a.date).days for a, b in zip(items, items[1:])]
        gap = median(gaps)
        cadence = next((name for name, (lo, hi) in CADENCES.items() if lo <= gap <= hi), None)
        if not cadence or any(not (CADENCES[cadence][0] <= g <= CADENCES[cadence][1]) for g in gaps):
            continue
        amounts = [float(-t.amount) for t in items]
        avg = mean(amounts)
        if avg == 0 or pstdev(amounts) / avg > amount_tolerance:
            continue
        found.append(
            Recurring(
                merchant=merchant,
                category=items[-1].category,
                cadence=cadence,
                typical_amount=Decimal(str(round(median(amounts), 2))),
                occurrences=len(items),
                last_date=items[-1].date,
                next_expected=_add_months(items[-1].date, MONTHS[cadence]) if cadence in MONTHS else items[-1].date + timedelta(days=round(gap)),
            )
        )
    return sorted(found, key=lambda r: -r.typical_amount)
