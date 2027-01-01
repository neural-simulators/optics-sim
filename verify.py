"""Offline integrity checks for the static Optics Sim gallery. Uses only Python's standard library."""

from __future__ import annotations

import csv
import json
from collections import Counter
from hashlib import sha256
from html.parser import HTMLParser
from math import isclose, isfinite
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def digest(path):
    h = sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.local = []
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if "id" in values:
            require(values["id"] not in self.ids, "Duplicate HTML ID")
            self.ids.add(values["id"])
        for key in ("href", "src", "poster"):
            if key in values:
                url = urlsplit(values[key])
                if not url.netloc and url.path and url.path != "./":
                    self.local.append(url.path)


def check_csv(slug, clip, data, *, longer=False):
    name = slug + ("-extended" if longer else "")
    with (ROOT / f"traces/{name}.csv").open(newline="") as f:
        reader = csv.DictReader(f)
        columns = reader.fieldnames
        rows = list(reader)
    count = clip["control" if longer else "count"]
    expected = count["count"] if longer else count
    require(len(rows) == expected, f"Missing sample in {name}")
    factor = {
        "s": 1,
        "ms": 1000,
        "fs": 1.0e15,
        "ns": 1.0e9,
        "mm": 1.0e3,
        "°": 180 / 3.141592653589793,
    }[data["unit"]]
    source = {
        "s": "times_s",
        "ms": "times_s",
        "fs": "times_s",
        "ns": "delay_s",
        "mm": "distance_m",
        "°": "angle_rad",
    }[data["unit"]]
    require(columns[0:2] == ["sample", source], f"Wrong clock for {name}")
    required = {key + "_" + s for key in clip["runs"] for s in data["signals"]}
    require(
        set(columns[2 + (factor != 1) :]) == required, f"Trace names changed in {name}"
    )
    times = []
    for i, row in enumerate(rows):
        require(
            all(isfinite(float(v)) for v in row.values()) and int(row["sample"]) == i,
            f"Bad CSV row {name} {i}",
        )
        time = float(row[source]) * factor
        times.append(time)
        if factor != 1:
            require(
                isclose(time, float(row[columns[2]]), abs_tol=1e-10),
                f"Axis conversion {name}",
            )
        if not longer:
            require(
                isclose(time, data["ticks"][i], abs_tol=1e-10), f"Axis mismatch {name}"
            )
            for key, item in data["signals"].items():
                for j, trial in enumerate(clip["runs"]):
                    require(
                        float(row[trial + "_" + key]) == item["values"][j][i],
                        f"CSV mismatch {name} {i}",
                    )
    step = times[1] - times[0]
    require(
        step > 0
        and all(
            isclose(times[i] - times[i - 1], step, abs_tol=1e-8)
            for i in range(1, len(times))
        ),
        f"Uneven times {name}",
    )
    if longer:
        require(
            times[-1] > data["ticks"][-1] and isclose(times[-1], count["duration"]),
            f"Invalid longer run {name}",
        )


