"""Exercise local or published paired movies with Playwright Chromium."""

from __future__ import annotations

import argparse
import json
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright


class LocalFiles(SimpleHTTPRequestHandler):
    """Allow the media player to jump to a sample without downloading the full movie."""

    def log_message(self, *args):
        pass

    def send_head(self):
        if self.path.endswith(".mp4") and "Range" in self.headers:
            file = Path(self.translate_path(self.path))
            size = file.stat().st_size
            start = int(self.headers["Range"].split("=")[1].split("-")[0])
            if not 0 <= start < size:
                self.send_error(416)
                return None
            self.send_response(206)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(size - start))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{size - 1}/{size}")
            self.end_headers()
            stream = file.open("rb")
            stream.seek(start)
            return stream
        return super().send_head()

    def copyfile(self, *args):
        try:
            super().copyfile(*args)
        except (ConnectionResetError, BrokenPipeError):
            # Replacing the selected movie aborts the previous stream.
            pass


def log(event, **fields):
    print(json.dumps(dict(event=event, **fields)), flush=True)


def ready(page, slug, view=0):
    movie = slug + ("-field" if view else "")
    page.wait_for_function(
        """file => {
        const video=document.querySelector('#video')
        return !document.querySelector('#workspace').hidden && video.readyState>=1 &&
               video.currentSrc.endsWith('/'+file+'.mp4') && document.querySelectorAll('#series polyline').length===2 &&
               !video.seeking && !video.error
    }""",
        arg=movie,
    )
    assert page.locator("#video-error").is_hidden()


def frame(page, i, fps):
    page.wait_for_function(
        """([index,fps]) => {
        const video=document.querySelector('#video')
        return !video.seeking && video.readyState>=2 && Number(document.querySelector('#seek').value)===index &&
             Math.floor(video.currentTime*fps+.0001)===index
    }""",
        arg=[i, fps],
    )


def fit(page):
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), page.url
    assert page.locator("#series polyline").count() == 2
    assert page.evaluate(
        """[...document.querySelectorAll('#series polyline')].every(l=>!l.getAttribute('points').includes('NaN'))"""
    )
    assert page.evaluate("""[...document.querySelectorAll('#series text')].every(el=>{
      const b=el.getBoundingClientRect()
      return b.left>=0 && b.right<=innerWidth
    })""")


def check_liquids(page):
    panel = page.locator("#liquids")
    panel.locator("summary").click()
    assert panel.locator("table").is_visible()
    rows = panel.locator("tbody tr")
    cells = [row.locator("th, td").all_text_contents() for row in rows.all()]
    assert cells == [
        ["Water", "1.333", "−7.82°", "44.06%"],
        ["Ethanol", "1.361", "−6.06°", "45.10%"],
        ["Exact match", "1.470", "0.00°", "0.00%"],
        ["Glycerin", "1.473", "+0.15°", "12.89%"],
    ], cells
    for key, name in (("summary", "liquids"), ("traces", "liquid-traces")):
        assert (
            panel.locator(f"#liquid-{key}").get_attribute("href")
            == f"traces/moving-jar-{name}.csv"
        )
    fit(page)
    panel.locator("summary").click()


