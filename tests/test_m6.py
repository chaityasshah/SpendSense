"""Local-only receipt and scan acceptance tests."""

from io import BytesIO

import pytest
from PIL import Image, ImageFilter
from reportlab.pdfgen.canvas import Canvas

from spendsense import classify, ledger, workspace
from spendsense import receipts as r


def bill():
    return r.extract(
        [
            "Corner Cafe",
            "14/01/2026",
            "Subtotal 400.00",
            "Tax 20.00",
            "Tip 30.07",
            "Grand Total INR 450.07",
        ]
    )


def picture():
    data = BytesIO()
    doc = Canvas(data, pagesize=(400, 240))
    doc.setFont("Helvetica", 22)
    for i, line in enumerate(
        [
            "Corner Cafe",
            "14/01/2026",
            "Subtotal 400.00",
            "Tax 20.00",
            "Tip 30.07",
            "Total INR 450.07",
        ]
    ):
        doc.drawString(30, 205 - i * 32, line)
    doc.save()
    return data.getvalue()


def test_total():
    assert bill() == r.Draft("Corner Cafe", "2026-01-14", 45007, "INR")
    assert r.extract(["Shop", "Subtotal 40", "Tax 2"]).amount is None
    assert r.extract(["Shop", "Total 40", "Total 42"]).amount is None
    with pytest.raises(ValueError):
        r.confirm(
            workspace.Book(),
            r.extract(["Cafe", "14/01/2026", "Total USD 22"]),
            "Dining",
            confirmed=True,
        )


def test_cash():
    b = workspace.Book()
    with pytest.raises(ValueError):
        r.confirm(b, bill(), "Dining")
    saved = r.confirm(b, bill(), "Dining", confirmed=True)
    assert saved.current.spent.sum() == 450.07
    with pytest.raises(ValueError):
        r.confirm(saved, bill(), "Dining", confirmed=True)
    assert saved.undo().replay()[0].empty
    assert (
        workspace.restore(
            workspace.dump(saved), classify.load_model()
        ).current.amount.sum()
        == -45007
    )


def test_card():
    model = classify.load_model()
    f = ledger.read_csv(b"Date,Description,Amount\n2026-01-14,POS Corner Cafe,-450.07")
    raw, _ = ledger.parse_rows(f, ledger.suggest_mapping(f), "Card", "test.csv")
    book = workspace.stage(None, raw, model)
    (uid,) = r.matches(book, bill())
    attached = r.confirm(book, bill(), "Dining", uid, confirmed=True)
    assert attached.current.spent.sum() == book.current.spent.sum()
    assert attached.undo().history == []
    assert (
        workspace.restore(workspace.dump(attached), model).history == attached.history
    )


def test_statement():
    lines = [
        "Date Description Amount",
        "14/01/2026 Cafe -450.07",
        "15/01/2026 Pay +900.01",
    ]
    assert len(r.statement([lines, lines])) == 4
    with pytest.raises(ValueError, match="2"):
        r.statement([lines, []])
    with pytest.raises(ValueError):
        r.statement([lines + ["bad row"]])


def test_real_engine(tmp_path, monkeypatch, capsys, caplog):
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    images = r.pages(picture())
    lines = r.read(images[0])
    assert r.extract(lines) == bill()
    with pytest.raises(ValueError):
        r.read(images[0].filter(ImageFilter.GaussianBlur(35)))
    assert not list(tmp_path.iterdir())
    assert "Corner Cafe" not in caplog.text + "".join(capsys.readouterr())


def test_bad_image():
    with pytest.raises(ValueError):
        r.pages(b"private")
    with pytest.raises(ValueError):
        r.read(Image.new("RGB", (300, 300), "white"))


def test_unreadable_second_page_and_rotation():
    img = r.pages(picture())[0]
    rotated = img.rotate(90, expand=True)
    buf = BytesIO()
    rotated.save(buf, format="PNG")
    corrected = r.pages(buf.getvalue())[0].rotate(-90, expand=True)
    blank = Image.new("RGB", img.size, "white")
    document = BytesIO()
    corrected.save(document, format="PDF", save_all=True, append_images=[blank])
    with pytest.raises(ValueError, match="Page 2"):
        r.scan(r.pages(document.getvalue()))


def test_broken_link_rejected():
    import json

    book = r.confirm(workspace.Book(), bill(), "Dining", confirmed=True)
    obj = json.loads(workspace.dump(book))
    obj["history"].append(["receipt", "missing", "2026-01-14", "Cafe", 45007])
    with pytest.raises(ValueError):
        workspace.restore(json.dumps(obj).encode(), classify.load_model())


def test_statement_image_signs_and_totals():
    data = BytesIO()
    doc = Canvas(data, pagesize=(540, 230))
    doc.setFont("Helvetica", 22)
    for i, line in enumerate(
        [
            "Date Description Amount",
            "14/01/2026 Market -450.07",
            "15/01/2026 Shop +100.00",
        ]
    ):
        doc.drawString(30, 180 - i * 54, line)
    doc.save()
    frame = r.statement(r.scan(r.pages(data.getvalue())))
    raw, errors = ledger.parse_rows(
        frame, ledger.suggest_mapping(frame), "Card", "scan"
    )
    assert not errors
    assert raw.amount.tolist() == [-45007, 10000]
    assert raw.date.dt.strftime("%Y-%m-%d").tolist() == ["2026-01-14", "2026-01-15"]


def test_tilted_labels_and_component_guard():
    lines = [
        "Test Cafe",
        "Subtota1 399.95",
        "Tax 10.05",
        "Tip 5.00",
        "Grand Tota1 INR 415.00",
    ]
    assert r.extract(lines).amount == 41500
    assert r.component_total(lines) == 41500
    assert r.extract(["Subtota1 400.00"]).amount is None
    assert r.extract(["Grand Tota1 INR 41S.00"]).amount is None
    assert r.component_total(lines + ["Discount 5.00"]) is None
    assert r.component_total(lines + ["Tax 1.00"]) is None
    assert r.component_total(["Total 15"]) is None


def test_warning_and_retake():
    assert r.total_warning(["Subtotal 400", "Tax 10", "Tip 5"], 41501)
    assert not r.total_warning(["Subtotal 400", "Tax 10", "Tip 5"], 41500)
    with pytest.raises(ValueError, match="Retake.*manual"):
        r.read(Image.new("RGB", (300, 300), "white"))
