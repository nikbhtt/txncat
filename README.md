# txncat: bank statement categorizer

[![CI](https://github.com/nikbhtt/txncat/actions/workflows/ci.yml/badge.svg)](https://github.com/nikbhtt/txncat/actions/workflows/ci.yml)

Turns a raw bank statement CSV into categorized transactions, a monthly spend summary, a list of recurring debits and a short review queue. Every result says why it got its category.

## The problem

Indian bank exports are noisy. A single narration such as
`UPI/418399561389/ZOMATO LTD/pay@icici/Order` or `NEFT CR-ACME0000123-ACME SOFTWARE PVT LTD-SALARY` mixes channel codes, reference numbers, IFSC codes, UPI handles and the payee name. Small businesses, accountants and anyone doing a monthly budget end up tagging rows by hand in Excel. Keyword rules get most rows but miss variants (`AMAZONPAY INDIA PVT`, `ZEPTONOW`), and a black-box model can't tell you why it chose a category.

## How it works

1. **Load**: reads the common layouts (separate withdrawal and deposit columns, one signed amount, or amount plus a Dr/Cr column), skips the account preamble and footer rows, and parses `dd/mm/yy` and the other usual date formats.
2. **Merchant extraction**: removes channel codes, reference numbers, IFSC codes, masked card numbers and UPI handles to leave a stable payee name (`ZOMATO LTD`, `ACME SOFTWARE PVT LTD`, `ATM CASH`).
3. **Your corrections**: a `merchant,category` file. A fix you make once applies from then on.
4. **Rules**: your rules CSV first, then about 16 built-in rules for common Indian merchants. Rules match by substring, regex or exact merchant, and can be limited by direction (debit or credit) and amount range. The first rule that matches decides, and its file and line number are recorded.
5. **Similarity fallback**: anything still unmatched is compared with already-labelled merchants using TF-IDF over character 3-grams, on both the full name and the brand word.
   - Only debits are compared with debits, and credits with credits.
   - A similarity-weighted vote of the nearest neighbours decides the category; a split vote lowers the score.
   - Results below the threshold (default 0.45) go to a review queue together with the best guess.
6. **Summary**: spend and income per month and category, the biggest month-over-month changes, and recurring debits (weekly, monthly, quarterly or yearly, with a steady amount) with the next expected date.

## Quick start

```bash
pip install -e ".[dev]"
python examples/build_example.py     # regenerate the synthetic statement (optional)
txncat examples/statement.csv
txncat examples/statement.csv --rules examples/my_rules.csv --labels examples/corrections.csv \
       --out categorized.csv --summary monthly.csv
txncat examples/statement.csv --json        # machine-readable report
txncat statement.csv --max-review 0.05      # exit 1 if more than 5% need review (CI or cron gate)
```

On the bundled synthetic statement (66 rows, Sep–Nov 2026):

| Method | Rows |
| --- | --- |
| Built-in rules | 58 |
| Similarity fallback | 6 (`AMAZONPAY INDIA PVT` → Shopping, `ZEPTONOW` → Groceries) |
| Review queue | 2 (`SHARMA HARDWARE`, `PRIYA S`) |

With the two example files (one rule and one correction), the review queue is empty. The tool also finds 6 recurring debits: rent, SIP, ATM cash, electricity, Netflix and Spotify.

Exit codes: `0` ok, `1` review share above `--max-review`, `2` unreadable input.

## Rules file

```csv
priority,category,match,pattern,direction,min_amount,max_amount
5,Home Repairs,contains,HARDWARE,debit,,
1,Office Lunch,merchant,SWIGGY,debit,,500
10,Client Payments,regex,\bNEFT CR\b.*\bINV\d+,credit,,
```

## Design choices

- **Rules before models.** Most transactions repeat, so a rule is cheaper, exact and auditable. The fallback only handles the remainder.
- **Character n-grams, no model download.** Merchant variants are spelling variants, so character 3-grams catch `AMAZONPAY` versus `AMAZON PAY` with no embedding model, no GPU and no network. The output is deterministic, which keeps tests stable.
- **Generic words ignored.** Words such as `INDIA`, `PVT`, `LTD` and `SERVICES` are removed before comparison, and n-grams never seen in the labelled data get the smallest weight. Otherwise every "... INDIA PVT LTD" would look alike.
- **Explain everything.** Each row records its method (label, rule, similar or review), a confidence and a reason, such as `defaults line 9: regex ...` or `similar to 'AMAZON PAY INDIA' (0.82)`.
- **The review queue is a feature.** Low-confidence rows are not forced into a category. A person fixes them once in the corrections file.

## Limits

- CSV exports only. For PDF statements, convert them first.
- The built-in rules cover common Indian merchants. Add your own for local shops and business payees.
- Recurring detection needs at least 3 occurrences.

All data in `examples/` is synthetic.

## Tests

```bash
pytest -q   # 22 tests: loaders, merchant extraction, rules, similarity, corrections, summary, recurring, CLI
```

MIT licensed.
