"""One fixed tilted synthetic challenge. Both parsers receive the same OCR lines."""

import hashlib
import json
import random
from io import BytesIO
from pathlib import Path

from PIL import Image
from rapidocr_onnxruntime import RapidOCR
from reportlab.pdfgen.canvas import Canvas

from spendsense import receipts

SEED = 519742
OUTPUT = Path("data/tilt_study.json")


def examples():
    rng = random.Random(SEED)
    names = [
        f"{a} {b}"
        for a in ("Pine", "North", "Blue", "Golden", "Pearl")
        for b in ("Foods", "Deli", "Grill", "Bistro")
    ]
    rng.shuffle(names)
    for i, name in enumerate(names):
        angle = (-12, 7, -6, 11)[i % 4]
        total = rng.randint(13000, 480000)
        tax = rng.randrange(100, 4200)
        tip = rng.randrange(500, 3000)
        day = rng.randint(1, 28)
        buf = BytesIO()
        doc = Canvas(buf, pagesize=(440, 320))
        doc.setFont(
            rng.choice(["Times-Roman", "Helvetica", "Courier"]), rng.randint(16, 22)
        )
        label = ("Total", "Grand Total", "Grand Total", "Amount Paid")[i % 4]
        lines = [
            name,
            f"{day:02}/11/2025",
            f"Order {rng.randrange(1000, 9999)}",
            f"Subtotal {(total - tax - tip) / 100:.2f}",
            f"Tax {tax / 100:.2f}",
            f"Tip {tip / 100:.2f}",
            f"{label} INR {total / 100:.2f}",
        ]
        for n, line in enumerate(lines):
            doc.drawString(25, 281 - 38 * n, line)
        doc.save()
        image = receipts.pages(buf.getvalue())[0].rotate(
            angle, resample=Image.Resampling.BILINEAR, expand=True, fillcolor="white"
        )
        yield image, (name, f"2025-11-{day:02}", total)


def study():
    if OUTPUT.exists():
        raise RuntimeError("Use the archived scores.")
    digest = lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest()
    meta = {
        "seed": SEED,
        "synthetic": True,
        "generator": digest(__file__),
        "parser": digest(receipts.__file__),
    }
    engine = RapidOCR()
    # Labels were previously just stripped. The OCR engine and extraction
    # logic are otherwise identical. Apply that behavior only in this CLI.
    from unittest.mock import patch

    results = {
        key: {"merchant": 0, "date": 0, "total": 0, "intervention": 0, "missing": 0}
        for key in ("before", "after")
    }
    warnings = 0
    for image, truth in examples():
        try:
            lines = receipts.read(image, engine)
        except ValueError:
            lines = []
        with patch.object(receipts, "_label", str.strip):
            before = receipts.extract(lines)
        after = receipts.extract(lines)
        warnings += int(
            bool(after.amount and receipts.total_warning(lines, after.amount))
        )
        for key, draft in [("before", before), ("after", after)]:
            got = (draft.merchant, draft.date, draft.amount)
            for field, a, b in zip(
                ("merchant", "date", "total"), got, truth, strict=True
            ):
                results[key][field] += int(a == b)
            results[key]["intervention"] += int(got != truth)
            results[key]["missing"] += int(draft.amount is None)
    meta.update(n=20, results=results, warnings=warnings)
    with OUTPUT.open("x", encoding="utf8") as f:
        json.dump(meta, f, indent=2)
    print(meta)


if __name__ == "__main__":
    study()
