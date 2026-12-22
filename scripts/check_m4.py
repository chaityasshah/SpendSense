"""Local M4 browser acceptance with fictional CSVs only."""

import json
import sys

from playwright.sync_api import expect, sync_playwright


def check(port):
    with sync_playwright() as runner:
        browser = runner.chromium.launch(
            channel="msedge" if sys.platform == "win32" else None, headless=True
        )
        expect.set_options(timeout=15000)
        a, b = browser.new_page(), browser.new_page()
        for page in (a, b):
            page.goto(f"http://127.0.0.1:{port}")
            expect(page.get_by_text("Recent transactions", exact=True)).to_be_visible()

        def click(label):
            a.get_by_role("button", name=label).first.click(timeout=15000)

        def see(label):
            expect(a.get_by_text(label, exact=False).first).to_be_visible()

        def export():
            click("Session settings")
            see("Sensitive financial data")
            with a.expect_download(timeout=15000) as result:
                click("Export session JSON")
            data = result.value.path().read_bytes()
            result.value.delete()
            return data

        click("Import data")
        a.get_by_text("Personal files", exact=True).last.click()
        data = b"Date,Description,Amount,Reference,Statement Start,Statement End\n"
        for month in range(1, 4):
            data += f"2025-0{month}-06,UPI/Netflix UniqueCheckMerchant,-649,R{month},2025-01-01,2025-03-31\n".encode()
        a.locator('input[type="file"]').set_input_files(
            {"name": "bank.csv", "mimeType": "text/csv", "buffer": data}
        )
        a.get_by_text("I checked date order", exact=False).click()
        click("Import and replace workspace")
        see("649")
        click("Subscriptions")
        see("7,788")
        for status in ("Confirmed", "Dismissed", "Edited"):
            if status == "Edited":
                a.get_by_text("Edit renewal estimate", exact=True).click()
                a.get_by_label("Charge (INR)").fill("699.01")
                click("Save estimate")
                see("8,388.12")
            else:
                click("Confirm" if status == "Confirmed" else "Dismiss")
            see(f"Netflix · {status}")
            snapshot = export()
            assert json.loads(snapshot)["subscriptions"]["netflix"][0] == status
            click("Clear session")
            see("No data")
            click("Session settings")
            see("Restore session JSON")
            a.locator('input[type="file"]').set_input_files(
                {
                    "name": "backup.json",
                    "mimeType": "application/json",
                    "buffer": snapshot,
                }
            )
            click("Confirm restore and replace")
            see("649")
            click("Subscriptions")
            see(f"Netflix · {status}")
        b.get_by_role("button", name="Subscriptions").click()
        expect(b.get_by_text("Netflix · Suggested", exact=False)).to_be_visible()
        browser.close()
        print(
            "M4 confirmed, dismissed, edited, export, clear, restore and isolation passed"
        )


if __name__ == "__main__":
    check(int(sys.argv[1]))
