"""Offline OCR. Return editable proposals only. No raw OCR in the ledger."""

import re
from dataclasses import dataclass, replace
from io import BytesIO
from threading import Lock

import pandas as pd
from PIL import Image, ImageOps

from . import classify, ledger, workspace
from .imports import _date, _money

_PDF_LOCK = Lock()


@dataclass(frozen=True)
class Draft:
    merchant: str
    date: str
    amount: int | None
    currency: str


def pages(data):
    if not 0 < len(data) <= 5 * 1024**2:
        raise ValueError("Choose a file up to 5 MiB.")
    try:
        if data.startswith(b"%PDF"):
            import pypdfium2 as pdfium

            with _PDF_LOCK:
                doc = pdfium.PdfDocument(data)
                try:
                    if not 1 <= len(doc) <= 5:
                        raise ValueError
                    images = []
                    for page in doc:
                        try:
                            size = page.get_size()
                            if min(size) <= 0 or max(size) > 6 * min(size):
                                raise ValueError
                            bitmap = page.render(scale=min(3, 1800 / max(size)))
                            images.append(bitmap.to_pil().convert("RGB"))
                            bitmap.close()
                        finally:
                            page.close()
                    return images
                finally:
                    doc.close()
        with Image.open(BytesIO(data), formats=["JPEG", "PNG"]) as img:
            if img.width * img.height > 12000000 or getattr(img, "n_frames", 1) != 1:
                raise ValueError
            img.thumbnail((2000, 2000))
            return [ImageOps.exif_transpose(img).convert("RGB")]
    except Exception:  # noqa: BLE001 - discard decoder messages containing input
        raise ValueError(
            "Use a valid PNG/JPEG up to 12 MP or an unlocked PDF of 1–5 pages."
        ) from None


def read(image, engine=None):
    import cv2
    import numpy as np

    if ImageOps.grayscale(image).getextrema()[1] < 150:
        image = ImageOps.autocontrast(image)
    pixels = np.array(image.convert("RGB"))
    if (
        max(image.size) > 6 * min(image.size)
        or cv2.Laplacian(cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY), cv2.CV_64F).var()
        < 10
    ):
        raise ValueError(
            "Blurry or blank image. Retake with sharper focus or use manual cash entry."
        )
    try:
        if engine is None:
            from rapidocr_onnxruntime import RapidOCR

            engine = RapidOCR()
        boxes, _ = engine(pixels[:, :, ::-1].copy(), text_score=0.3)
    except Exception:  # noqa: BLE001 - never expose OCR internals
        raise ValueError(
            "Local OCR failed. Check OCR dependencies or use manual entry."
        ) from None
    if not boxes or len(boxes) < 2:
        raise ValueError("Unreadable page. Retake or use manual entry.")
    lines = []
    for box, text, score in sorted(boxes, key=lambda b: sum(p[1] for p in b[0])):
        y = sum(p[1] for p in box) / 4
        height = max(p[1] for p in box) - min(p[1] for p in box)
        if not lines or abs(y - lines[-1][0]) > height * 0.55:
            lines.append((y, []))
        lines[-1][1].append((box[0][0], text.strip()))
    return [" ".join(t for _, t in sorted(words)) for _, words in lines]


def scan(images):
    try:
        from rapidocr_onnxruntime import RapidOCR

        engine = RapidOCR()
    except Exception:  # noqa: BLE001
        raise ValueError(
            "Install requirements-ocr.txt locally or use manual entry."
        ) from None
    result = []
    for n, img in enumerate(images, 1):
        try:
            result.append(read(img, engine))
        except ValueError as exc:
            raise ValueError(f"Page {n}: {exc}") from None
    return result


def _label(line):
    # Correct the label only. Never infer a digit in a price.
    return re.sub(
        r"^((?:(?:grand|sub|net)\s*)?tota)1(?=\s|:|$)",
        r"\g<1>l",
        line.strip(),
        flags=re.IGNORECASE,
    )


