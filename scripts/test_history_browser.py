"""Headless desktop/mobile integration checks for the Season Review.
Run after installing Playwright and Chromium: python scripts/test_history_browser.py
"""
from pathlib import Path
from datetime import datetime, timezone
import json
import subprocess
import sys
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8766"
SHOTS = ROOT / "review-screenshots"


def check_preseason(browser, errors):
    # Always test the verified 2026 archive, even after real 2027 data arrives.
    archive = json.loads((ROOT / "data/archive/2026/standings.json").read_text())
    catalog = {"schema_version": 1, "seasons": [{"season": 2026,
        "source_commit": "308d4c8e50fdda11a67c045b8a29c42045ce5124"}]}
    for viewport, mobile in [({"width": 1440, "height": 1000}, False),
                             ({"width": 390, "height": 844}, True)]:
        page = browser.new_page(viewport=viewport, device_scale_factor=1,
                                is_mobile=mobile, has_touch=mobile)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.clock.set_fixed_time(datetime(2026, 12, 24, 18, tzinfo=timezone.utc))
        page.route("**/data/standings.json", lambda route: route.fulfill(json=archive))
        page.route("**/data/archive/index.json", lambda route: route.fulfill(json=catalog))
        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_selector('#power-rankings-body tr:has-text("Ozarks Springbirds")')
        assert "2027 Preseason" in page.locator("#last-updated").inner_text()
        assert "April 2, 2027" in page.locator("#last-updated").inner_text()
        assert "Neutral preview" in page.locator("#archive-notice").inner_text()
        assert page.get_by_role("link", name="2026 Archive").is_visible()
        assert page.get_by_role("link", name="2026 Season Review").is_visible()
        for tab in ("Overall", "First Half", "Second Half", "Recent"):
            page.get_by_role("tab", name=tab).click()
            rows = page.locator("#power-rankings-body tr")
            assert rows.count() == 10
            names = []
            for i in range(10):
                cells = [v.strip() for v in rows.nth(i).locator("td").all_text_contents()]
                assert cells[0:3] == ["—", "50.0", "—"], cells
                assert cells[4] == "0-0", cells
                assert cells[5] == "—", cells
                assert cells[9] == "—", cells
                assert all(float(v) == 0 for v in cells[6:9]), cells
                names.append(cells[3])
            assert "Wichita Turbo Tubs" in names
            assert "Ozarks Springbirds" in names
            assert "Wichita Wind Surge" not in names
            assert "Springfield Cardinals" not in names
            assert names == sorted(names, key=str.casefold)
        assert "No preseason odds" in page.locator("#playoff-races-body").inner_text()
        assert not page.locator("#playoff-forecast-summary").inner_text().strip()
        assert "No regular-season games" in page.locator("#previous-games-body").inner_text()
        assert "60%" in page.locator("#recent-formula-note").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.get_by_role("tab", name="Overall").click()
        page.screenshot(path=SHOTS / ("preseason-mobile.png" if mobile else "preseason-desktop.png"), full_page=True)
        page.get_by_role("link", name="2026 Archive").click()
        page.wait_for_selector('#power-rankings-body tr:has-text("Springfield Cardinals")')
        assert "Archived snapshot" in page.locator("#last-updated").inner_text()
        assert "Second-Half Berth Clinched" in page.locator("#playoff-races-body").inner_text()
        page.get_by_role("link", name="Current dashboard").click()
        page.wait_for_selector('#power-rankings-body tr:has-text("Ozarks Springbirds")')
        if not mobile:
            # Substitute a synthetic published 2027 dataset, without touching any
            # checked-in files. Verified new-season JSON must bypass the preview
            # even if the official standings still have zero completed games.
            rows = [{"team_id": t["team_id"], "team": t["team"], "division": t["division"],
                     "rank": 1, "record": "0-0", "pct": ".000", "power_score": 50,
                     "rs": 0, "ra": 0, "diff": 0, "owp": ".500", "last10": "0-0"}
                    for t in archive["views"]["overall"]["teams"]]
            for row in rows:
                if row["team_id"] == 440:
                    row["team"] = "Ozarks Springbirds"
                elif row["team_id"] == 3898:
                    row["team"] = "Wichita Turbo Tubs"
            live_fixture = {"season": 2027, "last_updated": "2027-04-02T12:00:00Z",
                "season_state": {"no_completed_games": True, "active_half": 1, "active_half_label": "First Half"},
                "views": {"overall": {"key": "overall", "teams": rows}},
                "previous_games": [], "playoff_forecast": {"status": "active"}}
            page.unroute("**/data/standings.json")
            page.route("**/data/standings.json", lambda route: route.fulfill(json=live_fixture))
            page.goto(BASE + "/", wait_until="networkidle")
            page.wait_for_selector('#power-rankings-body tr:has-text("Tulsa Drillers")')
            assert "Last updated:" in page.locator("#last-updated").inner_text()
            assert "Opening Day" in page.locator("#archive-notice").inner_text()
            assert page.get_by_role("link", name="2027 Season").is_visible()
            assert "No preseason odds" not in page.locator("#playoff-races-body").inner_text()
        page.close()
    print("Desktop/mobile preseason display, archive navigation, and official data handoff pass.")


def run():
    SHOTS.mkdir(exist_ok=True)
    with subprocess.Popen([sys.executable, "-m", "http.server", "8766", "--bind", "127.0.0.1"],
                          cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as server:
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                errors = []
                check_preseason(browser, errors)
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
