import json
import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

from txncat.cli import main
from txncat.loaders import Transaction
from txncat.recurring import find_recurring
from txncat.summary import month_over_month, monthly_summary

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "statement.csv"


def t(day, month, amount, merchant, category="X"):
    return Transaction(row=day, date=date(2026, month, day), description=merchant, amount=Decimal(str(amount)), merchant=merchant, category=category)


def test_monthly_summary_and_month_over_month():
    rows = monthly_summary([t(1, 9, -100, "A", "Food"), t(2, 9, -50, "B", "Food"), t(3, 10, -300, "A", "Food"), t(4, 10, 1000, "S", "Salary")])
    sep = [r for r in rows if r["month"] == "2026-09"]
    assert sep == [{"month": "2026-09", "category": "Food", "spent": Decimal("150"), "received": Decimal("0"), "count": 2}]
    food = [r for r in month_over_month(rows) if r["category"] == "Food"][0]
    assert food["change"] == Decimal("150") and food["change_pct"] == 100.0


def test_recurring_needs_steady_cadence_and_amount():
    monthly = [t(10, m, -649, "NETFLIX") for m in (8, 9, 10, 11)]
    irregular = [t(d, m, -649, "CAFE") for d, m in ((1, 9), (3, 9), (20, 10), (21, 11))]
    jumpy = [t(5, m, a, "SHOP") for m, a in ((9, -100), (10, -900), (11, -300))]
    found = find_recurring(monthly + irregular + jumpy)
    assert [(r.merchant, r.cadence, r.next_expected) for r in found] == [("NETFLIX", "monthly", date(2026, 12, 10))]


def test_cli_on_bundled_example(tmp_path, capsys):
    out_csv, summary_csv = tmp_path / "out.csv", tmp_path / "summary.csv"
    code = main([str(EXAMPLE), "--out", str(out_csv), "--summary", str(summary_csv), "--json"])
    report = json.loads(capsys.readouterr().out)
    assert code == 0
    assert report["coverage"] == {"label": 0, "rule": 58, "similar": 6, "review": 2}
    assert {r["merchant"] for r in report["recurring"]} >= {"NETFLIX COM", "RAMESH KUMAR RENT", "ZERODHA BROKING SIP"}
    assert len(out_csv.read_text().splitlines()) == 67
    assert summary_csv.read_text().startswith("month,category,spent,received,count")


def test_cli_review_gate_and_bad_input(tmp_path, capsys):
    assert main([str(EXAMPLE), "--max-review", "0.01"]) == 1
    assert main([str(EXAMPLE), "--max-review", "0.10"]) == 0
    bad = tmp_path / "bad.csv"
    bad.write_text("nothing,here\n")
    assert main([str(bad)]) == 2
    assert "txncat:" in capsys.readouterr().err


def test_module_entry_point():
    r = subprocess.run([sys.executable, "-m", "txncat", str(EXAMPLE)], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0 and "66 transactions" in r.stdout