def check_liquids(slug, clip, data):
    study = clip["liquid_check"]
    summary = f"traces/{slug}-liquids.csv"
    times = f"traces/{slug}-liquid-traces.csv"
    require(digest(ROOT / summary) == study["files"]["liquids.csv"], summary)
    require(
        study["input_hashes"] == dict(zip(clip["runs"], clip["source_sha256"])),
        "Jar lineage",
    )
    require(study["samples"] == clip["count"] == 289, "Jar poses")
    require(
        (study["vacuum_wavelength_nm"], study["temperature_C"], study["impact_m"])
        == (589, 20, 0.008),
        "Liquid conditions",
    )
    with (ROOT / summary).open(newline="") as f:
        rows = list(csv.DictReader(f))
    require(
        [r["liquid"] for r in rows] == ["water", "ethanol", "matched", "glycerin"],
        "Liquid list",
    )
    require(len(rows) == len(study["summary"]), "Liquid summary length")
    with (ROOT / times).open(newline="") as f:
        traces = list(csv.DictReader(f))
    require(len(traces) == study["samples"], times)
    signals = data["signals"]
    for i, trace in enumerate(traces):
        require(
            int(trace["sample"]) == i and float(trace["times_s"]) == data["ticks"][i],
            "Liquid time",
        )
        require(all(isfinite(float(v)) for v in trace.values()), times)
        require(
            isclose(
                float(trace["drive_m"]) * 1000,
                signals["drive_mm"]["values"][0][i],
                rel_tol=1e-6,
                abs_tol=1e-10,
            ),
            "Jar pose",
        )
        for j, liquid in enumerate(("water", "matched")):
            for metric, signal in (
                ("target_mW", "target_mW"),
                ("shift_mm", "shift_mm"),
                ("change_pct", "rod_change_pct"),
            ):
                require(
                    isclose(
                        float(trace[liquid + "_" + metric]),
                        signals[signal]["values"][j][i],
                        rel_tol=1e-6,
                        abs_tol=1e-10,
                    ),
                    f"Jar {liquid} {metric} {i}",
                )
    for row, item in zip(rows, study["summary"]):
        require(
            {k: v if k == "liquid" else float(v) for k, v in row.items()} == item,
            "Liquid summary",
        )
        name = row["liquid"]
        for metric, expected, operation in (
            ("target_mW", "peak_center_mW", max),
            ("partial_mW", "peak_partial_cells_mW", max),
            ("change_pct", "mean_profile_change_pct", lambda x: sum(x) / len(x)),
            ("shift_mm", "probe_excursion_mm", lambda x: max(x) - min(x)),
        ):
            values = [float(r[f"{name}_{metric}"]) for r in traces]
            require(
                isclose(operation(values), item[expected], rel_tol=1e-12),
                f"{name} {expected}",
            )
    window = f"traces/{slug}-window.csv"
    reflections = f"traces/{slug}-reflections.csv"
    with (ROOT / window).open(newline="") as f:
        probe = list(csv.DictReader(f))
    require(len(probe) == len(traces), "Window study length")
    view = read("beam.json")
    require(
        view["source_sha256"] == digest(ROOT / window)
        and view["rays_per_reading"] == 8192
        and view["indices"] == {s["liquid"]: float(s["n"]) for s in rows},
        "Jar section provenance",
    )
    require(
        len(view["surface_um"]) == len(probe)
        and all(
            len(h) == 801 and all(isinstance(z, int) and abs(z) < 10000 for z in h)
            for h in view["surface_um"]
        ),
        "Jar surface display",
    )
    require(set(view["paths_um"]) == {"shift", "zero_pose"}, "Motion controls")
    for mode, paths in view["paths_um"].items():
        require(paths.keys() == view["indices"].keys(), "Missing liquid")
        for key, timeline in paths.items():
            require(len(timeline) == len(probe), "Beam length")
            for coords, pose in zip(timeline, probe):
                require(len(coords) == 3, "Beam section")
                for z, face, base, end in coords:
                    require(
                        100000 < z < 120000
                        and 30000 < face < 62000
                        and 30000 < base < 62000
                        and 30000 < end < 62000,
                        "Ray outside field",
                    )
                center = 46000 + 1000 * float(pose[key + "_" + mode + "_mm"])
                require(
                    min(r[3] for r in coords) <= center <= max(r[3] for r in coords),
                    "Spot outside display rays",
                )
    for i, (pose, t) in enumerate(zip(probe, traces)):
        require(
            pose["sample"] == t["sample"]
            and pose["time_s"] == t["times_s"]
            and pose["pose_x_m"] == t["drive_m"],
            f"Glass base pose {i}",
        )
        require(all(isfinite(float(v)) for v in pose.values()), window)
        for liquid in rows:
            medium = liquid["liquid"]
            require(
                0 < float(pose[medium + "_transmittance"]) <= 1
                and abs(float(pose[medium + "_level_mm"])) < 1e-9,
                f"Window control {medium}",
            )
    for kind, mm in (("zero_pose", 1.17), ("level", 4.91)):
        delta = max(
            abs(float(p["water_shift_mm"]) - float(p["water_" + kind + "_mm"]))
            for p in probe
        )
        require(round(delta, 2) == mm, f"Window effect {kind}")
    with (ROOT / reflections).open(newline="") as f:
        checks = list(csv.DictReader(f))
    require(
        [c["medium"] for c in checks] == [r["liquid"] for r in rows] + ["air"],
        "Mitsuba cases",
    )
    for r in checks:
        for key, value in r.items():
            if key != "medium" and not (
                r["medium"] == "air" and key == "mean_rod_effect_pct"
            ):
                require(
                    isfinite(float(value)) and float(value) >= 0,
                    f"Reflection control {key}",
                )
    require(
        round(float(checks[0]["mean_reflected_pct"]), 2) == 0.32
        and round(float(checks[0]["mean_rod_effect_pct"]), 2) == 44.26,
        "Water reflections",
    )
    flight = f"traces/{slug}-flight.csv"
    check_flight(flight, probe, view["indices"])
    return {summary, times, window, reflections, flight}


