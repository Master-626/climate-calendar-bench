# Bring one model series to the bench

Use a separate audit for each model, member, site/grid point and calendar. A
conversion changes *time labels*, not grid geometry or units. Do not concatenate
different calendars and then attempt to recover their origins. This guide uses
a model file you already hold; no external sample is included or fetched.

## 1 · Decide what one value means

* A **state** is a per-day measurement or statistic, such as mean surface air
  temperature in K. The mean of valid days is meaningful; summing those
  temperatures is not an annual amount. Check the reported valid-day count.
* An **amount** is already an integral over one day, e.g. 1.5 mm of
  precipitation. A flux in kg m⁻² s⁻¹ is **not** a daily amount. Outside the
  bench, integrate each interval with its documented duration and convention
  (including units, bounds, orientation, averaging and missingness), and
  preserve that preprocessing recipe. Do not multiply an instantaneous rate
  by 86,400, relabel units, or remove a bounds reference to force admission.
* A cell method is evidence, not a type inference rule. Declare the role for
  every selected variable. A declaration contradicting an obvious native
  `time: sum` or `time: mean` is rejected. Flags/categories are not states.
  Process quality flags and CF validity ranges upstream: mask invalid readings
  as missing and record the decision before submitting the derived series.

The native time axis must explicitly encode its CF calendar and time units.
All labels must be unique, consecutive midnight dates covering one or more
complete nominal years from 1583 onward. A **missing observation** occupies a
real day and may be CF missing/NaN. A missing *coordinate* is an irregular
axis: the bench refuses it instead of guessing a source date. Subdaily,
noon-centered intervals, climatologies, time bounds and partial years are out
of scope; a coordinate shift is not automatically justified.

## 2 · Extract a point without silently changing the calendar

The following is an executable preparation example for *one specific shape*:
`tas(time, lat, lon)` or a permutation of those dimensions on a rectilinear
grid, in an already daily, floating-point, unflagged, unbounded-label file.
It deliberately refuses more complex inputs. Save as `prepare_point.py` and
use the same environment as Calendar Bench:

```python
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import xarray as xr
from xarray.coding.times import CFDatetimeCoder

source, output = map(Path, sys.argv[1:3])
ilat, ilon = map(int, sys.argv[3:5])
receipt = output.with_suffix(".selection.json")
if output.exists() or receipt.exists():
    raise SystemExit("Choose a new output and selection-receipt name.")

with xr.open_dataset(source, decode_times=CFDatetimeCoder(use_cftime=True)) as ds:
    v = ds["tas"]
    if (set(v.dims) != {"time", "lat", "lon"} or ds.lat.dims != ("lat",)
            or ds.lon.dims != ("lon",)):
        raise ValueError("This example needs a rectilinear (time, lat, lon) grid.")
    for key in ("bounds", "climatology"):
        if key in ds.time.attrs or key in ds.time.encoding:
            raise ValueError(f"Review the original time {key}; do not strip it.")
    calendar = ds.time.encoding.get("calendar")
    if not calendar:
        raise ValueError("The source does not explicitly declare its calendar.")
    if (np.dtype(v.encoding.get("dtype", v.dtype)).kind != "f"
            or any(k in v.encoding for k in ("scale_factor", "add_offset"))):
        raise ValueError("This example expects physical float values, not packed data.")
    for key in ("valid_min", "valid_max", "valid_range", "ancillary_variables",
                "flag_values", "flag_masks", "flag_meanings"):
        if key in v.attrs or key in v.encoding:
            raise ValueError(f"Resolve and document {key} before using this example.")

    point = v.isel(lat=ilat, lon=ilon, drop=True).load()
    attrs = {k: v.attrs[k] for k in ("long_name", "standard_name", "units", "cell_methods")
             if k in v.attrs}
    derived = xr.Dataset(
        {"tas": ("time", point.values, attrs)},
        coords={"time": ("time", ds.time.values, {"standard_name": "time", "axis": "T"})},
        attrs={"Conventions": "CF-1.8", "title": "One native-grid daily series"},
    )
    selection = {"variable": "tas", "native_calendar": calendar,
                 "lat_index": ilat, "lon_index": ilon,
                 "lat_value": float(ds.lat.isel(lat=ilat)), "lat_units": ds.lat.attrs.get("units"),
                 "lon_value": float(ds.lon.isel(lon=ilon)), "lon_units": ds.lon.attrs.get("units")}
    encoding = {"time": {"calendar": calendar, "units": ds.time.encoding["units"]}}
    derived.to_netcdf(output, engine="scipy", format="NETCDF3_64BIT", encoding=encoding)
with source.open("rb") as fp:
    selection["original_sha256"] = hashlib.file_digest(fp, "sha256").hexdigest()
receipt.write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
```

