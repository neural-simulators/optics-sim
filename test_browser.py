"""Exercise local or published paired movies with Playwright Chromium."""

from __future__ import annotations

import argparse
import csv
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


def check_floor(page, root: Path, url: str):
    data = json.loads((root / "floor.json").read_text())
    page.goto(url + "#light-switch?view=field")
    ready(page, "light-switch", 1)
    page.locator("#floor-link a").click()
    page.locator("#lab").wait_for()
    checks = page.locator("tbody tr")

    def summary(index):
        return checks.nth(index).locator("td").all_text_contents()

    assert summary(0) == ["9.50–9.75", "14.25–14.50"]
    assert summary(2) == ["12.809", "3.039"]
    assert summary(4) == ["1451.39", "305.49"]
    page.locator("#open").focus()
    page.keyboard.press("ArrowRight")
    assert "col=8" in page.url
    page.keyboard.press("ArrowUp")
    assert "row=6" in page.url
    page.keyboard.press("Enter")
    assert "row=7" in page.url and "col=7" in page.url
    page.locator("#quantity").select_option("first")
    for key in ("open", "screened"):
        assert page.locator("#" + key + " canvas").evaluate(
            "el=>el.getContext('2d').getImageData(64,64,1,1).data[3]===255"
        )
    page.locator("#screened").click(position={"x": 1, "y": 1})
    assert "row=0" in page.url and "col=0" in page.url
    page.locator("#places button[value='14,7']").click()
    assert summary(1) == ["5.137", "5.137"]
    assert summary(2) == ["8.604", "8.379"]
    page.locator("#seek").focus()
    page.keyboard.press("End")
    assert page.locator("#clock").text_content() == "At 128.00 ns"
    for metric in ("energy", "irradiance", "flash", "power"):
        page.locator("#metric").select_option(metric)
        label = page.locator("#series").get_attribute("aria-label")
        assert "time after emission in ns" in label and "undefined" not in label
        fit(page)
    page.reload()
    page.locator("#lab").wait_for()
    assert page.locator("#quantity").input_value() == "first"
    assert page.locator("#seek").input_value() == "511"
    assert summary(2) == ["8.604", "8.379"]
    with page.expect_download() as pending:
        page.locator("#download-meter").click()
    with pending.value.path().open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 512
    for j in range(2):
        label = f"T{j}_"
        power, dose = 0.0, 0.0
        for i, (row, gain) in enumerate(zip(rows, data["cases"][j]["patch_gain"][119])):
            assert (
                int(row["sample"]) == i
                and float(row["delay_ns"]) == data["times_ns"][i]
            )
            assert float(row["x_m"]) == 1.75 and float(row["y_m"]) == 0.0
            p = power + gain * 1000
            dose += (power + p) / 8
            power = p
            for key, expected in (
                ("power_mW", p),
                ("switch_pJ", dose),
                ("flash_bin_nJ", gain * 1000),
                ("irradiance_W_m2", p / 250),
            ):
                assert abs(float(row[label + key]) - expected) < 1e-11
    for w in (1366, 1024, 851, 768, 390, 320):
        page.set_viewport_size({"width": w, "height": 840})
        page.wait_for_function("""() => {
            const plot=document.querySelector('#plot')
            return Math.abs(plot.querySelector('polyline').points.getItem(511).x - (plot.clientWidth-10)) < .1
        }""")
        fit(page)
        assert page.evaluate("""Array.from(document.querySelectorAll('button.map')).every(el=>{
            const floor=el.getBoundingClientRect()
            const square=el.querySelector('.box').getBoundingClientRect()
            return Math.abs(floor.right-square.right)<.05 &&
                Math.abs((floor.top+floor.bottom-square.top-square.bottom)/2)<.05
        })""")
    log("meter", samples=len(rows), maps=2)
    page.set_viewport_size({"width": 1366, "height": 800})


def check_beam(page, root: Path, url: str):
    with (root / "traces/moving-jar-window.csv").open() as source:
        records = list(csv.DictReader(source))
    with (root / "traces/moving-jar-flight.csv").open() as source:
        flights = {
            (int(r["sample"]), r["mode"], r["liquid"]): r
            for r in csv.DictReader(source)
        }
    page.goto(url + "#moving-jar?liquids=1")
    page.locator("#liquids a[href='beam.html']").click()
    page.locator("#lab").wait_for()
    time = page.locator("#time")
    assert time.input_value() == "62"
    assert page.locator("#spot-label").text_content() == "+4.91 mm"
    for key in ("water", "ethanol", "glycerin", "matched"):
        page.locator(f"input[value='{key}']").check()
        for mode in ("shift", "zero_pose", "level"):
            page.locator(f"input[value='{mode}']").check()
            for i in (0, 62, 144, 288):
                time.evaluate(
                    """(s,i)=>{
                        s.value=i
                        s.dispatchEvent(new Event('input'))
                        s.dispatchEvent(new Event('change'))
                    }""",
                    i,
                )
                flight = flights[i, mode, key]
                assert (
                    page.locator("#delay").text_content()
                    == f"{float(flight['mean_ps']):.1f} ps"
                )
                assert (
                    page.locator("#received").text_content()
                    == f"{float(flight['transmittance']):.4f} mW"
                )
                reading = page.locator("#spot-label").text_content()
                assert page.locator(f"#reading-{key}").text_content() == reading
                shift = float(reading.split()[0].replace("−", "-"))
                assert (
                    abs(shift - float(records[i][key + "_" + mode + "_mm"])) <= 0.00501
                )
                assert (
                    f"sample={i}" in page.url
                    and f"liquid={key}" in page.url
                    and f"mode={mode}" in page.url
                )
                assert page.evaluate("""[...document.querySelectorAll('#slice path')].every(p=>
                    p.getAttribute('d') && !/NaN|undefined/.test(p.getAttribute('d')))""")
    page.reload()
    page.locator("#lab").wait_for()
    assert time.input_value() == "288"
    assert page.locator("input[value='matched']").is_checked()
    assert page.locator("input[value='level']").is_checked()
    page.locator("input[value='shift']").check()
    page.locator("button[data-frame='144']").click()
    time.focus()
    page.keyboard.press("ArrowRight")
    assert time.input_value() == "145"
    page.locator("#run").click()
    page.wait_for_function("Number(document.querySelector('#time').value)>147")
    page.locator("#run").click()
    assert page.locator("#run").text_content() == "Play"
    for w in (1366, 1024, 801, 768, 390, 320):
        page.set_viewport_size({"width": w, "height": 840})
        page.wait_for_function("""() => {
            const plot=document.querySelector('#history')
            const line=plot.querySelector('polyline')
            return Math.abs(line.points.getItem(288).x - (plot.clientWidth-14)) < .1
        }""")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), w
        assert page.evaluate("""()=>{
            const [a,b]=[...document.querySelectorAll(".arrival dd")].map(el=>el.getBoundingClientRect())
            return a.top===b.top && a.right<=b.left && b.right<=innerWidth
        }"""), w
    page.locator("#movies").click()
    ready(page, "moving-jar")
    log("beam", liquids=4, modes=3, frames=len(records))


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
        assert page.locator("article a[href$='.csv']").count() == len(clips) + 5 + 5
        capture(page, "directory")
        check_floor(page, root, url)
        check_beam(page, root, url)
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
