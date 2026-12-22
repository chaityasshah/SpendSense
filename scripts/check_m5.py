"""M5 acceptance on a local test instance using synthetic CSVs."""

import json
import sys
from datetime import date, timedelta

from playwright.sync_api import expect, sync_playwright


def check(port):
    with sync_playwright() as runner:
        browser = runner.chromium.launch(
            channel="msedge" if sys.platform == "win32" else None, headless=True
        )
        a, b = browser.new_page(), browser.new_page()
        expect.set_options(timeout=30000)
        for page in (a, b):
            page.goto(f"http://127.0.0.1:{port}")
            expect(page.get_by_text("Recent transactions", exact=True)).to_be_visible()

        def click(label):
            a.get_by_role("button", name=label).first.click()

        def see(label):
            expect(a.get_by_text(label, exact=False).first).to_be_visible()

        click("Import data")
        a.get_by_text("Personal files", exact=True).last.click()
        today = date.today()
        prior = today - timedelta(days=1)
        start = prior.replace(day=1)
        data = b"Date,Description,Amount,Reference,Statement Start,Statement End\n"
        for i in range(7):
            data += f"{prior},UniqueCheckMerchant,-100,U{i},{start},{today}\n".encode()
        data += f"{today},UniqueCheckMerchant,-{4100 if today.day == 1 else 3400},U7,{start},{today}\n".encode()
        a.locator('input[type="file"]').set_input_files(
            {"name": "bank.csv", "mimeType": "text/csv", "buffer": data}
        )
        a.get_by_text("I checked date order", exact=False).click()
        click("Import and replace workspace")
        see("4,100")
        a.get_by_text("Unusual purchases", exact=False).first.click()
        see("the median was")
        click("Dismiss observation")
        expect(a.get_by_text("Dismiss observation", exact=True)).to_have_count(0)
        click("Budgets")
        a.get_by_label("Limit (INR)").fill("5000")
        a.get_by_label("First warning (%)").first.fill("75")
        click("Save budget")
        see("82.0% used")
        see("900 left")
        click("Session settings")
        see("Sensitive financial data")
        with a.expect_download() as result:
            click("Export session JSON")
        snapshot = result.value.path().read_bytes()
        result.value.delete()
        obj = json.loads(snapshot)
        assert obj["thresholds"] == [75, 100] and obj["budgets"] == {"Overall": 500000}
        assert len(obj["dismissed"]) == 1
        click("Clear session")
        see("No data")
        click("Session settings")
        a.locator('input[type="file"]').set_input_files(
            {"name": "backup.json", "mimeType": "application/json", "buffer": snapshot}
        )
        click("Confirm restore and replace")
        see("4,100")
        for label in ("Today", "This week", "This month"):
            a.get_by_text(label, exact=True).first.click()
            see("Payments")
        see("900 left")
        expect(a.get_by_text("Unusual purchases", exact=False)).to_have_count(0)
        click("Budgets")
        see("82.0% used")
        expect(a.get_by_label("First warning (%)").first).to_have_value("75")
        b.get_by_role("button", name="Budgets").click()
        expect(b.get_by_text("Set a monthly limit", exact=False)).to_be_visible()
        browser.close()
        print(
            "M5 budgets, dismissal, thresholds, period switch, export, clear, restore and isolation passed"
        )


if __name__ == "__main__":
    check(int(sys.argv[1]))