def check_flight(path, poses, indices):
    expected = {
        (i, mode, medium)
        for i in range(len(poses))
        for mode in ("shift", "zero_pose", "level")
        for medium in indices
    }
    with (ROOT / path).open(newline="") as f:
        for row in csv.DictReader(f):
            i, mode, medium = int(row["sample"]), row["mode"], row["liquid"]
            expected.remove((i, mode, medium))
            pose, n = poses[i], indices[medium]
            require(
                row["time_s"] == pose["time_s"] and float(row["index"]) == n,
                "Flight clock and index",
            )
            shift = float(row["shift_mm"])
            require(
                abs(shift - float(pose[f"{medium}_{mode}_mm"])) < 1e-9,
                "Flight alignment",
            )
            weight = float(row["transmittance"])
            require(0 < weight <= 1, "Transmitted fraction")
            if mode == "shift":
                require(
                    isclose(
                        weight, float(pose[medium + "_transmittance"]), rel_tol=1e-12
                    ),
                    "Direct power",
                )
            mean, spread = float(row["mean_ps"]), float(row["rms_ps"])
            lo, hi = float(row["first_sampled_ps"]), float(row["last_sampled_ps"])
            require(
                900 < lo <= mean <= hi < 1100 and 0 <= spread <= (hi - lo) / 2 + 1e-10,
                "Delay moments",
            )
            if mode == "level" or i == 0:
                flat = (0.1 + n * 0.11 + 1.47 * 0.006 + 0.044) * 1e12 / 299792458
                require(
                    isclose(mean, flat, rel_tol=1e-12) and spread == 0,
                    "Level flight path",
                )
    require(not expected, "Missing flight times")


def check_floor(clip, data):
    room = read("floor.json")
    require(room["centers_m"] == [i / 4 for i in range(-7, 8)], "Meter positions")
    delay = room["times_ns"]
    require(delay == [(i + 1) / 4 for i in range(512)], "Map clock")
    require(len(room["cases"]) == 2, "Paired room maps")
    for j, case in enumerate(room["cases"]):
        require(case["receipt"] == clip["source_sha256"][j], "Room lineage")
        step = case["step_128_W_m2"]
        first = case["first_bin_end_ns"]
        for data_map, low, high in ((step, 0.01, 0.06), (first, 9.5, 15.5)):
            require(
                len(data_map) == 128
                and all(
                    len(line) == 128
                    and min(line) >= low
                    and max(line) <= high
                    and all(map(isfinite, line))
                    for line in data_map
                ),
                "Floor scale",
            )
        require(
            len(case["direct_128_mW"]) == len(case["patch_gain"]) == 225, "Patch count"
        )
        for k, gain in enumerate(case["patch_gain"]):
            require(
                len(gain) == 512 and min(gain) >= 0 and all(map(isfinite, gain)),
                "Patch response",
            )
            row, col = divmod(k, 15)
            y, x = row * 8, col * 8
            total = sum(sum(line[x : x + 16]) for line in step[y : y + 16]) / 32**2
            earliest = min(min(line[x : x + 16]) for line in first[y : y + 16])
            require(isclose(total, sum(gain), rel_tol=1e-7), "Area integral")
            require(
                delay[next(i for i, v in enumerate(gain) if v > 0)] == earliest,
                "First patch bin",
            )
            require(0 <= case["direct_128_mW"][k] <= total * 1000, "Direct patch power")
        p = 0.0
        for v, ref in zip(
            case["patch_gain"][112], data["signals"]["meter_mW"]["values"][j]
        ):
            p += v * 1000
            require(isclose(p, ref, rel_tol=1e-10), "Center power")
    require(room["cases"][1]["direct_128_mW"][112] == 0, "Screen shadow")


