"""Small synthetic statements with independently known totals and pairs."""

import json

import pandas as pd
import pytest

from spendsense.imports import MAX_BYTES
from spendsense.ledger import (
    infer_dayfirst,
    parse_rows,
    read_csv,
    reconcile,
    suggest_mapping,
)


def parse(csv_text, account="HDFC", source="part-1.csv", **options):
    frame = read_csv(csv_text.encode())
    return parse_rows(frame, suggest_mapping(frame), account, source, **options)


@pytest.mark.parametrize(
    "csv_text",
    [
        "Txn Date,Narration,Withdrawal Amt. (INR),Deposit Amt. (INR)\n02/05/2026,Swiggy,450,0",
        "Date,Description,Amount\n2026-05-02,Swiggy,-450",
        "Date,Particulars,Amount,Dr/Cr\n02-May-26,Swiggy,450.00,DR",
    ],
)
def test_three_layouts_have_same_result(csv_text):
    rows, errors = parse(csv_text)
    assert not errors
    assert rows.iloc[0].date == pd.Timestamp("2026-05-02")
    assert rows.iloc[0].amount == -45000
    assert json.loads(rows.iloc[0].raw_row)
    assert rows.iloc[0].row == 2


def test_inr_currency_precision_and_column_guessing():
    text = (
        "\ufeffDate;Particulars;Debit;Credit;Ref No.;Balance\n"
        "21/05/2026;Travel;₹1,02,000.04;-;00097;12,000\n"
        "22/05/2026;Salary;-;Rs. 2,000.01;00086;14,000\n"
    )
    rows, errors = parse(text)
    assert not errors
    assert rows.amount.tolist() == [-10200004, 200001]
    assert rows.reference.tolist() == ["00097", "00086"]


def test_user_date_and_sign_options():
    frame = read_csv(
        b"Date,Memo,Amount\n03/17/2026,Food,95.06\n03/06/2026,Food,(25.13)"
    )
    assert infer_dayfirst(frame, "Date") is False
    assert infer_dayfirst(frame.iloc[1:], "Date") is None
    rows, errors = parse_rows(
        frame, suggest_mapping(frame), "Visa", "card", False, True
    )
    assert not errors
    assert rows.amount.tolist() == [-9506, 2513]
    assert rows.date.dt.day.tolist() == [17, 6]


def test_unmapped_headers_can_be_fixed_and_bad_rows_are_quarantined():
    frame = read_csv(b"When,Store,Payment\n10/01/26,Cafe,-17.20\n35/05/26,Shop,-2")
    rows, errors = parse_rows(frame, suggest_mapping(frame), "A", "f")
    assert rows.empty and errors
    manual = {"date": "When", "description": "Store", "amount": "Payment"}
    rows, errors = parse_rows(frame, manual, "A", "f")
    assert rows.amount.tolist() == [-1720]
    assert len(errors) == 1 and "Row 3" in errors[0]


@pytest.mark.parametrize(
    "header, values",
    [
        ("Debit,Credit", "10,10"),
        ("Debit,Credit", ",-18"),
        ("Amount,DR/CR", "-54.40,CR"),
        ("Amount,Type", "75,unknown"),
        ("Amount", "0"),
        ("Amount", "14.168"),
        ("Amount", "1e9"),
        ("Amount", "NaN"),
        ("Amount", "Infinity"),
        ("Amount", '"1,200,00"'),
    ],
)
def test_amount_conflicts_are_not_guessed(header, values):
    rows, errors = parse(f"Date,Description,{header}\n21/06/2026,Vendor,{values}")
    assert rows.empty and len(errors) == 1
    assert "Vendor" not in errors[0]


def test_invalid_encoding_structure_and_oversize_are_rejected():
    for data in [
        b"",
        b"Date,Memo,Amount\n10/08/26,A,55,x",
        b"a,a,b\n1,2,3",
        b"\x00invalid",
        b"\xff",
        b"a" * (MAX_BYTES + 1),
    ]:
        with pytest.raises(ValueError):
            read_csv(data)


def transactions(*items):
    return pd.DataFrame(
        [
            (
                str(n),
                pd.Timestamp("2026-05-01") + pd.Timedelta(days=offset),
                text,
                amount * 100,
                account,
                "test",
                reference,
            )
            for n, (offset, text, amount, account, reference) in enumerate(items)
        ],
        columns=[
            "id",
            "date",
            "description",
            "amount",
            "account",
            "source",
            "reference",
        ],
    )


