"""Deterministic CF daily series; no data are downloaded or imputed."""
from __future__ import annotations

from datetime import timedelta
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import cftime
import numpy as np
import xarray as xr

from .engine import _calendar, _write_nc


def make_sample(calendar, path):
    """Create a two-year NetCDF3 file. Existing files are never overwritten."""
    cal = _calendar(calendar)
    path = Path(path)
    if path.exists() or path.is_symlink():
        raise ValueError(f"Example output already exists: {path.name}")
    dates = []
    date = cftime.datetime(1999, 1, 1, calendar=cal)
    while date.year < 2001:
        dates.append(date)
        date += timedelta(days=1)
    tas = np.full(len(dates), 280.0)
    pr = np.ones(len(dates))
    for i, d in enumerate(dates):
        if (d.year, d.month, d.day) == (1999, 6, 15):
            tas[i] = pr[i] = np.nan
        if (d.year, d.month, d.day) == (2000, 2, 30 if cal == "360_day" else 28):
            pr[i] = 101.0
    ds = xr.Dataset(
        {
            "tas": ("time", tas, {"units": "K", "standard_name": "air_temperature",
                                   "long_name": "Synthetic daily mean air temperature", "cell_methods": "time: mean"}),
            "pr": ("time", pr, {"units": "mm", "long_name": "Synthetic daily precipitation amount",
                                 "cell_methods": "time: sum"}),
        },
        coords={"time": dates},
        attrs={"Conventions": "CF-1.8", "title": "Calendar Bench | synthetic fixture",
               "source": "Deterministic synthetic numbers. Not observations, simulations, or forecasts."},
    )
    ds.time.attrs.update(standard_name="time", axis="T")
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".calendar-bench-sample-", dir=path.parent) as tmp:
        staged = Path(tmp) / "sample.nc"
        _write_nc(staged, ds, cal, 1999)
        # Never expose a partially written fixture or clobber a racing writer.
        if os.name == "nt":
            os.rename(staged, path)  # On Windows, fails when destination exists.
        else:
            os.link(staged, path)  # Atomic no-replace publication on POSIX.
    return path
