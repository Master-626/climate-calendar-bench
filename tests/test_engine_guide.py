"""Exercise the preparation snippet as printed, using only owned synthetic data."""
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import xarray as xr

from calendar_bench.engine import audit, inspect_input
from calendar_bench.samples import make_sample


def test_documented_gridpoint_preparation(tmp_path):
    doc = (Path(__file__).resolve().parents[1] / "docs" / "INPUTS.md").read_text(encoding="utf-8")
    code = re.search(r"```python\n(.+?)\n```", doc, re.S).group(1)
    script = tmp_path / "prepare_point.py"
    script.write_text(code, encoding="utf-8")
    sample = make_sample("noleap", tmp_path / "sample.nc")
    src = tmp_path / "grid.nc"
    with xr.open_dataset(sample, decode_cf=False) as raw:
        grid = raw[["tas"]].expand_dims(lat=[-2.0, 2.0], lon=[10.0, 20.0, 30.0]).load()
        grid["tas"] = grid.tas + xr.DataArray([0.0, 1.0, 2.0], dims=("lon",))
        grid.tas.attrs = raw.tas.attrs.copy()
        grid.to_netcdf(src, engine="scipy")
    point = tmp_path / "point.nc"
    subprocess.run([sys.executable, str(script), str(src), str(point), "1", "2"], check=True)
    info = inspect_input(point)
    assert info["source_calendar"] == "noleap"
    assert info["days"] == 730
    receipt = json.loads(point.with_suffix(".selection.json").read_text(encoding="utf-8"))
    assert receipt["lat_value"] == 2.0 and receipt["lon_value"] == 30
    assert len(receipt["original_sha256"]) == 64
    out = tmp_path / "out"
    audit(point, {"variables": {"tas": "state"}, "target_calendar": "360_day", "state_gap": "leave"}, out)
    with xr.open_dataset(out / "date.nc", decode_times=False) as ds:
        assert np.isclose(float(ds.tas[0]), 282.0)
