"""Run isolated Streamlit processes with synthetic probes. No external service needed."""

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

MARKERS = (
    b"UniqueCheckMerchant",
    b"SecretMarkerM3",
    b"PrivateMarkerM3",
    b"Test market",
    b"Corner Cafe",
)


@contextmanager
def server(entry):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(
            os.environ,
            TEMP=tmp,
            TMP=tmp,
            TMPDIR=tmp,
            SPENDSENSE_LOCAL="1",
            HOME=tmp,
            USERPROFILE=tmp,
            XDG_CACHE_HOME=tmp,
            PYTHONDONTWRITEBYTECODE="1",
        )
        log = bytearray()
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                entry,
                "--server.headless=true",
                "--server.address=127.0.0.1",
                f"--server.port={port}",
            ],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        drain = threading.Thread(target=lambda: log.extend(proc.stdout.read()))
        drain.start()

        def check_files():
            for path in Path(tmp).rglob("*"):
                if path.is_file():
                    contents = path.read_bytes()
                    assert not any(marker in contents for marker in MARKERS), (
                        "Probe in server file"
                    )

        try:
            for _ in range(90):
                if proc.poll() is not None:
                    raise RuntimeError("Streamlit stopped during startup")
                try:
                    with urlopen(
                        f"http://127.0.0.1:{port}/_stcore/health", timeout=1
                    ) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.4)
            else:
                raise TimeoutError("Streamlit failed to start")
            yield port, check_files
        finally:
            proc.terminate()
            proc.wait(timeout=20)
            drain.join()
            assert not any(marker in log for marker in MARKERS), "Probe in server logs"
            check_files()
            print(
                entry,
                "server logs and temporary directory marker checks passed",
                flush=True,
            )


def demo(port, capture):
    with sync_playwright() as driver:
        browser = driver.chromium.launch(
            channel="msedge" if sys.platform == "win32" else None
        )
        page = browser.new_page(
            viewport={"width": 1440, "height": 1000}, device_scale_factor=1
        )
        expect.set_options(timeout=30000)
        page.goto(f"http://127.0.0.1:{port}")
        for label, ready in [
            ("Overview", "Recent transactions"),
            ("Forecast", "Actual vs predicted"),
            ("Import data", "Try the three supported layouts"),
            ("AA Simulation", "Simulation accounts"),
            ("Session settings", "Session settings"),
        ]:
            if label != "Overview":
                page.get_by_role("button", name=label).first.click()
            if label == "Session settings":
                expect(page.get_by_role("heading", name=ready)).to_be_visible()
            else:
                expect(page.get_by_text(ready, exact=True).first).to_be_visible()
            expect(page.locator('input[type="file"]')).to_have_count(0)
            expect(page.get_by_text("Personal files", exact=True)).to_have_count(0)
            expect(page.get_by_role("button", name="Scan receipts")).to_have_count(0)
            if label == "AA Simulation":
                for action, expected in [
                    ("Request Simulation consent", "Simulation consent · Pending"),
                    ("Approve Simulation access", "Simulation consent · Approved"),
                    (
                        "Fetch Simulation records",
                        "Simulation records retrieved and reconciled.",
                    ),
                    (
                        "Fetch Simulation records",
                        "Already fetched. No duplicate rows added.",
                    ),
                    ("Revoke Simulation access", "Simulation consent · Revoked"),
                ]:
                    page.get_by_role("button", name=action).click()
                    expect(page.get_by_text(expected, exact=True).first).to_be_visible()
                    expect(page.locator('input[type="file"]')).to_have_count(0)
                    if capture and expected.startswith("Already fetched"):
                        page.set_viewport_size({"width": 1440, "height": 1320})
                        page.wait_for_timeout(1200)
                        page.screenshot(
                            path="docs/images/simulation.png", animations="disabled"
                        )
                expect(
                    page.get_by_role("button", name="Fetch Simulation records")
                ).to_have_count(0)
            if capture and label in ("Overview", "Forecast"):
                folder = Path("docs/images")
                folder.mkdir(exist_ok=True, parents=True)
                page.wait_for_timeout(1800)
                page.screenshot(
                    path=folder / (label.lower() + ".png"), animations="disabled"
                )
        browser.close()
        print("Hosted demo has no statement or session upload controls", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", action="store_true")
    parser.add_argument("--demo-only", action="store_true")
    opts = parser.parse_args()
    with server("cloud_demo.py") as (port, check):
        demo(port, opts.screenshots)
    if not opts.demo_only:
        with server("app.py") as (port, check):
            for module in [
                "check_browser",
                "check_m2",
                "check_m3",
                "check_m4",
                "check_m5",
                "check_m6",
            ]:
                args = [str(port)]
                if module == "check_browser":
                    args = ["--port", str(port)]
                    if sys.platform == "win32":
                        args += ["--channel", "msedge"]
                if module == "check_m6" and opts.screenshots:
                    args.append("--screenshots")
                subprocess.run(
                    [sys.executable, "-m", "scripts." + module, *args],
                    check=True,
                    timeout=210,
                )
                check()