def test_duplicate_refund_and_internal_transfer_contribute_300_rupees():
    raw = transactions(
        (1, "UPI/Swiggy", -450, "Bank", "UPI001"),
        (1, "SWIGGY UPI", -450, "Bank", "UPI001"),
        (2, "Swiggy refund", 150, "Bank", "UPI001"),
        (4, "Self transfer to ICICI", -10000, "Bank", "TRX"),
        (5, "Self transfer from HDFC", 10000, "ICICI", "TRX"),
    )
    snapshot = raw.copy(deep=True)
    result = reconcile(raw)
    pd.testing.assert_frame_equal(raw, snapshot)
    assert result.kind.tolist() == [
        "expense",
        "duplicate",
        "refund",
        "transfer",
        "transfer",
    ]
    assert result.related.tolist() == ["", "0", "0", "4", "3"]
    assert -result.loc[result.kind.isin(["expense", "refund"]), "amount"].sum() == 30000
    assert result.loc[result.kind == "income", "amount"].sum() == 0


def test_two_orders_same_day_only_flagged_if_the_reference_is_missing():
    raw = transactions(
        (0, "UPI/Swiggy", -450, "Bank", "P111"),
        (0, "UPI/Swiggy", -450, "Bank", "P112"),
        (0, "UPI/Swiggy", -450, "Bank", ""),
    )
    result = reconcile(raw)
    assert result.kind.eq("expense").all()
    assert result.flag.tolist() == ["", "", "duplicate"]
    assert result.iloc[-1].related == "0"
    assert -result.amount.sum() == 135000


def test_reupload_has_stable_ids_and_keeps_source_rows():
    text = "Date,Description,Amount\n2026-06-10,Lunch,-450\n2026-06-10,Lunch,-450"
    first, _ = parse(text)
    second, _ = parse(text)
    assert first.id.is_unique and first.id.equals(second.id)
    result = reconcile(pd.concat([first, second]))
    assert result.id.is_unique
    assert result.kind.tolist() == ["expense", "expense", "duplicate", "duplicate"]
    assert result.flag.tolist() == ["", "duplicate", "", ""]


def test_upi_reference_embedded_in_description():
    result = reconcile(
        transactions(
            (1, "UPI/DR/123456789012/Swiggy", -450, "Bank", ""),
            (1, "UPI/123456789012/Swiggy", -450, "Bank", ""),
            (1, "UPI/123456789013/Swiggy", -450, "Bank", ""),
        )
    )
    assert result.kind.tolist() == ["expense", "duplicate", "expense"]


def test_generic_transfer_needs_review_and_alone_equal_amounts_do_not_match():
    result = reconcile(
        transactions(
            (1, "NEFT", -5000, "Bank", ""),
            (1, "Credit", 5000, "ICICI", ""),
            (1, "Uber", -120, "Bank", ""),
            (1, "Bonus", 120, "ICICI", ""),
        )
    )
    assert result.kind.tolist() == ["expense", "income", "expense", "income"]
    assert result.flag.tolist() == ["transfer", "", "", ""]
    assert result.iloc[0].related == "1"


def test_no_two_debits_share_an_auto_matched_credit():
    result = reconcile(
        transactions(
            (1, "Self transfer", -400, "Bank A", ""),
            (1, "Self transfer", -400, "Bank B", ""),
            (1, "Self transfer", 400, "Bank C", ""),
        )
    )
    assert not result.kind.eq("transfer").any()
    assert result.flag.eq("transfer").all()


def test_refund_never_counted_as_income_even_when_amount_exceeds_purchase():
    result = reconcile(
        transactions(
            (1, "UPI/Amazon", -500, "Bank", "order"),
            (3, "Amazon refund", 200, "Bank", "partial"),
            (4, "Amazon refund", 300, "Bank", "partial2"),
            (5, "Amazon refund", 100, "Bank", "other"),
        )
    )
    assert result.kind.tolist() == ["expense", "refund", "refund", "refund"]
    assert result.related.tolist() == ["", "0", "0", ""]
    assert result.flag.tolist() == ["", "", "", "refund"]
