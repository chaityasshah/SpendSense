"""Synthetic v1 examples only. Nothing in this module reads private files."""

from datetime import date
from io import BytesIO

SIGNED = """Date,Description,Amount,Reference,Balance
2025-01-14,Test market,-450.07,000123456789,549.93
2025-01-15,Test credit,100.01,000123456790,649.94"""
SPLIT = """Txn Date,Narration,Withdrawal,Deposit,UTR
14/01/2025,Test market,450.07,,000123456789
15/01/2025,Test credit,,100.01,000123456790"""
DIRECTION = """Date,Merchant,Amount,DR/CR,Reference
01/14/2025,Test market,450.07,DR,000123456789
01/15/2025,Test credit,100.01,CR,000123456790"""
MESSY = "Monthly report\n" + SPLIT + "\n31/02/2025,Invalid,4,,1"


def excel():
    from openpyxl import Workbook

    book = Workbook()
    book.active.append(["Instructions"])
    sheet = book.create_sheet("Data")
    sheet.append(["Statement"])
    sheet.append(SIGNED.splitlines()[0].split(","))
    sheet.append([date(2025, 1, 14), "Test market", -450.07, "000123456789", 549.93])
    sheet.append([date(2025, 1, 15), "Test credit", 100.01, "000123456790", 649.94])
    buf = BytesIO()
    book.save(buf)
    return buf.getvalue()


def pdf(
    card=False,
    password="",
    pages=2,
    blank=False,
    count=2,
    debits="450.07",
    unknown=False,
):
    from reportlab.pdfgen.canvas import Canvas

    buf = BytesIO()
    doc = Canvas(buf, pagesize=(820, 600))
    for n in range(pages):
        table = DIRECTION if card else SIGNED
        header, *rows = table.splitlines()
        lines = [
            "Card statement" if card else "Bank statement",
            "Statement period: 2025-01-01 to 2025-01-31",
            "Currency: INR",
            "Opening balance: 1000.00",
            header.replace(",", " | "),
            rows[n].replace(",", " | ").replace("Test market", "Test"),
        ]
        if n == 0:
            lines.append("  market")
        else:
            lines.extend(
                [
                    "Closing balance: 649.94",
                    f"Summary: {count} rows | Debits: {debits} | Credits: 100.01",
                ]
            )
        lines.append(f"Page {n + 1} of 2")
        if unknown:
            lines = ["Unsupported template"]
        if not blank:
            for i, line in enumerate(lines):
                doc.drawString(20, 550 - 24 * i, line)
        doc.showPage()
    doc.save()
    if not password:
        return buf.getvalue()
    from pypdf import PdfWriter

    out = BytesIO()
    writer = PdfWriter(clone_from=BytesIO(buf.getvalue()))
    writer.encrypt(password, algorithm="AES-256")
    writer.write(out)
    return out.getvalue()


def layouts():
    yield "Signed", "csv", SIGNED.encode(), {}
    yield "Split", "csv", SPLIT.encode(), {}
    yield "DR/CR", "csv", DIRECTION.encode(), {}
    yield "Workbook", "xlsx", excel(), {"sheet": 1, "header": 2}
    yield "Bank", "pdf", pdf(), {}
    yield "Card", "pdf", pdf(True), {}
    yield (
        "Encrypted bank",
        "pdf",
        pdf(password="SyntheticSecret"),
        {"password": "SyntheticSecret"},
    )
    for app, merchant, ref in [
        ("Google Pay", "Paid to / from", "UPI transaction ID"),
        ("PhonePe", "Transaction details", "UTR"),
        ("Paytm", "Particulars", "UPI Ref No"),
    ]:
        data = f"Date,{merchant},Amount,Type,{ref},Currency,Status\n14 Jan 2025,Test market,450.07,Paid,000123456789,INR,Success\n15 Jan 2025,Test credit,100.01,Received,000123456790,INR,Completed"
        yield app, "csv", data.encode(), {}
