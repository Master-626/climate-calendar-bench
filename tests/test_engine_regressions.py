"""Regression cases for valid CF inputs with auxiliary coordinates."""

import numpy as np
import pytest
import xarray as xr
from xarray.coding.times import CFDatetimeCoder

from calendar_bench.engine import audit, inspect_input
from calendar_bench.samples import make_sample


@pytest.mark.parametrize("coordinate_kind", ["scalar", "daily"])
def test_row_auxiliary_coordinate_does_not_collide_with_provenance(tmp_path, coordinate_kind):
    """A coordinate named row must not replace the internal source-index marker."""
    source = make_sample("360_day", tmp_path / "source.nc")
    with xr.open_dataset(source, decode_cf=False) as original:
        dataset = original.load()
    coordinate = ("time", 10_000 + np.arange(dataset.sizes["time"], dtype=np.int32))
    if coordinate_kind == "scalar":
        coordinate = np.int32(42)
    dataset = dataset.assign_coords(row=coordinate)
    augmented = tmp_path / "with_row.nc"
    dataset.to_netcdf(augmented, engine="scipy")

    with xr.open_dataset(augmented, decode_times=CFDatetimeCoder(use_cftime=True)) as decoded:
        assert "row" in decoded.time.coords
    assert set(inspect_input(augmented)["variables"]) == {"pr", "tas"}

    config = {"target_calendar": "proleptic_gregorian", "state_gap": "linear",
              "variables": {"pr": "amount", "tas": "state"}}
    reference, actual = tmp_path / "reference", tmp_path / "actual"
    expected_summary = audit(source, config, reference)
    actual_summary = audit(augmented, config, actual)

    assert actual_summary == expected_summary
    # Additional coordinates cannot change the numerical products, ledger or
    # statistics. Full bundles would legitimately have different input hashes.
    for name in ("date.nc", "year.nc", "ledger.csv", "stats.csv"):
        assert (actual / name).read_bytes() == (reference / name).read_bytes(), name
