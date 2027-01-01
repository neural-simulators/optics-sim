# Optics Sim

[Open the interactive gallery](https://neural-simulators.github.io/optics-sim/) · [Browse videos and CSVs](https://neural-simulators.github.io/optics-sim/videos.html)

Compare two conditions in each of 16 experiments. Pick a measurement, click its plot to visit a sample, and switch views without losing your place. Select **A** or **B** to enlarge one side. Each experiment includes a description of the solver, the parameter change and the main assumptions.

| Active systems | Experiments |
| --- | --- |
| Optics, solids and liquids | [Moving glass jar](https://neural-simulators.github.io/optics-sim/#moving-jar), [sloshing tank](https://neural-simulators.github.io/optics-sim/#tank-baffle), [buoyancy](https://neural-simulators.github.io/optics-sim/#buoyancy), [waterwheel](https://neural-simulators.github.io/optics-sim/#waterwheel) |
| Optics and liquids | [Ripples](https://neural-simulators.github.io/optics-sim/#surface-waves), [rotating mirror](https://neural-simulators.github.io/optics-sim/#liquid-mirror), [density current](https://neural-simulators.github.io/optics-sim/#density-current), [droplet lens](https://neural-simulators.github.io/optics-sim/#droplet) |
| Optics and solids | [Swinging mirror](https://neural-simulators.github.io/optics-sim/#swinging-mirror), [prism](https://neural-simulators.github.io/optics-sim/#rotating-prism), [rolling lens](https://neural-simulators.github.io/optics-sim/#rolling-lens), [corner reflector](https://neural-simulators.github.io/optics-sim/#corner-reflector) |
| Optics | [Room lighting](https://neural-simulators.github.io/optics-sim/#light-switch?view=field), [diffraction](https://neural-simulators.github.io/optics-sim/#slits), [dielectric film](https://neural-simulators.github.io/optics-sim/#dielectric-film), [polarization](https://neural-simulators.github.io/optics-sim/#polarization) |

## Reading the experiments

- The two conditions share a sampling axis. The 32 numerical records provide 4,243 paired observations. Each pair has two synchronized video views. A frame can represent elapsed time, time of flight, propagation distance or incidence angle.
- Blender Cycles with NVIDIA OptiX illustrates the apparatus for 14 experiments. Ray guides and false color make transport visible. The diffraction and film movies show computed fields directly. The quantitative plots come from the solver records.
- Optics reads the motion one way. Geometry and liquid surfaces change the light. Heating and radiation forces are excluded. Several experiments reuse motion from [FluidSim](https://neural-simulators.github.io/fluidsim/). Each pair is a controlled comparison. These examples do not establish how well a predictor generalizes.
- A preview can open partway through a movie. Press play to start at the beginning. Use the arrow keys to move one sample at a time. **Copy link to sample** captures the experiment, metric, view, visible conditions and zero-based sample.

## Data

`clips.json` maps each experiment to its two record IDs, solver, frame rate, native field shape, source receipt hashes and per-view encoding checks. `measurements.json` holds the values drawn by `plot.js`. `experiments.json` provides the labels and interpretation.

Each primary or extended CSV row starts with a zero-based sample and an axis in seconds, meters or radians, followed by a converted axis where needed. Measurement names start with the record ID. Suffix 0 is A and 1 is B. Column suffixes and `measurements.json` give the units. The room energy trace integrates the reported step power by trapezoids from zero. Use `*-extended.csv` for the five longer checks. Some also change the physics timestep, as described in the viewer. Keep these comparisons separate from the primary pairs.

### Comparing liquids in the moving jar

[Open the liquid table](https://neural-simulators.github.io/optics-sim/#moving-jar?liquids=1) · [Summary CSV](traces/moving-jar-liquids.csv) · [All 289 poses](traces/moving-jar-liquid-traces.csv)

The supplemental comparison holds the drive, liquid motion and glass index (1.470) fixed. We used the indices of water, ethanol and glycerin at 589 nm and 20 °C from [OpenStax, Table 1.1](https://openstax.org/books/university-physics-volume-3/pages/1-1-the-propagation-of-light) and an ideal matched liquid. The main video compares water and the exact match.

- `exit_deg` is the signed exit angle for a ray entering 8 mm right of the jar axis. Positive angles point right. `rod_delta_deg` subtracts the same setup without the rod. The curved jar walls alone also bend light.
- `change_pct` sums the absolute differences across the wet screen, divides by the sum without the rod and multiplies by 100. The summary averages that percentage over poses. `mean_TIR_pct` counts rays lost to total internal reflection in the direct calculation.
- `target_mW` uses the same 12 whole columns as the movie, spanning 7.5 mm. `partial_mW` weights fractional edge columns to cover 8 mm. `shift_mm` follows a separate vertical probe through the free surface. The summary reports its peak-to-peak excursion.
- `max_weight_error` and `max_screen_error_m` compare the ray tracer with an independent solution for concentric cylinders. These test the numerical implementation under shared assumptions.

`checksums.json` covers the generated media, traces, two data files and the file directory. Full-resolution simulation states and inputs remain in the research archive.

## Local verification

From the repository root, run `python3 verify.py` to check the manifest, video headers, file links, axes and plotted data. Run `python3 -m http.server 8000 --bind 127.0.0.1` and visit [the local viewer](http://127.0.0.1:8000/). The viewer uses static files and ES modules.

For the browser tests, install Playwright for Python and its Chromium browser. Run `python3 test_browser.py .tmp/screens --full` with an existing `.tmp` directory and a fresh output name. Add `--url https://neural-simulators.github.io/optics-sim/` to check the published site.
