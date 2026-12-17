"""Monthly summary and output files."""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from .loaders import Transaction
from .recurring import Recurring


def monthly_summary(txns: list[Transaction]) -> list[dict]:
    """One row per (month, category): money out, money in, count."""
    agg: dict[tuple[str, str], dict] = defaultdict(lambda: {"spent": Decimal("0"), "received": Decimal("0"), "count": 0})
    for t in txns:
        key = (t.date.strftime("%Y-%m"), t.category)
        if t.amount < 0:
            agg[key]["spent"] += -t.amount
        else:
            agg[key]["received"] += t.amount
        agg[key]["count"] += 1
    rows = [{"month": m, "category": c, **v} for (m, c), v in agg.items()]
    return sorted(rows, key=lambda r: (r["month"], -r["spent"], r["category"]))


def month_over_month(rows: list[dict]) -> list[dict]:
    """Spend change per category between the last two months in the data."""
    months = sorted({r["month"] for r in rows})
    if len(months) < 2:
        return []
    prev, last = months[-2], months[-1]
    spend = {(r["month"], r["category"]): r["spent"] for r in rows}
    cats = sorted({r["category"] for r in rows if r["month"] in (prev, last)})
    out = []
    for c in cats:
        a, b = spend.get((prev, c), Decimal("0")), spend.get((last, c), Decimal("0"))
        if a == b == 0:
            continue
        pct = None if a == 0 else round(float((b - a) / a * 100), 1)
        out.append({"category": c, "previous": a, "latest": b, "change": b - a, "change_pct": pct})
    return sorted(out, key=lambda r: -abs(r["change"]))


def coverage(txns: list[Transaction]) -> dict[str, int]:
    c = Counter(t.method for t in txns)
    return {m: c.get(m, 0) for m in ("label", "rule", "similar", "review")}


def write_transactions(txns: list[Transaction], path: str | Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "description", "amount", "merchant", "category", "method", "confidence", "reason"])
        for t in txns:
            w.writerow([t.date.isoformat(), t.description, f"{t.amount:.2f}", t.merchant, t.category, t.method, f"{t.confidence:.2f}", t.reason])


def write_summary(rows: list[dict], path: str | Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["month", "category", "spent", "received", "count"])
        for r in rows:
            w.writerow([r["month"], r["category"], f"{r['spent']:.2f}", f"{r['received']:.2f}", r["count"]])


def to_json(txns: list[Transaction], rows: list[dict], recurring: list[Recurring]) -> str:
    def conv(o):
        if isinstance(o, Decimal):
            return float(o)
        return o.isoformat() if hasattr(o, "isoformat") else str(o)

    payload = {
        "coverage": coverage(txns),
        "monthly": rows,
        "month_over_month": month_over_month(rows),
        "recurring": [r.__dict__ for r in recurring],
        "review": [{"row": t.row, "date": t.date, "description": t.description, "amount": t.amount, "reason": t.reason} for t in txns if t.method == "review"],
    }
    return json.dumps(payload, default=conv, indent=2)


def render_text(txns: list[Transaction], rows: list[dict], recurring: list[Recurring]) -> str:
    cov = coverage(txns)
    n = len(txns)
    lines = [f"{n} transactions: {cov['rule']} by rule, {cov['similar']} by similarity, {cov['label']} by your corrections, {cov['review']} to review"]
    months = sorted({r["month"] for r in rows})
    if months:
        last = months[-1]
        lines.append(f"\nSpend by category, {last}:")
        for r in [r for r in rows if r["month"] == last and r["spent"] > 0][:10]:
            lines.append(f"  {r['category']:<18} {r['spent']:>12,.2f}  ({r['count']} txns)")
    mom = month_over_month(rows)
    if mom:
        lines.append("\nBiggest changes vs previous month:")
        for r in mom[:5]:
            pct = "new" if r["change_pct"] is None else f"{r['change_pct']:+.1f}%"
            lines.append(f"  {r['category']:<18} {r['previous']:>10,.2f} -> {r['latest']:>10,.2f}  {pct}")
    if recurring:
        lines.append("\nRecurring debits:")
        for r in recurring:
            lines.append(f"  {r.merchant:<18} {r.cadence:<9} ~{r.typical_amount:,.2f}  next around {r.next_expected.isoformat()}")
    review = [t for t in txns if t.method == "review"]
    if review:
        lines.append("\nNeeds review (add a rule or a correction):")
        for t in review[:15]:
            lines.append(f"  row {t.row}: {t.date} {t.amount:>10,.2f}  {t.description[:50]}  [{t.reason}]")
    return "\n".join(lines)
