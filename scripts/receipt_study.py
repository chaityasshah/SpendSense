"""Frozen, one-shot synthetic OCR study. No files or labels go to the recognizer."""

import hashlib
import json
from io import BytesIO
from pathlib import Path
from random import Random

from PIL import ImageEnhance, ImageFilter
from rapidocr_onnxruntime import RapidOCR
from reportlab.pdfgen.canvas import Canvas

from spendsense import receipts

OUT = Path(__file__).resolve().parents[1] / "data" / "receipt_study.json"
SEED = 731927


def samples():
    rng = Random(SEED)
    names = [
        f"{a} {b}"
        for a in ("Lake", "Ruby", "Sunny", "Olive", "East", "Maple")
        for b in ("Cafe", "Market", "Bakery", "Kitchen")
    ]
    rng.shuffle(names)
    for i, name in enumerate(names):
        day = rng.randint(1, 28)
        month = rng.randint(1, 12)
        amount = rng.randint(15000, 320000)
        buf = BytesIO()
        doc = Canvas(buf, pagesize=(420, 300))
        doc.setFont(
            rng.choice(["Helvetica", "Times-Roman", "Courier"]), rng.randint(16, 21)
        )
        total = rng.choice(["Grand Total", "Total", "Amount Paid"])
        lines = [
            name,
            f"{day:02}/{month:02}/2026",
            f"Bill No {rng.randint(10000, 99999)}",
            f"Subtotal {(amount - 4500) / 100:.2f}",
            "Tax 20.00",
            "Tip 25.00",
            f"{total} INR {amount / 100:.2f}",
        ]
        for j, line in enumerate(lines):
            doc.drawString(25, 265 - 36 * j, line)
        doc.save()
        image = receipts.pages(buf.getvalue())[0]
        kind = ("clean", "rotated", "dim", "blurred")[i % 4]
        if kind == "rotated":
            image = image.rotate(rng.choice([-9, 8]), expand=True, fillcolor="white")
        elif kind == "dim":
            image = ImageEnhance.Brightness(image).enhance(0.22)
        elif kind == "blurred":
            image = image.filter(ImageFilter.GaussianBlur(3))
        yield kind, image, (name, f"2026-{month:02}-{day:02}", amount)


def evaluate():
    if OUT.exists():
        raise RuntimeError("Frozen results already exist. Read the report.")
    digest = hashlib.sha256(Path(receipts.__file__).read_bytes()).hexdigest()
    engine = RapidOCR()
    results = {}
    for kind, image, truth in samples():
        counts = results.setdefault(
            kind, dict(n=0, merchant=0, date=0, total=0, correction=0, rejected=0)
        )
        counts["n"] += 1
        try:
            draft = receipts.extract(receipts.read(image, engine))
            got = draft.merchant, draft.date, draft.amount
        except ValueError:
            counts["rejected"] += 1
            got = None, None, None
        for k, x, y in zip(("merchant", "date", "total"), truth, got, strict=True):
            counts[k] += int(x == y)
        counts["correction"] += int(got != truth)
    with OUT.open("x", encoding="utf8") as f:
        json.dump(
            dict(synthetic=True, seed=SEED, parser_sha256=digest, results=results),
            f,
            indent=2,
        )
    print(results)


if __name__ == "__main__":
    evaluate()