def component_total(lines):
    """Conservative check of a simple itemized bill in paise."""
    parts = {}
    for raw in lines:
        line = _label(raw)
        if re.search(
            r"\b(discount|coupon|service|rounding|delivery|gst|cgst|sgst|cess|fee|rebate)\b",
            line,
            re.IGNORECASE,
        ):
            return None
        if not re.match(r"^(?:sub\s*total|tax|tip)\b", line, re.IGNORECASE):
            continue
        match = re.fullmatch(
            r"(sub\s*total|tax|tip)\s*:?\s*(?:INR|Rs\.?|\u20b9)?\s*([\d,]+(?:\.\d{1,2})?)",
            line,
            re.IGNORECASE,
        )
        if not match:
            return None
        name = "".join(match[1].lower().split())
        if name in parts:
            return None
        try:
            parts[name] = _money(match[2])[0]
        except ValueError:
            return None
    return sum(parts.values()) if "subtotal" in parts and len(parts) > 1 else None


def total_warning(lines, amount):
    expected = component_total(lines)
    if expected is not None and expected != amount:
        return f"Subtotal plus recognized tax and tip comes to INR {expected / 100:,.2f}. Check the printed total and any extra charges."
    return ""


def extract(lines):
    dates = set()
    totals = set()
    currency = set()
    for line in lines:
        for match in re.findall(r"\b\d{1,4}[-/.]\d{1,2}[-/.]\d{2,4}\b", line):
            try:
                dates.add(_date(match, True).date().isoformat())
            except ValueError:
                pass
        for token in re.findall(
            r"INR|₹|\bRs\b\.?|USD|\$|GBP|£|EUR|€|AED|CAD|AUD", line, re.IGNORECASE
        ):
            currency.add(
                "INR" if token.upper() in {"INR", "₹", "RS", "RS."} else token.upper()
            )
        match = re.fullmatch(
            r"(?:grand\s*total|total(?:\s*(?:amount|due|paid))?|amount\s*(?:paid|due|payable)|net\s*total)\s*[:=-]?\s*(?:[A-Z]{3}|Rs\.?|₹|[$€£])?\s*([\d,]+(?:\.\d{1,2})?)\s*(?:INR)?",
            _label(line),
            re.IGNORECASE,
        )
        if match:
            try:
                totals.add(_money(match[1])[0])
            except ValueError:
                pass
    return Draft(
        lines[0][:256] if lines else "",
        next(iter(dates)) if len(dates) == 1 else "",
        next(iter(totals)) if len(totals) == 1 else None,
        next(iter(currency)) if len(currency) == 1 else "",
    )


def matches(book, draft):
    if book.base.empty and not book.history:
        return []
    frame = book.current
    close = (
        frame.kind.eq("expense")
        & frame.amount.eq(-draft.amount)
        & (frame.date - workspace.day(draft.date)).dt.days.abs().le(3)
    )
    candidates = frame[close]
    key = ledger._merchant(draft.merchant)
    return [
        row.id
        for row in sorted(
            candidates.itertuples(),
            key=lambda row: ledger._merchant(row.merchant) != key,
        )
    ]


def confirm(book, draft, category, uid=None, *, confirmed=False):
    if not confirmed or draft.currency != "INR" or category not in classify.CATEGORIES:
        raise ValueError("Check the details and confirm an INR purchase.")
    workspace.day(draft.date)
    workspace.text(draft.merchant, 256)
    if workspace.paise(draft.amount) <= 0:
        raise ValueError("Enter a positive total.")
    nearby = matches(book, draft)
    if uid is None:
        if nearby:
            raise ValueError(
                "Possible matching payment. Link it or review the ledger before adding cash manually."
            )
        return book.cash(draft.date, draft.merchant, draft.amount, category)
    if uid not in nearby or any(a[:2] == ["receipt", uid] for a in book.history):
        raise ValueError("Choose an unlinked matching purchase.")
    action = [
        "receipt",
        uid,
        draft.date,
        workspace.masked(draft.merchant),
        draft.amount,
    ]
    return replace(book, history=[*book.history, action])


def statement(scans):
    records = []
    for n, lines in enumerate(scans, 1):
        error = f"Page {n}: expected Date Description Amount and signed rows. Check the scan or use CSV."
        if len(lines) < 2 or not re.fullmatch(
            r"date\s+(description|narration)\s+amount(?:\s+INR)?",
            lines[0],
            re.IGNORECASE,
        ):
            raise ValueError(error)
        for line in lines[1:]:
            match = re.fullmatch(
                r"(\d{1,4}[-/.]\d{1,2}[-/.]\d{2,4})\s+(.+?)\s+([+-]\s*[\d,]+\.\d{2})",
                line,
            )
            if not match:
                raise ValueError(error)
            records.append(match.groups())
    return pd.DataFrame(records, columns=["Date", "Description", "Amount"])
