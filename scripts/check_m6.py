"""Local synthetic receipt check using real OCR and two isolated sessions."""

import sys
from io import BytesIO

from playwright.sync_api import expect, sync_playwright
from reportlab.pdfgen.canvas import Canvas


def sample():
    buf = BytesIO()
    doc = Canvas(buf, pagesize=(400, 240))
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
    return buf.getvalue()


def check(port, capture=False):
    with sync_playwright() as driver:
        browser = driver.chromium.launch(
            channel="msedge" if sys.platform == "win32" else None
        )
        a, b = browser.new_page(), browser.new_page()
        expect.set_options(timeout=90000)
        for page in (a, b):
            page.goto(f"http://127.0.0.1:{port}")
            page.get_by_role("button", name="Scan receipts").click()
            expect(page.get_by_text("Upload scan", exact=True)).to_be_visible()

        def click(name):
            a.get_by_role("button", name=name, exact=False).click()

        a.locator('input[type="file"]').set_input_files(
            {"name": "mock.pdf", "mimeType": "application/pdf", "buffer": sample()}
        )
        click("Read locally")
        expect(a.get_by_label("Final total including tax and tip")).to_have_value(
            "450.07"
        )
        expect(a.locator('img[alt="Scan preview"]')).to_be_visible()
        expect(
            a.get_by_role("button", name="Add confirmed cash purchase")
        ).to_be_disabled()
        expect(b.get_by_label("Receipt merchant")).to_have_count(0)
        if capture:
            a.set_viewport_size({"width": 1440, "height": 1450})
            a.wait_for_timeout(1500)
            a.screenshot(path="docs/images/receipt.png", animations="disabled")
        total = a.get_by_label("Final total including tax and tip")
        total.fill("450.08")
        total.press("Enter")
        expect(a.get_by_text("Subtotal plus recognized", exact=False)).to_be_visible()
        expect(
            a.get_by_role("button", name="Add confirmed cash purchase")
        ).to_have_count(0)
        total.fill("450.07")
        total.press("Enter")
        expect(a.get_by_text("Subtotal plus recognized", exact=False)).to_have_count(0)
        a.get_by_text("I verified these details", exact=False).click()
        click("Add confirmed cash purchase")
        expect(a.get_by_text("Recent transactions", exact=True)).to_be_visible()
        expect(a.get_by_text("450", exact=False).first).to_be_visible()
        click("Undo cash entry")
        expect(a.get_by_text("No data", exact=True)).to_be_visible()
        expect(b.get_by_text("Upload scan", exact=True)).to_be_visible()
        from PIL import Image, ImageFilter

        image = Image.new("RGB", (480, 360), "white")
        image.paste("black", (100, 80, 380, 160))
        buf = BytesIO()
        image.filter(ImageFilter.GaussianBlur(30)).save(buf, format="PNG")
        b.locator('input[type="file"]').set_input_files(
            {"name": "blur.png", "mimeType": "image/png", "buffer": buf.getvalue()}
        )
        b.get_by_role("button", name="Read locally").click()
        expect(
            b.get_by_text(
                "Retake with sharper focus or use manual cash entry.", exact=False
            )
        ).to_be_visible()
        expect(
            b.get_by_role("button", name="Add confirmed cash purchase")
        ).to_have_count(0)
        browser.close()
        print("Local receipt preview, confirmation, posting, undo and isolation passed")


if __name__ == "__main__":
    check(int(sys.argv[1]), "--screenshots" in sys.argv)
