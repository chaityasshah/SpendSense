"""Optional end-to-end check of a running local app using invented CSV files."""

import argparse

from playwright.sync_api import expect, sync_playwright


def check(port, channel):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel, headless=True)
        a, b = browser.new_page(), browser.new_page()
        expect.set_options(timeout=20000)
        for page in (a, b):
            page.goto(f"http://127.0.0.1:{port}")
            expect(page.get_by_text("Recent transactions", exact=True)).to_be_visible()

        def click(page, name):
            page.get_by_role("button", name=name).first.click(timeout=10000)

        click(a, "Import data")
        a.get_by_text("Personal files", exact=True).last.click()
        text = b"Date,Narration,Amount,Reference,Balance\n2026-06-01,UniqueCheckMerchant,-450,TR1,450"
        files = [
            {"name": name, "mimeType": "text/csv", "buffer": content}
            for name, content in [
                ("part1.csv", text),
                ("copy.csv", text),
                (
                    "part2.csv",
                    text.replace(b"UniqueCheckMerchant", b"Paid to UniqueCheckMerchant")
                    + b"\n2026-06-04,AnotherShop,-50,TR2,400",
                ),
            ]
        ]
        a.locator('input[type="file"]').set_input_files(files)
        expect(a.get_by_text("Only the first copy", exact=False)).to_be_visible()
        choice = a.get_by_text("Combine with PART1", exact=True)
        if not choice.is_visible():
            a.get_by_text("File 3 · part2.csv", exact=True).click()
        choice.click(timeout=10000)
        a.get_by_text("I checked date order", exact=False).click()
        click(a, "Import and replace workspace")
        expect(a.get_by_text("₹500", exact=True).first).to_be_visible()
        click(a, "Forecast")
        expect(
            a.get_by_text("At least one complete month", exact=False)
        ).to_be_visible()
        click(b, "Transactions")
        expect(b.get_by_text("Synthetic data", exact=False).first).to_be_visible()
        b.get_by_placeholder("Search transactions").fill("UniqueCheckMerchant")
        b.get_by_placeholder("Search transactions").press("Enter")
        expect(b.get_by_text("No matching records.", exact=True)).to_be_visible()
        click(a, "Clear session")
        expect(a.get_by_text("No data", exact=True)).to_be_visible()
        click(b, "Overview")
        expect(b.get_by_text("Recent transactions", exact=True)).to_be_visible()
        browser.close()
        print(
            "Two browser sessions, overlapping CSVs, partial-month guard and reset passed."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8501)
    parser.add_argument("--channel", default=None)
    args = parser.parse_args()
    check(args.port, args.channel)
