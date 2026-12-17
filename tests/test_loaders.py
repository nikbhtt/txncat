from datetime import date
from decimal import Decimal

import pytest

from txncat.loaders import StatementError, extract_merchant, load_statement, parse_amount


def write(tmp_path, text, name="s.csv"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_hdfc_layout_with_preamble_and_footer(tmp_path):
    p = write(tmp_path, (
        "Statement of account\nAccount No,XXXX0000\n\n"
        "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.\n"
        "01/09/26,NEFT CR-ACME0000123-ACME SOFTWARE PVT LTD-SALARY,1,01/09/26,,\"95,000.00\"\n"
        "02/09/26,UPI/418399561389/SWIGGY/pay@icici/Order,2,02/09/26,283.86,\n"
        "********,,,,,\n"
        "Opening Balance,,,,,\n"
    ))
    txns = load_statement(p)
    assert [t.amount for t in txns] == [Decimal("95000.00"), Decimal("-283.86")]
    assert txns[0].date == date(2026, 9, 1)
    assert txns[1].direction == "debit"


def test_signed_amount_and_drcr_layouts(tmp_path):
    signed = write(tmp_path, "Transaction Date,Description,Amount\n2026-10-05,NETFLIX,-649\n", "a.csv")
    assert load_statement(signed)[0].amount == Decimal("-649")
    drcr = write(tmp_path, "Txn Date,Particulars,Amount,Dr/Cr\n05-10-2026,INTEREST,412.37,CR\n06-10-2026,RENT,22000,DR\n", "b.csv")
    assert [t.amount for t in load_statement(drcr)] == [Decimal("412.37"), Decimal("-22000")]


def test_bad_files_raise_clear_errors(tmp_path):
    with pytest.raises(StatementError, match="header row"):
        load_statement(write(tmp_path, "foo,bar\n1,2\n"))
    with pytest.raises(StatementError, match="debit and credit"):
        load_statement(write(tmp_path, "Date,Narration,Balance\n01/09/26,X,100\n", "c.csv"))
    with pytest.raises(StatementError, match="not an amount"):
        parse_amount("12abc")


@pytest.mark.parametrize("narration,merchant", [
    ("UPI/418399561389/ZOMATO LTD/pay@icici/Order", "ZOMATO LTD"),
    ("NEFT CR-ACME0000123-ACME SOFTWARE PVT LTD-SALARY SEP", "ACME SOFTWARE PVT LTD"),
    ("ACH D- ZERODHA BROKING SIP-741520749048", "ZERODHA BROKING SIP"),
    ("BIL/ONL/166247805478/BESCOM ELECTRICITY", "BESCOM ELECTRICITY"),
    ("IMPS-164987466619-PRIYA S-SBIN0001234-gift", "PRIYA S"),
    ("ATW-512967XXXXXX1234-S1ANDL01-GURUGRAM", "ATM CASH"),
    ("POS 523984 AMAZONPAY INDIA PVT", "AMAZONPAY INDIA PVT"),
])
def test_merchant_extraction_drops_refs_codes_and_handles(narration, merchant):
    assert extract_merchant(narration) == merchant
