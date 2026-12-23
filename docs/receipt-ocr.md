# M6 · Local receipt and scanned statement OCR

Install the app requirements plus `python -m pip install -r requirements-ocr.txt` in your virtual environment. Start personal mode using the [local instructions](../README.md). Choose **Scan receipts**. This page is absent from the synthetic cloud entry point.

RapidOCR runs packaged ONNX models locally. The app decodes images in memory, applies EXIF orientation and adjusts contrast on dim inputs. PDFium renders PDF pages.  No hosted OCR service receives scans.

## Review a purchase

1. Choose a single JPEG, PNG or one-page unlocked PDF. Rotate if needed and select **Read locally**. A blurry or unreadable page can fail before recognition.
2. Read the image beside the editable draft. Check merchant, date, currency and final amount. Numeric dates default to day first. The first line proposes the merchant. Subtotals, tips and taxes do not become extra payments. Multiple conflicting totals require manual entry.
3. Check suggested expenses for the same amount within three days. Existing ledger merchant normalization ranks matches. Choose the correct payment to attach parsed receipt details. This adds zero spending. When none match, only confirm cash if the purchase is missing. Import card history first for noncash receipts.
4. Confirm the details and save. Use the sidebar to undo. An attachment keeps the confirmed merchant, date and amount linked to the source ID. A missing cash purchase uses the existing cash history. The image and full OCR text are excluded from session backups. Discard the draft or clear the session after use.

A separate purchase of the same amount near the same day may require manual cash entry. A wrong date or total can hide a match. The matcher cannot prove two payments are the same. Confirmation remains mandatory.

## Scanned statements

Select **Scanned statement**. The narrow synthetic layout expects a repeated Date Description Amount heading, one payment per line and signed decimal INR amounts. Review all pages against the editable grid, choose the date order, name the funding account and verify the totals. This uses the existing append and reconciliation path. Scans cannot establish full forecast coverage. An invalid row, unreadable page or unknown heading blocks the batch. OCR can omit a line entirely, so compare row counts yourself before accepting. Use CSV for other layouts.

Limit per upload is 5 MiB, five unlocked PDF pages or one image up to 12 megapixels. A scan with multiple receipt pages is unsupported. The separate text PDF importer continues to reject image-only pages.

## Held-out synthetic receipt evidence

The parser was fixed before the [single scoring run](../data/receipt_study.json). The [generator](../scripts/receipt_study.py) used seed 731927, six receipts per condition, three fonts, varied totals and distinct merchant names. No held-out receipts were used for tuning. Each condition used different receipts. The development checks use a separate example.

| Synthetic condition | Merchant exact | Date exact | Total exact to paise | Any correction or retake |
|---|---:|---:|---:|---:|
| Clean | 6/6 | 6/6 | 6/6 | 0/6 |
| Tilted by −9° or +8° | 6/6 | 6/6 | 4/6 | 2/6 |
| Low light, 22% brightness | 6/6 | 6/6 | 6/6 | 0/6 |
| Gaussian blur, radius 3 | 0/6 | 0/6 | 0/6 | 6/6 |
| All | 18/24 | 18/24 | 16/24 | 8/24 |

All six blurred receipts were rejected. We counted each rejection as a miss on all three fields. Of the 18 readable receipts, two needed a total correction. This measures mismatches against generated truth, not user behavior. Currency is checked separately by the user. The small sample lacks handwriting, complex layouts and real photographs.

## Release replay on previously inspected synthetic receipts

The [current parser replay](../data/receipt_replay.json) matched merchant, date and total on every clean, tilted and dim receipt. It rejected all six blurred receipts. That gives 18/24 for each field. The original 16/24 total result above belongs to the earlier parser. The two tilted examples informed the label fix, so this replay measures regression behavior only.

## Tilted receipt follow-up

A diagnostic replay of the original two misses showed that RapidOCR read both numbers correctly but returned Grand Tota1. The old parser ignored this label. The revised parser recognizes that specific confusion without replacing digits in prices. A mismatch with subtotal plus recognized tax and tip now requires separate acknowledgement. Ambiguous breakdowns and discounts are excluded from the calculation. A blank total needs manual entry. Unreadable images show a retake or manual entry message.

The [new paired study](../data/tilt_study.json) used seed 519742, different merchants, varied amounts, fonts and four tilt angles. Each of 20 new synthetic images went through RapidOCR once. Both versions parsed identical recognized lines. The original behavior was reproduced by stripping whitespace without label repair. Both versions got 20 merchants, 20 dates and 14 totals correct. Six totals were blank, requiring entry on 30% of receipts. No recognized total triggered an arithmetic warning. A deliberately inconsistent total exercises the warning separately. The follow-up shows no measured accuracy gain.

## Third-party synthetic statement check

[AgamiAI Indian Bank Statements](https://huggingface.co/datasets/AgamiAI/Indian-Bank-Statements/tree/e921370fcd61cdeeb25a55fa34e476dfabf18be8) lists Apache 2.0. After checking the licence, we inspected the first Scanned Type 1 and Type 2 PDF and JSON pairs. Each PDF had six pages and exceeded 5 MiB. A separate first-page OCR probe read text but showed complex multi-column layouts outside the supported grid. Neither file qualified for import. No transaction accuracy is claimed. The ignored sample directory is excluded from Git.
