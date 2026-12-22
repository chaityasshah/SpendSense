"""Local headless smoke check. Uses generated data only."""

import sys

from playwright.sync_api import expect, sync_playwright

from scripts.import_fixtures import excel, pdf


def check(port):
    with sync_playwright() as driver:
        browser = driver.chromium.launch(
            channel="msedge" if sys.platform == "win32" else None, headless=True
        )
        expect.set_options(timeout=30000)
        a, b = browser.new_page(), browser.new_page()
        for page in a, b:
            page.goto(f"http://127.0.0.1:{port}")
            expect(page.get_by_text("Recent transactions", exact=True)).to_be_visible()

        def click(label):
            a.get_by_role("button", name=label).first.click()

        def upload(ext, buf):
            click("Import data")
            a.get_by_text("Personal files", exact=True).last.click()
            a.locator('input[type="file"]').set_input_files(
                {
                    "name": "synthetic." + ext,
                    "mimeType": "application/pdf"
                    if ext == "pdf"
                    else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    "buffer": buf,
                }
            )

        def see(text):
            expect(a.get_by_text(text, exact=False).first).to_be_visible()

        def commit():
            a.get_by_text("I checked date order", exact=False).click()
            click("Import and replace workspace")
            see("Recent transactions")
            see("450")

        upload("xlsx", excel())
        a.get_by_role("combobox", name="File 1 worksheet").click()
        a.get_by_role("option", name="Data", exact=True).click()
        see("Header row 2")
        commit()
        upload("pdf", pdf(password="SecretMarkerM3"))
        see("wrong PDF password")
        box = a.locator('input[type="password"]').first
        box.fill("SecretMarkerM3")
        box.press("Enter")
        see("credits match the summary")
        commit()
        upload("pdf", b"PrivateMarkerM3")
        see("File corrupt")
        click("Cancel import")
        see("450")
        expect(b.get_by_text("Synthetic data", exact=False).first).to_be_visible()
        browser.close()
        print(
            "M3 workbook, password PDF, failed import, cancellation and second session passed"
        )


if __name__ == "__main__":
    check(sys.argv[1])
