"""Pipeline: your corrections first, then rules, then the similarity fallback."""
from __future__ import annotations

import csv
from pathlib import Path

from .loaders import StatementError, Transaction, extract_merchant
from .rules import Rule, apply_rules
from .similar import SimilarityIndex

REVIEW = "Uncategorized"


def load_labels(path: str | Path | None) -> dict[str, str]:
    """Corrections file: merchant,category. Lets a person fix a result once."""
    if not path:
        return {}
    rows = list(csv.DictReader(Path(path).read_text(encoding="utf-8").splitlines()))
    if rows and not {"merchant", "category"} <= set(rows[0]):
        raise StatementError(f"{path}: needs columns merchant,category")
    return {r["merchant"].strip().upper(): r["category"].strip() for r in rows if r["merchant"].strip()}


def categorize(
    txns: list[Transaction],
    rules: list[Rule],
    labels: dict[str, str] | None = None,
    threshold: float = 0.45,
    k: int = 5,
) -> list[Transaction]:
    labels = labels or {}
    pending: list[Transaction] = []
    for t in txns:
        t.merchant = t.merchant or extract_merchant(t.description)
        if t.merchant in labels:
            t.category, t.method, t.confidence = labels[t.merchant], "label", 1.0
            t.reason = f"your correction for merchant '{t.merchant}'"
            continue
        rule = apply_rules(t, rules)
        if rule:
            t.category, t.method, t.confidence = rule.category, "rule", 1.0
            t.reason = rule.describe()
        else:
            pending.append(t)

    # Money out is only compared with money out (and in with in), so a debit
    # never inherits "Salary". Your corrections count for both directions.
    indexes = {}
    for direction in ("debit", "credit"):
        known = list(labels.items())
        known += [(t.merchant, t.category) for t in txns if t.method == "rule" and t.direction == direction]
        indexes[direction] = SimilarityIndex(k=k).fit(known)
    for t in pending:
        s = indexes[t.direction].suggest(t.merchant)
        if s and s.score >= threshold:
            t.category, t.method, t.confidence = s.category, "similar", s.score
            t.reason = f"similar to '{s.neighbour}' ({s.similarity:.2f})"
        else:
            t.category, t.method = REVIEW, "review"
            t.confidence = s.score if s else 0.0
            t.reason = (
                f"best guess {s.category} via '{s.neighbour}' ({s.score:.2f}) is below {threshold}"
                if s
                else "no rule and nothing similar"
            )
    return txns
