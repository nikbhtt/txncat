from datetime import date
from decimal import Decimal

import pytest

from txncat.categorize import REVIEW, categorize, load_labels
from txncat.loaders import StatementError, Transaction
from txncat.rules import load_rules, parse_rules
from txncat.similar import SimilarityIndex


def txn(desc, amount, day=1, month=10):
    return Transaction(row=day, date=date(2026, month, day), description=desc, amount=Decimal(str(amount)))


def test_default_rules_respect_direction_and_priority():
    rules = load_rules(None)
    out = categorize([
        txn("UPI/1234567/SWIGGY INSTAMART/x@y/Order", -400),
        txn("UPI/1234567/SWIGGY/x@y/Order", -300),
        txn("NEFT CR-ACME0000123-ACME LTD-SALARY", 90000),
        txn("UPI/1234567/SALARY ADVANCE REPAY/x@y", -5000),  # a debit never becomes Salary
    ], rules)
    assert [t.category for t in out[:3]] == ["Groceries", "Food Delivery", "Salary"]
    assert out[3].category != "Salary"


def test_user_rules_win_over_defaults_and_amount_bounds_apply(tmp_path):
    p = tmp_path / "rules.csv"
    p.write_text("priority,category,match,pattern,direction,min_amount,max_amount\n"
                 "1,Office Lunch,merchant,SWIGGY,debit,,500\n", encoding="utf-8")
    out = categorize([txn("UPI/1234567/SWIGGY/x@y", -300), txn("UPI/1234567/SWIGGY/x@y", -900)], load_rules(p))
    assert out[0].category == "Office Lunch" and "rules.csv line 2" in out[0].reason
    assert out[1].category == "Food Delivery"


def test_invalid_rules_are_rejected():
    with pytest.raises(StatementError, match="bad regex"):
        parse_rules("priority,category,match,pattern\n1,X,regex,([\n")
    with pytest.raises(StatementError, match="unknown direction"):
        parse_rules("priority,category,match,pattern,direction\n1,X,contains,a,sideways\n")


def test_similarity_places_merchant_variants_rules_miss():
    out = categorize([
        txn("UPI/1234567/ZEPTO MARKETPLACE/x@y/Order", -900, 1),
        txn("POS 861670 AMAZON PAY INDIA", -1500, 2),
        txn("POS 523984 AMAZONPAY INDIA PVT", -800, 3),
        txn("UPI/1234567/ZEPTONOW/z@ybl/Order", -650, 4),
    ], load_rules(None))
    assert [(t.category, t.method) for t in out[2:]] == [("Shopping", "similar"), ("Groceries", "similar")]
    assert "AMAZON PAY INDIA" in out[2].reason


def test_unknown_payees_go_to_review_with_best_guess():
    out = categorize([txn("UPI/1234567/SWIGGY/x@y", -300), txn("UPI/1234567/SHARMA HARDWARE/9811@paytm", -740)], load_rules(None))
    assert out[1].category == REVIEW and out[1].method == "review"
    assert "below 0.45" in out[1].reason


def test_corrections_override_rules_and_teach_similarity(tmp_path):
    p = tmp_path / "labels.csv"
    p.write_text("merchant,category\nSHARMA HARDWARE,Home Repairs\nSWIGGY,Team Meals\n", encoding="utf-8")
    labels = load_labels(p)
    out = categorize([
        txn("UPI/1234567/SWIGGY/x@y", -300),
        txn("UPI/1234567/SHARMA HARDWARE STORE/9811@paytm", -1200),
    ], load_rules(None), labels)
    assert (out[0].category, out[0].method) == ("Team Meals", "label")
    assert (out[1].category, out[1].method) == ("Home Repairs", "similar")


def test_similarity_index_discounts_split_votes():
    ix = SimilarityIndex(k=3).fit([("SWIGGY", "Food"), ("SWIGGY INSTAMART", "Groceries"), ("NETFLIX COM", "Subscriptions")])
    clear = ix.suggest("NETFLIX ENTERTAINMENT")
    split = ix.suggest("SWIGGY DINEOUT")
    assert clear.category == "Subscriptions" and clear.score > 0.9
    assert split.score < split.similarity
    assert ix.suggest("") is None