def check_page(browser, root: Path, out: Path, url: str, full: bool, screenshots: bool):
    def capture(element, name):
        if screenshots:
            element.screenshot(path=out / f"{name}.png")

    clips = json.loads((root / "clips.json").read_text())
    observations = json.loads((root / "measurements.json").read_text())
    failures = []
    page = browser.new_page(
        viewport={"width": 1366, "height": 800}, reduced_motion="reduce"
    )
    page.set_default_timeout(30000)
    page.on("pageerror", lambda error: failures.append(str(error)))
    page.on(
        "response",
        lambda r: failures.append((r.status, r.url)) if r.status >= 400 else None,
    )
    page.on(
        "console",
        lambda msg: (
            log("console", level=msg.type, text=msg.text[:300])
            if msg.type == "error"
            else None
        ),
    )
    page.goto(url, wait_until="domcontentloaded")
    ready(page, "moving-jar")
    page.wait_for_function(
        "Array.from(document.images).every(im=>im.complete&&im.naturalWidth>0)"
    )
    fit(page)
    assert page.locator("#video").evaluate("v=>v.paused")
    ax = page.context.new_cdp_session(page)
    ax.send("Accessibility.enable")
    roles = ax.send("Accessibility.getFullAXTree")["nodes"]
    names = {
        n["name"]["value"]
        for n in roles
        if n.get("role", {}).get("value") in ("button", "slider", "combobox")
        and "name" in n
    }
    assert {
        "Sample",
        "Measurement",
        "Playback speed",
        "Play from start",
        "Previous sample",
        "Next sample",
    } <= names, names
    ax.send("LayerTree.enable")
    paints = []
    ax.on("LayerTree.layerPainted", lambda event: paints.append(event["layerId"]))
    page.wait_for_timeout(200)
    paints.clear()
    page.wait_for_timeout(400)
    log(
        "idle",
        labels=len(names),
        paints=len(paints),
        chart_bottom=page.locator(".chart").evaluate(
            "el=>el.getBoundingClientRect().bottom"
        ),
    )
    ax.send("LayerTree.disable")
    ax.detach()
    capture(page, "desktop")
    capture(page.locator(".chart"), "chart")
    page.locator("#field").click()
    ready(page, "moving-jar", 1)
    capture(page, "field")
    page.locator("#primary").click()
    ready(page, "moving-jar")
    page.locator("#play").click()
    page.wait_for_function(
        "!video.paused && video.currentTime>.45 && Number(seek.value)<40"
    )
    page.locator("#play").click()
    page.wait_for_function("video.paused")
    page.locator("#rate").select_option("2")
    assert page.evaluate("video.playbackRate===2")
    page.locator("#loop").click()
    assert page.evaluate("!video.loop")
    page.locator("#loop").click()
    page.locator("#rate").select_option("1")
    page.locator("#seek").focus()
    page.keyboard.press("End")
    frame(page, 288, 30)
    page.locator("#previous").click()
    frame(page, 287, 30)
    page.locator("#next").click()
    frame(page, 288, 30)
    page.locator("#plot").click()
    page.wait_for_function("Number(seek.value)>100 && Number(seek.value)<180")
    i = int(page.locator("#seek").input_value())
    frame(page, i, 30)
    page.locator("#field").click()
    ready(page, "moving-jar", 1)
    frame(page, i, 30)
    page.locator("button[data-panel=b]").click()
    assert page.evaluate("player.dataset.panel==='b'")
    page.locator("#methods").click()
    assert page.locator("#methodDialog").is_visible()
    page.keyboard.press("Escape")
    if page.locator("#fullscreen").is_visible():
        page.locator("#fullscreen").click()
        page.wait_for_function("document.fullscreenElement===player")
        page.locator("#fullscreen").click()
        page.wait_for_function("!document.fullscreenElement")
    page.goto(url + "#moving-jar?view=field&panel=b&sample=73&signal=drive_mm")
    ready(page, "moving-jar", 1)
    frame(page, 73, 30)
    assert page.locator("#metric").input_value() == "drive_mm"
    page.locator("#seek").blur()
    page.keyboard.press("ArrowRight")
    frame(page, 74, 30)
    page.locator("#forward").click()
    ready(page, "tank-baffle")
    page.locator("#back").click()
    ready(page, "moving-jar")
    check_liquids(page)
    page.goto(url + "#moving-jar?liquids=1")
    ready(page, "moving-jar")
    page.locator("#liquids table").wait_for()
    assert page.locator("#liquids table").evaluate(
        "el=>el.getBoundingClientRect().top<innerHeight"
    )
    for name in ("window", "reflections"):
        assert page.locator(
            f"#liquids a[href='traces/moving-jar-{name}.csv']"
        ).is_visible()
    page.locator("#liquids a[href$='sample=144']").click()
    ready(page, "moving-jar")
    frame(page, 144, 30)
    assert page.locator("#metric").input_value() == "shift_mm"
    assert "−2.386" in page.locator("#readA").inner_text()
    log("controls", status="ok")
    for width in [390, 320, 768]:
        page.set_viewport_size({"width": width, "height": 844})
        page.wait_for_function("document.querySelector('#browse').offsetWidth>0")
        page.evaluate("window.scrollTo(0,0)")
        page.wait_for_timeout(100)
        fit(page)
        check_liquids(page)
        page.evaluate("window.scrollTo(0,0)")
        if width == 390:
            capture(page, "mobile")
            page.locator("#browse").click()
            page.locator("#mobileCatalog [data-slug=light-switch]").click()
            ready(page, "light-switch")
            page.locator("#field").click()
            page.locator("button[data-panel=a]").click()
            ready(page, "light-switch", 1)
            fit(page)
            capture(page, "mobile-map")
        page.locator("#browse").click()
        page.locator("#mobileCatalog [data-slug=moving-jar]").click()
        ready(page, "moving-jar")
    log("mobile", status="ok")
    if full:
        page.set_viewport_size({"width": 1280, "height": 800})
        for slug, clip in clips.items():
            page.locator(f"#catalog [data-slug={slug}]").click()
            ready(page, slug)
            assert page.locator("#liquids").is_visible() == (slug == "moving-jar")
            n, fps = clip["count"], clip["fps"]
            for field in observations[slug]["signals"]:
                page.locator("#metric").select_option(field)
                fit(page)
            for mode in (0, 1):
                page.locator("#field" if mode else "#primary").click()
                ready(page, slug, mode)
                actual = page.locator("#video").evaluate(
                    "v=>[v.duration,v.videoWidth,v.videoHeight]"
                )
                assert abs(actual[0] - n / fps) < 0.003 and actual[1:] == [1920, 704], (
                    slug,
                    mode,
                    actual,
                )
                for index in (0, n // 2, n - 1):
                    page.locator("#seek").evaluate(
                        "(s,i)=>{s.value=i; s.dispatchEvent(new Event('input'))}", index
                    )
                    frame(page, index, fps)
                page.locator("#play").click()
                page.wait_for_function("!video.paused && video.currentTime>.1")
                page.locator("#play").click()
                page.wait_for_function("video.paused")
            assert page.locator("#csv").get_attribute("href") == f"traces/{slug}.csv"
            if "control" in clip:
                page.locator("#control-title").click()
                assert page.locator("#long-traces").is_visible()
                assert (
                    page.locator("#long-traces").get_attribute("href")
                    == f"traces/{slug}-extended.csv"
                )
            if slug in {"dielectric-film", "droplet", "rotating-prism"}:
                page.evaluate("scrollTo(0,0)")
                capture(page, f"{slug}")
            log("pair", slug=slug, frames=n)
        page.goto(url + "videos.html")
        assert page.locator("article").count() == len(clips)
        assert page.locator("article a[href$='.mp4']").count() == 2 * len(clips)
        assert page.locator("article a[href$='.csv']").count() == len(clips) + 5 + 4
        capture(page, "directory")
    assert not failures, failures
    page.close()
    log("checked", url=url, full=full)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--url")
    ap.add_argument("--site", type=Path, default=Path(__file__).parent)
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--no-screenshots", action="store_true")
    args = ap.parse_args()
    args.out.mkdir()
    url = args.url
    if not url:
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(LocalFiles, directory=str(args.site))
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            check_page(
                browser, args.site, args.out, url, args.full, not args.no_screenshots
            )
        finally:
            browser.close()
    if not args.url:
        server.shutdown()


if __name__ == "__main__":
    main()
