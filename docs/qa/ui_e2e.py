"""Browser end-to-end test of the main user journey, driven through the real UI.

Usage: python ui_e2e.py http://localhost:3000 /path/to/sample_data/10wt_batio3.csv [out_dir]
Creates an experiment on the Upload page, uploads a recording, runs the analysis, opens the result pages, generates a
PDF report and downloads it. Fails on any console error or any HTTP response >= 400 that the step did not expect.
"""
import sys
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000"
FILE = sys.argv[2]
OUT = Path(sys.argv[3] if len(sys.argv) > 3 else "ui_e2e_out")
OUT.mkdir(parents=True, exist_ok=True)
NAME = f"UI journey {int(time.time())}"
console_errors, bad_responses, steps = [], [], []


def step(msg):
    steps.append(msg)
    print("OK  ", msg, flush=True)


with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1440, "height": 900}, accept_downloads=True)
    page.on("console", lambda m: m.type == "error" and console_errors.append(m.text))
    page.on("response", lambda r: r.status >= 400 and bad_responses.append(f"{r.status} {r.request.method} {r.url}"))

    page.goto(f"{BASE}/upload")
    page.fill("#exp-name", NAME)
    page.get_by_role("combobox", name="Composition").click()
    page.get_by_role("option").filter(has_text="10").first.click()
    page.get_by_role("button", name="Create experiment").click()
    expect(page.get_by_text(f'Created "{NAME}".')).to_be_visible(timeout=15000)
    step("experiment created from the Upload page")

    page.fill("#up-end", "200")
    page.set_input_files("[data-testid=file-input]", FILE)
    expect(page.get_by_text("Uploaded", exact=False).first).to_be_visible(timeout=60000)
    step("recording uploaded and inspected")

    run = page.get_by_role("button", name="Run analysis")
    expect(run).to_be_enabled(timeout=15000)
    run.click()
    expect(page.get_by_text("Analysis complete")).to_be_visible(timeout=240000)
    step("analysis completed in the background job")

    page.get_by_role("link", name="Open experiment").click()
    page.wait_for_url("**/experiments/*", timeout=15000)
    exp_id = page.url.rstrip("/").split("/")[-1]
    expect(page.get_by_text("Detected taps")).to_be_visible(timeout=20000)
    page.screenshot(path=str(OUT / "experiment.png"), full_page=True)
    step(f"experiment page shows the analysis ({exp_id})")

    for path, text in [("taps", "Per-tap features"), ("anomaly", "A flag is not a diagnosis"), ("drift", "Sensitivity over time"),
                       ("signal", "Time domain")]:
        page.goto(f"{BASE}/{path}?exp={exp_id}")
        expect(page.get_by_text(text).first).to_be_visible(timeout=30000)
        page.wait_for_timeout(1500)
        page.screenshot(path=str(OUT / f"{path}.png"), full_page=True)
        step(f"{path} page renders for the new recording")

    page.goto(f"{BASE}/reports")
    expect(page.get_by_role("checkbox", name=NAME)).to_be_visible(timeout=20000)  # experiment list has loaded
    expect(page.get_by_role("button", name="Generate PDF")).to_be_enabled(timeout=20000)
    page.fill("input[value^='Smart Insole']", f"Report for {NAME}")
    for box in page.get_by_role("checkbox").all():
        label = box.get_attribute("aria-label") or ""
        if label in (NAME,) and box.get_attribute("data-state") != "checked":
            box.click()
    page.get_by_role("button", name="Generate PDF").click()
    row = page.get_by_role("row").filter(has_text=f"Report for {NAME}")
    expect(row.get_by_role("link", name="PDF")).to_be_visible(timeout=180000)
    with page.expect_download(timeout=60000) as dl:
        row.get_by_role("link", name="PDF").click()
    pdf = OUT / "report.pdf"
    dl.value.save_as(pdf)
    head = pdf.read_bytes()[:5]
    assert head == b"%PDF-", head
    step(f"report generated and downloaded ({pdf.stat().st_size // 1024} kB, valid PDF header)")

    page.reload()
    expect(page.get_by_text(f"Report for {NAME}")).to_be_visible(timeout=15000)
    step("report still listed after a reload (persisted)")
    browser.close()

print(f"\nsteps passed: {len(steps)}")
print("console errors:", console_errors or "none")
print("HTTP responses >= 400:", bad_responses or "none")
sys.exit(1 if console_errors or bad_responses else 0)
