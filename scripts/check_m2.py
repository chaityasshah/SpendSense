"""Exercise the M2 local workflow in two browser contexts with synthetic data."""

import json
import sys
from datetime import date

from playwright.sync_api import expect, sync_playwright


def check(port):
    with sync_playwright() as driver:
        browser = driver.chromium.launch(
            channel="msedge" if sys.platform == "win32" else None, headless=True
        )
        expect.set_options(timeout=12000)
        a, b = browser.new_page(), browser.new_page()

        def click(label):
            a.get_by_role("button", name=label).first.click(timeout=12000)

        def see(value):
            expect(a.get_by_text(value, exact=False).first).to_be_visible()

        def upload(files):
            a.locator('input[type="file"]').set_input_files(
                [
                    {
                        "name": name,
                        "mimeType": "text/csv",
                        "buffer": b"Date,Description,Amount,Reference\n"
                        + data.replace(
                            b"2026-06-01", date.today().isoformat().encode()
                        ).replace(b"2026-06-02", date.today().isoformat().encode()),
                    }
                    for name, data in files
                ]
            )

        for page in (a, b):
            page.goto(f"http://127.0.0.1:{port}")
            expect(page.get_by_text("Recent transactions", exact=True)).to_be_visible()
        click("Import data")
        a.get_by_text("Personal files", exact=True).last.click()
        upload(
            [
                (
                    "bank.csv",
                    b"2026-06-01,Card payment,-5000,C1\n2026-06-01,Wallet load,-1000,W1",
                )
            ]
        )
        a.get_by_text("I checked date order", exact=False).click()
        click("Import and replace workspace")
        see("6,000 in possible transfers")
        click("Import data")
        a.get_by_text("Personal files", exact=True).last.click()
        upload(
            [
                (
                    "card.csv",
                    b"2026-06-01,Card payment,5000,C1\n2026-06-02,Netflix,-649,N1",
                ),
                (
                    "wallet.csv",
                    b"2026-06-01,Wallet load,1000,W1\n2026-06-02,Uber,-150,U1",
                ),
            ]
        )
        a.get_by_text("I checked date order", exact=False).click()
        click("Append to workspace")
        see("799")
        a.get_by_text("Add or edit cash", exact=True).click()
        a.get_by_label("Cash merchant").fill("UniqueCheckMerchant")
        a.get_by_label("Cash amount (INR)").fill("250")
        click("Save cash purchase")
        see("1,049")
        click("Session settings")
        see("Sensitive financial data")
        with a.expect_download(timeout=12000) as download:
            click("Export session JSON")
        file = download.value
        assert file.suggested_filename.startswith("spendsense-session-")
        data = file.path().read_bytes()
        file.delete()
        assert json.loads(data)["history"][-1][0] == "cash"
        click("Clear session")
        see("No data")
        click("Session settings")
        see("Restore session JSON")
        a.locator('input[type="file"]').set_input_files(
            {"name": "backup.json", "mimeType": "application/json", "buffer": data}
        )
        click("Confirm restore and replace")
        see("1,049")
        click("Session settings")
        see("Restore session JSON")
        a.locator('input[type="file"]').set_input_files(
            {"name": "bad.json", "mimeType": "application/json", "buffer": b"{"}
        )
        click("Confirm restore and replace")
        see("Invalid session data")
        click("Undo cash entry")
        see("799")
        b.get_by_role("button", name="Session settings").click()
        expect(
            b.get_by_text("Import statements or add cash", exact=False)
        ).to_be_visible()
        assert b.get_by_role("button", name="Export session JSON").count() == 0
        browser.close()
        print(
            "M2 warning, append, cash, JSON restore, failed restore, undo and isolation passed"
        )


if __name__ == "__main__":
    check(int(sys.argv[1]))