def verify():
    clips = read("clips.json")
    text = read("experiments.json")
    data = read("measurements.json")
    hashes = read("checksums.json")
    require(set(clips) == set(data) and len(clips) == 16, "Incomplete gallery")
    require(
        {c["key"] for c in clips.values()} == set(text) == set("JSFRWVAQMPLKTDEB"),
        "Incomplete families",
    )
    require(
        Counter(len(c["modalities"]) for c in clips.values()) == {1: 4, 2: 8, 3: 4},
        "Invalid modality counts",
    )
    assets = set()
    seen = set()
    for slug, c in clips.items():
        k = c["key"]
        desc = text[k]
        n = c["count"]
        require(
            len(c["engines"]) == 2
            and all(e and e in c["engine"] for e in c["engines"]),
            f"Missing solver for {slug}",
        )
        require(
            c["runs"] == [k + "0", k + "1"] and len(set(desc["labels"])) == 2,
            f"Case identity {slug}",
        )
        require(
            not seen.intersection(c["source_sha256"])
            and len(set(c["source_sha256"])) == 2,
            f"Duplicate input {slug}",
        )
        seen.update(c["source_sha256"])
        require(
            0 <= c["poster"] < n and n == len(data[slug]["ticks"]) == c["shape"][0],
            f"Clock mismatch {slug}",
        )
        require(c["fps"] > 0 and len(c["videos"]) == len(c["views"]) == 2, slug)
        require(desc["metric"] in data[slug]["signals"], f"Bad default signal {slug}")
        for signal in data[slug]["signals"].values():
            require(
                len(signal["values"]) == 2
                and all(len(x) == n for x in signal["values"]),
                slug,
            )
        for j, v in enumerate(c["videos"]):
            name = v["name"]
            require(
                name == slug + ("-field" if j else "") and v["size"] == [1920, 704],
                name,
            )
            require(len(v["max_rgb_mae"]) == 2 and max(v["max_rgb_mae"]) <= 6.0, name)
            video = ROOT / f"media/{name}.mp4"
            require(0 < video.stat().st_size == v["bytes"] < 95_000_000, name)
            with video.open("rb") as f:
                header = f.read(1 << 20)
                require(
                    header[4:8] == b"ftyp"
                    and 0 < header.find(b"moov") < header.find(b"mdat"),
                    f"Invalid MP4 {name}",
                )
            assets.update([f"media/{name}.mp4", f"media/{name}.webp"])
        assets.update([f"media/{slug}-thumb.webp", f"traces/{slug}.csv"])
        check_csv(slug, c, data[slug])
        if k == "T":
            check_floor(c, data[slug])
        require(
            ("control" in c) == ("longer" in desc) == (k in "SFRAQ"),
            f"Missing sensitivity study {slug}",
        )
        require(("liquid_check" in c) == (k == "J"), "Missing jar index study")
        if "liquid_check" in c:
            assets.update(check_liquids(slug, c, data[slug]))
        if "control" in c:
            assets.add(f"traces/{slug}-extended.csv")
            check_csv(slug, c, data[slug], longer=True)
    files = {
        str(p.relative_to(ROOT))
        for folder in ("media", "traces")
        for p in (ROOT / folder).iterdir()
    }
    require(files == assets, f"Extra or missing media {files ^ assets}")
    require(
        set(hashes)
        == assets
        | {"clips.json", "measurements.json", "videos.html", "beam.json", "floor.json"},
        "Incomplete manifest",
    )
    for filename, expected in hashes.items():
        require(digest(ROOT / filename) == expected, f"Digest failed for {filename}")
    for page in ("index.html", "videos.html", "beam.html", "floor.html"):
        parser = Links()
        parser.feed((ROOT / page).read_text())
        for filename in parser.local:
            require((ROOT / filename).is_file(), f"Missing {filename} in {page}")
        if page == "videos.html":
            require(
                set(parser.local)
                >= {f for f in assets if "-thumb" not in f and "-field.webp" not in f},
                "Video index",
            )
    print(
        f"{len(clips)} families, {len(seen)} records, {len(hashes)} verified files, "
        f"{sum(c['count'] for c in clips.values())} paired samples per view"
    )


if __name__ == "__main__":
    verify()
