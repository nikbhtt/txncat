"""Build a synthetic 3-month statement in the HDFC-style export layout.

All names, amounts and reference numbers are made up. Run:
    python examples/build_example.py
"""
import csv
import random
from datetime import date, timedelta
from pathlib import Path

random.seed(7)
OUT = Path(__file__).with_name("statement.csv")

rows = []


def ref():
    return str(random.randint(10**11, 10**12 - 1))


def add(d, narration, debit=None, credit=None):
    rows.append([d.strftime("%d/%m/%y"), narration, ref()[:12], d.strftime("%d/%m/%y"), f"{debit:.2f}" if debit else "", f"{credit:.2f}" if credit else ""])


for m in (9, 10, 11):
    first = date(2026, m, 1)
    add(first, "NEFT CR-ACME0000123-ACME SOFTWARE PVT LTD-SALARY SEP" .replace("SEP", first.strftime("%b").upper()), credit=95000)
    add(first + timedelta(days=2), f"UPI/{ref()}/RAMESH KUMAR RENT/ramesh.k@okaxis/Payment", debit=22000)
    add(first + timedelta(days=4), f"ACH D- ZERODHA BROKING SIP-{ref()}", debit=10000)
    add(first + timedelta(days=9), f"UPI/{ref()}/NETFLIX COM/netflix@hdfcbank/Netflix", debit=649)
    add(first + timedelta(days=11), f"UPI/{ref()}/SPOTIFY INDIA/spotify@ybl/Subscription", debit=119)
    add(first + timedelta(days=14), f"BIL/ONL/{ref()}/BESCOM ELECTRICITY", debit=round(random.uniform(1400, 2100), 2))
    for _ in range(6):
        d = first + timedelta(days=random.randint(0, 27))
        add(d, f"UPI/{ref()}/{random.choice(['SWIGGY', 'ZOMATO LTD', 'SWIGGY INSTAMART'])}/pay@icici/Order", debit=round(random.uniform(180, 900), 2))
    for _ in range(3):
        d = first + timedelta(days=random.randint(0, 27))
        add(d, f"UPI/{ref()}/{random.choice(['BLINKIT', 'ZEPTO MARKETPLACE', 'BIGBASKET'])}/grofers@hdfc/Order", debit=round(random.uniform(300, 1800), 2))
    add(first + timedelta(days=random.randint(5, 25)), f"UPI/{ref()}/UBER INDIA/uber@axisbank/Ride", debit=round(random.uniform(150, 600), 2))
    add(first + timedelta(days=random.randint(5, 25)), f"POS {ref()[:6]} AMAZON PAY INDIA", debit=round(random.uniform(500, 4000), 2))
    # Variants no built-in rule knows; the similarity fallback should place them.
    add(first + timedelta(days=random.randint(5, 25)), f"UPI/{ref()}/ZEPTONOW/zeptonow@ybl/Order", debit=round(random.uniform(900, 2400), 2))
    add(first + timedelta(days=random.randint(5, 25)), f"UPI/{ref()}/UBERINDIA SYSTEMS/uber.rides@axisbank/Ride", debit=round(random.uniform(120, 400), 2))
    add(first + timedelta(days=random.randint(5, 25)), f"POS {ref()[:6]} AMAZONPAY INDIA PVT", debit=round(random.uniform(300, 2500), 2))
    add(first + timedelta(days=27), "ATW-512967XXXXXX1234-S1ANDL01-GURUGRAM", debit=5000)
# Genuinely unknown payees: should land in the review queue.
add(date(2026, 10, 18), f"UPI/{ref()}/SHARMA HARDWARE/9811000000@paytm/Payment", debit=740)
add(date(2026, 11, 21), f"IMPS-{ref()}-PRIYA S-SBIN0001234-gift", debit=2500)
add(date(2026, 11, 30), "CREDIT INTEREST CAPITALISED INT.PD", credit=412.37)

rows.sort(key=lambda r: (r[0][6:8], r[0][3:5], r[0][0:2]))
with OUT.open("w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["Statement of account (synthetic example)"])
    w.writerow(["Account No", "XXXXXXXX0000"])
    w.writerow([])
    w.writerow(["Date", "Narration", "Chq./Ref.No.", "Value Dt", "Withdrawal Amt.", "Deposit Amt."])
    w.writerows(rows)
print(f"wrote {len(rows)} rows to {OUT}")
