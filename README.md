# Calendar Bench

**A day-by-day evidence trail for climate calendar conversion.**  [中文说明](README.zh-CN.md) · [Project home & film](https://master-626.github.io/climate-calendar-bench/) · [Download v0.1.0](https://github.com/Master-626/climate-calendar-bench/releases/tag/v0.1.0)

![Calendar Bench: a calendar conversion review, illustrated with the real studio](docs/media/cover.png)

What happens to a one-day precipitation event on **February 30** when you put a 360-day model on a Gregorian axis? Calendar Bench runs two xarray mappings on the same source and gives you the receipts: every donor date, every missing or removed day, and what happened to the annual and seasonal statistics. It is a local review instrument, not a weather forecast, a general NetCDF editor, or a recommendation that one mapping is universally better.

## Try the instrument

Use Python **3.11–3.13** (3.12 recommended). Download and unzip the tagged [source kit](https://github.com/Master-626/climate-calendar-bench/releases/tag/v0.1.0) or clone this repository. In its root:

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install .
calendar-bench studio
```

Open the loopback URL printed in the terminal (default **http://127.0.0.1:8765**). Start with the 360-day demo, select daily precipitation, and inspect leap year 2000. Compare the two month grids; inspect the source-only row for February 30. Switch to seasonal statistics or download the two real NetCDF outputs. To audit your own file, load a local CF series and explicitly assign its role. The studio does not send climate data to a server outside your machine. Leave it running until you have downloaded what you need; stop it with Ctrl+C.

[Watch the recorded local workflow (MP4)](https://master-626.github.io/climate-calendar-bench/media/walkthrough.mp4) · [View the review screenshot](docs/media/review.png) · [Studio guide](docs/studio.md) · [Prepare a model series](docs/INPUTS.md)

## What actually changes?

From the **shipped** synthetic `examples/360_day.nc`, the daily precipitation amount in 2000 is 1 mm on every day except for one 101 mm event. Here the sum refers to event **amounts** in mm, not a flux. No missing days are filled:

|Output series|Valid days / grid|Sum of valid amounts|Max|First peak|
|---|---:|---:|---:|---|
|Original 360-day|360 / 360|460 mm|101 mm|2000-02-30|
|Gregorian, month/day|359 / 366|359 mm|1 mm|2000-01-01 (tie)|
|Gregorian, relative year position|360 / 366|460 mm|101 mm|2000-03-01|

The second total is not a complete Gregorian-year total. The third preserves this particular sum but moves the event across a seasonal boundary. Trace both claims in the [methods attachment](examples/reference/methods.md), [statistics](examples/reference/stats.csv) or [daily ledger](examples/reference/ledger.csv). The [independent hand oracle](docs/ORACLE.md) deliberately uses **different data**.

## Reproduce without the UI

```bash
calendar-bench inspect --input examples/360_day.nc
calendar-bench run --input examples/360_day.nc --config examples/config.json --out runs/review
calendar-bench verify runs/review
calendar-bench replay --input examples/360_day.nc --frozen runs/review/frozen.json --out runs/replay
```

Use a **new** destination for every run; existing data are never replaced. `sample --calendar noleap --out fresh.nc` generates another example. All three two-year originals ship under [examples/](examples/); the reference bundle there is ready to inspect before installing anything. For multiple model members, run once per input and retain its hash, units, role choices and provenance; do not concatenate unlike time axes first.

|Bundle member|How to use it|
|---|---|
|`date.nc`, `year.nc`|Selected series on fully labeled target axes, including structural gaps.|
|`ledger.csv`|One target row per variable/strategy/day plus source-only drops. Inspect dates, values, reason and interpolation donors.|
|`stats.csv`|Source plus both results: coverage, mean, amount-only sum, maximum, first peak, yearly and by season.|
|`methods.md`|Human-readable decisions, annual comparison and limitations for a methods annex.|
|`frozen.json`, `manifest.json`|Exact input and output hashes, decisions and science stack; verify or replay in a fresh directory.|

## The boundaries matter

- Regular, explicit CF daily **midnight timestamps**; complete consecutive years from 1583 onward, 1-D selected numeric series only. No guesses about partial seasons, grids, intervals, rates or categorical flags. Browser accepts classic NetCDF3; CLI also reads supported NetCDF4/HDF5 input.
- Calendars: `360_day`, `noleap`, `proleptic_gregorian`; `365_day`, modern `standard` and `gregorian` aliases are recognized. If neither axis is 360-day, xarray ignores the alignment switch: the two maps may be identical.
- **State** and **daily amount** are explicit roles, not inferred from a name. Optional linear filling applies only to new interior state dates with finite bracketing donors in the same target year. Do not interpret a source NaN as a new day or as zero. Amounts are never filled or redistributed.
- DJF means Jan + Feb + Dec **in the same nominal year**, not a continuous meteorological winter. These descriptive comparisons do not establish conservation or statistical significance. [Scope and architecture](docs/ARCHITECTURE.md).
- Motivation: [xclim #841](https://github.com/Ouranosinc/xclim/issues/841) raised concerns about fixed added days in seasonal cycles. This tool compares [xarray’s deterministic mappings](https://docs.xarray.dev/en/stable/generated/xarray.Dataset.convert_calendar.html); it does **not** implement the randomized method discussed there.

## Validate and contribute

See [rebuilding, testing and recovery](docs/REPRODUCE.md) and [release notes](CHANGELOG.md). Report issues with a synthetic reproducer, never private model data or credentials. [MIT](LICENSE); the fixtures are project-authored synthetic data, not observations. Development and documentation were AI-assisted; the shipped evidence and media come from executing the product.
