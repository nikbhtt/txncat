"""Load bank statement CSVs in the common Indian layouts into one shape.

Supported layouts:
- separate debit/credit columns (HDFC "Withdrawal Amt." / "Deposit Amt.", ICICI, SBI "Debit"/"Credit")
- one signed amount column ("Amount", negative = money out)
- one amount column plus a Dr/Cr indicator column
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

DATE_COLS = ("date", "txn date", "transaction date", "value date", "value dt", "posting date")
DESC_COLS = ("narration", "description", "particulars", "remarks", "transaction remarks", "details")
DEBIT_COLS = ("withdrawal amt.", "withdrawal amount", "withdrawal", "debit", "debit amount", "dr amount")
CREDIT_COLS = ("deposit amt.", "deposit amount", "deposit", "credit", "credit amount", "cr amount")
AMOUNT_COLS = ("amount", "transaction amount", "amt")
DRCR_COLS = ("dr/cr", "cr/dr", "type", "debit/credit")
DATE_FORMATS = ("%d/%m/%y", "%d/%m/%Y", "%d-%m-%Y", "%d-%m-%y", "%Y-%m-%d", "%d %b %Y", "%d-%b-%Y", "%d %b %y")


class StatementError(ValueError):
    """The file could not be read as a bank statement."""


@dataclass
class Transaction:
    row: int
    date: date
    description: str
    amount: Decimal  # negative = money out, positive = money in
    merchant: str = ""
    category: str = ""
    method: str = ""  # "rule", "similar", "review"
    confidence: float = 0.0
    reason: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def direction(self) -> str:
        return "debit" if self.amount < 0 else "credit"


def parse_amount(text: str | None) -> Decimal | None:
    if text is None:
        return None
    t = text.strip().replace(",", "").replace("₹", "").replace("INR", "").strip()
    if t in ("", "-"):
        return None
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    try:
        value = Decimal(t)
    except InvalidOperation as exc:
        raise StatementError(f"not an amount: {text!r}") from exc
    return -value if neg else value


def parse_date(text: str) -> date:
    t = text.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    raise StatementError(f"unrecognised date: {text!r}")


def _find(headers: dict[str, str], names: tuple[str, ...]) -> str | None:
    for name in names:
        if name in headers:
            return headers[name]
    return None


def _header_row(lines: list[list[str]]) -> int:
    """Bank exports often start with account details; find the real header row."""
    for i, cells in enumerate(lines[:40]):
        low = {c.strip().lower() for c in cells}
        if low & set(DATE_COLS) and low & set(DESC_COLS):
            return i
    raise StatementError("no header row with a date and a description column found")


def load_statement(path: str | Path) -> list[Transaction]:
    text = Path(path).read_text(encoding="utf-8-sig")
    lines = list(csv.reader(text.splitlines()))
    start = _header_row(lines)
    raw_headers = [h.strip() for h in lines[start]]
    headers = {h.lower(): h for h in raw_headers if h}
    date_col = _find(headers, DATE_COLS)
    desc_col = _find(headers, DESC_COLS)
    debit_col = _find(headers, DEBIT_COLS)
    credit_col = _find(headers, CREDIT_COLS)
    amount_col = _find(headers, AMOUNT_COLS)
    drcr_col = _find(headers, DRCR_COLS)
    if not (debit_col and credit_col) and not amount_col:
        raise StatementError("need debit and credit columns, or an amount column")

    out: list[Transaction] = []
    for offset, cells in enumerate(lines[start + 1 :], start=start + 2):
        if not any(c.strip() for c in cells):
            continue
        rec = dict(zip(raw_headers, cells))
        when = (rec.get(date_col) or "").strip()
        if not when or set(when) <= set("*-= "):
            continue  # footer or separator lines
        try:
            day = parse_date(when)
        except StatementError:
            continue  # trailing summary rows such as "Opening Balance"
        if debit_col and credit_col:
            dr = parse_amount(rec.get(debit_col)) or Decimal("0")
            cr = parse_amount(rec.get(credit_col)) or Decimal("0")
            amount = cr - dr
        else:
            amount = parse_amount(rec.get(amount_col)) or Decimal("0")
            if drcr_col:
                flag = (rec.get(drcr_col) or "").strip().lower()
                if flag in ("dr", "debit", "d"):
                    amount = -abs(amount)
                elif flag in ("cr", "credit", "c"):
                    amount = abs(amount)
        desc = " ".join((rec.get(desc_col) or "").split())
        out.append(Transaction(row=offset, date=day, description=desc, amount=amount))
    if not out:
        raise StatementError("no transactions found")
    return out


_CODES = {
    "UPI", "NEFT", "RTGS", "IMPS", "ACH", "ECS", "NACH", "POS", "ATW", "NWD", "ATM", "BIL", "ONL",
    "IB", "MB", "DR", "CR", "D", "C", "TPT", "INB", "BBPS", "PAYMENT", "ORDER", "TXN",
}
_IFSC = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$", re.I)
_CASH = re.compile(r"^(ATW|NWD|ATM|CASH WDL)\b", re.I)


def _is_noise(part: str) -> bool:
    p = part.strip()
    if not p or "@" in p:
        return True
    words = re.findall(r"[A-Za-z0-9]+", p)
    if not words or all(w.upper() in _CODES or w.isdigit() for w in words):
        return True
    compact = p.replace(" ", "")
    if _IFSC.match(compact) or re.search(r"X{2,}", compact, re.I):
        return True
    return " " not in p and sum(ch.isdigit() for ch in p) >= 3  # refs, card and terminal ids


def extract_merchant(description: str) -> str:
    """Pull a stable merchant name out of a noisy narration.

    Narrations are slash- or hyphen-separated runs of channel codes, reference
    numbers, IFSC codes, UPI handles and the payee name. We drop the noise and
    keep the first part that looks like a name.
    """
    d = description.strip()
    if _CASH.match(d):
        return "ATM CASH"
    parts = re.split(r"/|(?<=\S)-(?=\S)|\s-\s|-\s|\s-", d)
    for part in parts:
        if _is_noise(part):
            continue
        words = [w for w in re.sub(r"[^A-Za-z0-9& ]+", " ", part).split() if not (w.isdigit() and len(w) >= 4)]
        while words and words[0].upper() in _CODES:
            words.pop(0)
        if words:
            return " ".join(words).upper()[:40]
    return re.sub(r"[^A-Za-z0-9& ]+", " ", d).upper().strip()[:40]
