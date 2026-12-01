"""Real browser E2E, failure recovery and optional release-media capture.

Run from a checkout: python scripts/ui_acceptance.py [--media docs/media].
Use CALBENCH_BROWSER_EXECUTABLE for an existing Chromium binary, or install
the Playwright Chromium browser with python -m playwright install chromium.
"""
import argparse
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from calendar_bench.audit import verify
from calendar_bench.samples import make_sample
from calendar_bench.web import FILES, studio_server


def check(media=None):
    with tempfile.TemporaryDirectory() as tmp, studio_server(port=0) as server, sync_playwright() as pw:
        tmp = Path(tmp)
        if media:
            media.mkdir(parents=True, exist_ok=True)
        service = threading.Thread(target=server.serve_forever, daemon=True)
        service.start()
        url = "http://127.0.0.1:%d" % server.server_address[1]
        launch = {"headless": True}
        if os.environ.get("CALBENCH_BROWSER_EXECUTABLE"):
            launch["executable_path"] = os.environ["CALBENCH_BROWSER_EXECUTABLE"]
        browser = pw.chromium.launch(**launch)
        opts = dict(viewport={"width": 1380, "height": 940}, device_scale_factor=1, accept_downloads=True)
        if media:
            opts.update(record_video_dir=str(tmp / "video"), record_video_size={"width": 1380, "height": 940})
        ctx = browser.new_context(**opts)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        def pause(ms=1200):
            if media:
                page.wait_for_timeout(ms)
        def tab(name):
            page.locator('[data-view="%s"]' % name).click()
        page.goto(url)
        expect(page.locator("#results")).to_be_visible(timeout=30000)
        expect(page.locator("#datePlate button")).to_have_count(366)
        expect(page.locator("#yearPlate button")).to_have_count(366)
        expect(page.locator("#dateFoot")).to_contain_text("1 dropped")
        if media:
            page.screenshot(path=str(media / "review.png"))
        pause(2100)
        page.locator('#yearPlate [data-day="2000-03-01"]').click()
        expect(page.locator("#detail")).to_contain_text("2000-02-30 → 2000-03-01")
        pause(1900)
        page.get_by_role("button", name="Trace in ledger").click()
        expect(page.locator("#lrows")).to_contain_text("101.0")
        pause()
        page.locator("#ls").select_option("")
        page.locator("#lq").fill("2000-02-30")
        expect(page.locator("#lrows tr")).to_have_count(2)
        expect(page.locator("#lrows")).to_contain_text("dropped")
        if media:
            page.screenshot(path=str(media / "ledger.png"))
        pause(1800)
        tab("stats")
        expect(page.locator("#statTable")).to_contain_text("460.0")
        total = page.locator("#statTable tr").filter(has_text="Observed total").locator("td").all_text_contents()
        assert [float(x) for x in total] == [460, 359, 460], total
        if media:
            page.screenshot(path=str(media / "comparison.png"))
        pause(2200)
        page.locator("#sp").select_option("DJF")
        expect(page.locator("#statTable")).to_contain_text("190.0")
        pause(1200)
        page.locator("#configure").click()
        page.locator("#gap").select_option("linear")
        pause(1500)
        page.locator("#run").click()
        expect(page.locator("#policy")).to_have_text("State gaps: interpolate interior", timeout=30000)
        page.locator("#variable").select_option("tas")
        expect(page.locator("#datePlate .interpolated")).not_to_have_count(0)
        page.locator("#datePlate .interpolated").first.click()
        expect(page.locator("#detail")).to_contain_text("Anchors")
        pause(1900)
        tab("exports")
        expect(page.locator("#fileList a")).to_have_count(7)
        pause(1800)
        download_dir = tmp / "downloads"
        download_dir.mkdir()
        for name in FILES:
            with page.expect_download() as dl:
                page.locator('a[download="%s"]' % name).click()
            assert not dl.value.failure()
            dl.value.save_as(download_dir / name)
        verify(download_dir)
        pause(900)
        if media:
            video = page.video
            ctx.close()
            import imageio_ffmpeg
            # Transcode actual Playwright frames; no simulated frames or UI mockups.
            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
            subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video.path()),
                            "-an", "-c:v", "libx264", "-crf", "22", "-pix_fmt", "yuv420p", "-movflags",
                            "+faststart", str(media / "walkthrough.mp4")], check=True)
            subprocess.run([ffmpeg, "-v", "error", "-i", str(media / "walkthrough.mp4"), "-f", "null", "-"], check=True)
            ctx = browser.new_context(viewport=opts["viewport"], accept_downloads=True)
            page = ctx.new_page()
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(url)
            expect(page.locator("#results")).to_be_visible(timeout=30000)
        # Keyboard-only exploration, pagination, empty query and recovery.
        tab("plates")
        cell = page.locator('#datePlate [data-day="2000-01-01"]')
        cell.focus()
        cell.press("ArrowRight")
        expect(page.locator("#detail")).to_contain_text("2000-01-02")
        tab("ledger")
        page.locator("#next").click()
        expect(page.locator("#rowcount")).to_contain_text("16–30")
        page.locator("#lq").fill("no-such-day")
        expect(page.locator("#lrows")).to_contain_text("No matching days")
        page.locator("#lq").fill("")
        expect(page.locator("#rowcount")).to_contain_text("1–15")
        # Invalid input cannot replace the successful result; recovery does not require restarting.
        page.locator("#configure").click()
        bad = tmp / "malformed.nc"
        bad.write_bytes(b"not a NetCDF file")
        page.locator("#upload").set_input_files(bad)
        expect(page.locator("#notice")).to_contain_text("classic NetCDF3")
        expect(page.locator("#results")).to_be_visible()
        good = tmp / "noleap.nc"
        make_sample("noleap", good)
        page.locator("#upload").set_input_files(good)
        expect(page.locator("#sourceInfo")).to_contain_text("noleap.nc")
        page.locator("#run").click()
        expect(page.locator("#notice")).to_contain_text("declare its role")
        page.get_by_label("tas role").select_option("state")
        page.locator("#target").select_option("360_day")
        page.locator("#run").click()
        expect(page.locator("#route")).to_contain_text("noleap  →  360_day", use_inner_text=True, timeout=30000)
        expect(page.locator("#datePlate button")).to_have_count(360)
        assert page.locator("#variable option").all_text_contents() == ["tas"]
        # A second open tab must not replace the first tab's input or exports.
        tab("exports")
        first_url = page.locator('a[download="stats.csv"]').get_attribute("href")
        first_stats = page.request.get(url + first_url).body()
        assert b"source,tas,state" in first_stats and b",pr,amount" not in first_stats
        other = ctx.new_page()
        other.goto(url)
        expect(other.locator("#results")).to_be_visible(timeout=30000)
        other.locator('[data-view="exports"]').click()
        other_url = other.locator('a[download="stats.csv"]').get_attribute("href")
        assert first_url != other_url
        assert b",pr,amount" in page.request.get(url + other_url).body()
        assert page.request.get(url + first_url).body() == first_stats
        other.close()
        page.locator("#configure").click()
        page.locator("#demo").select_option("proleptic_gregorian")
        page.locator("#loadDemo").click()
        expect(page.locator("#sourceInfo")).to_contain_text("731 source days")
        page.locator("#target").select_option("noleap")
        page.locator("#run").click()
        expect(page.locator("#datePlate button")).to_have_count(365, timeout=30000)
        page.set_viewport_size({"width": 375, "height": 780})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Mobile page overflows"
        tab("stats")
        expect(page.locator("#statTable")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Mobile statistics overflow"
        if media:
            page.screenshot(path=str(media / "mobile.png"))
        # Guard checks: no unknown downloads, forged Host, or cross-origin mutation.
        assert page.request.get(url + "/download/nope").status == 404
        assert page.request.get(url + "/", headers={"Host": "not-local.test"}).status == 403
        assert page.request.post(url + "/api/run", headers={"Origin": "https://not-local.test"}, data={}).status == 403
        assert not errors, errors
        print("Browser PASS: date cells, keyboard, leap pulse, both ledger rows, seasonal statistics, state interpolation, seven verified downloads, pagination, bad upload recovery, explicit roles, three source/target calendars, independent tab exports, mobile layout, loopback guards.")
        if media:
            print("Wrote real browser screenshots and decoded H.264 recording:", media)
            make_cover(browser, media)
        ctx.close()
        browser.close()
        server.shutdown()
        service.join()


def make_cover(browser, media):
    """Render the editable cover composition, including the actual review screenshot."""
    import base64
    html = (ROOT / "docs" / "cover-template.html").read_text(encoding="utf-8")
    html = html.replace("media/review.png", "data:image/png;base64," + base64.b64encode((media / "review.png").read_bytes()).decode())
    pg = browser.new_page(viewport={"width": 1280, "height": 640})
    pg.set_content(html, wait_until="load")
    pg.screenshot(path=str(media / "cover.png"))
    pg.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=Path, help="Also save real review images and a silent MP4 capture")
    check(parser.parse_args().media)
