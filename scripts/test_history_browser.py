"""Headless desktop/mobile integration checks for the Season Review.
Run after installing Playwright and Chromium: python scripts/test_history_browser.py
"""
from pathlib import Path
import subprocess
import sys
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8766"
SHOTS = ROOT / "review-screenshots"


def run():
    SHOTS.mkdir(exist_ok=True)
    with subprocess.Popen([sys.executable, "-m", "http.server", "8766", "--bind", "127.0.0.1"],
                          cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as server:
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                errors = []
                page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(BASE + "/history.html?season=2026", wait_until="networkidle")
                page.wait_for_selector("#history-content", state="visible")
                assert page.locator("#league-rows tr").count() == 10
                assert page.locator("#team-peak").inner_text() == "86.0"
                assert page.locator("#team-peak-date").inner_text() == "Jun 26 · league #1"
                assert page.locator("#team-final-recent").inner_text() == "39.4"
                page.screenshot(path=SHOTS / "desktop.png", full_page=True)
                page.locator('[data-scope="North"]').click()
                assert page.locator("#league-rows tr").count() == 5
                page.locator("#league-legend button").first.click()
                assert page.locator("#league-rows tr").count() == 4
                page.locator('[data-scope="South"]').click()
                assert page.locator("#league-rows tr").count() == 5
                page.locator("#league-date").focus()
                page.keyboard.press("Home")
                assert "Apr 2" in page.locator("#league-date-label").inner_text()
                page.locator('button[aria-label="Explore Amarillo Sod Poodles peak"]').click()
                assert page.locator("#team-peak").inner_text() == "82.2"
                page.locator("#jump-final").click()
                assert "Sep 13" in page.locator("#team-date-label").inner_text()
                page.locator("#jump-peak").click()
                assert "Aug 5" in page.locator("#team-date-label").inner_text()
                page.locator("#team-date").focus()
                page.keyboard.press("Home")
                assert page.locator("#team-sample-note").is_visible()
                page.locator("#team-chart").click(position={"x": 450, "y": 100})
                assert "Apr 2" not in page.locator("#team-date-label").inner_text()
                page.goto(BASE + "/", wait_until="networkidle")
                page.wait_for_selector("#power-rankings-body tr")
                assert page.get_by_role("link", name="2026 Season Review").is_visible()
                # The live dataset can change in later seasons. Test archival
                # labels and final values against the frozen 2026 data.
                page.goto(BASE + "/?season=2026", wait_until="networkidle")
                page.wait_for_selector('#power-rankings-body tr:has-text("Tulsa Drillers")')
                assert "Second-Half Berth Clinched" in page.locator("#playoff-races-body").inner_text()
                page.get_by_role("tab", name="Recent").click()
                assert "-0.0" not in page.locator("#power-rankings-body").inner_text()
                page.get_by_role("link", name="2026 Season Review").click()
                page.wait_for_selector("#history-content", state="visible")
                page.locator("#archive-link").click()
                assert "season=2026" in page.url
                page.wait_for_selector('#power-rankings-body tr:has-text("Tulsa Drillers")')
                assert page.get_by_role("link", name="2026 Season Review").is_visible()
                print("Desktop chart interactions and dashboard/archive navigation pass.")
                mobile = browser.new_page(viewport={"width":390,"height":844}, device_scale_factor=1,
                                          is_mobile=True, has_touch=True)
                mobile.on("pageerror", lambda error: errors.append(str(error)))
                mobile.goto(BASE + "/history.html?season=2026", wait_until="networkidle")
                mobile.wait_for_selector("#history-content", state="visible")
                mobile.screenshot(path=SHOTS / "mobile.png", full_page=True)
                assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                assert mobile.locator("#league-chart").bounding_box()["width"] < 390
                assert mobile.locator(".table-wrap").evaluate("(e)=>e.scrollWidth<=e.clientWidth")
                assert mobile.locator("#league-rows .mobile-cell-label").first.is_visible()
                assert all(mobile.locator("#league-rows tr").first.locator("td").nth(i).bounding_box()["x"] < 390 for i in range(6))
                mobile.locator('[data-scope="South"]').click()
                assert mobile.locator("#league-rows tr").count() == 5
                mobile.locator("#team-select").select_option("260")
                assert mobile.locator("#team-peak").inner_text() == "83.5"
                # Chart failure should never produce a fake alternate season.
                mobile.goto(BASE + "/history.html?season=2030", wait_until="networkidle")
                assert "could not be verified" in mobile.locator("#history-status").inner_text()
                assert not mobile.locator("#history-content").is_visible()
                assert not errors, errors
                print("Mobile layout, selection, and unavailable-season checks pass.")
                browser.close()
        finally:
            server.terminate()


if __name__ == "__main__":
    run()