For example: `python prepare_point.py model-A.nc model-A-point.nc 4 7`.
These are **indices**, not degrees or a nearest-neighbor search. Document your
grid and selection rationale; the same indices in two models usually refer to
different geographic sites. For a series `tas(time, station)`, select a single
station by its actual ID instead and record it. For a rotated or curvilinear
grid, use its own horizontal locator and preserve native coordinates. Area
averages, calendars of model ensembles and station selection are not inferred.

For NetCDF4/HDF5 or large station input, use the CLI. Studio accepts classic
NetCDF3 CDF-1/CDF-2 under 12 MiB and up to 30,000 selected variable-days.
The calculation itself accepts only real one-dimensional time series, CF
missing sentinels/NaN, and finite physical values. Supported scalar floating
scale/offset packing is decoded via xarray; unsafe wide integer codes are
refused rather than rounded to look like observations. Output is unpacked
float64: not a byte-preserving copy of source storage. It copies descriptive
variable attributes (units, standard_name, long_name, cell_methods) and
writes a fresh target time axis, not the original spatial and global metadata.

## 3 · Compare and review

Store a separate config, e.g. `tas-policy.json`:

```json
{"target_calendar":"proleptic_gregorian","variables":{"tas":"state"},"state_gap":"leave"}
```

```console
calendar-bench inspect --input model-A-point.nc
calendar-bench run --input model-A-point.nc --config tas-policy.json --out model-A-audit
calendar-bench run --input model-B-point.nc --config tas-policy.json --out model-B-audit
calendar-bench verify model-A-audit
```

1. In **ledger.csv**, a `mapped` row links a native date and a target date.
   `source_missing` has the same link but no observation. A `dropped` row has
   only a source date. An `inserted` target day has no source; `interpolated`
   is also structurally new but records both source anchor dates and its
   generated value. Filter one **variable and strategy** before counting;
   otherwise every date is counted once per variable and per strategy.
2. In **stats.csv**, compare the same variable, year and period across
   `source`, `date` and `year`. `valid_days / days` is coverage in that
   result's own calendar; its denominator can change. Totals sum finite
   daily amounts only; incomplete sums are **partial**. Means divide by
   finite day count, not by year length. No-valid-day statistics are blank,
   not zero. The maximum reports the earliest date in a tie.
3. `DJF` here is Jan+Feb+Dec of the **same labeled year**, not a
   December-to-February winter that spans two years. Compute event-specific or
   cross-year metrics outside the bench using the exported NetCDF files.
4. Before scientific selection, inspect at least one unmapped date, a source
   missing observation, a boundary, the pulse/peak and a low-coverage period.
   The bundled 360-day example makes this concrete: under date alignment its
   Feb 30 pulse disappears, while its unpaired target Dec 31 is not filled
   even with linear state interpolation. Relative-year alignment may instead
   shift that pulse. Neither outcome is a universal recommendation.
5. Retain your native model/version/member identifiers, upstream processing
   receipt, original and derived input hashes, the exact input file, full
   audit directory and runtime. Attach **methods.md** and **stats.csv** to
   your review; **frozen.json** plus the original audited input allow an
   exact replay in a fresh directory. For ensembles, cite each audit and
   decide explicitly how unequal coverage and member weights are handled.
