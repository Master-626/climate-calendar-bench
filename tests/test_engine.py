"""Engine guardrails and invariants; the literal hand oracle is separate."""
import csv
from pathlib import Path

import numpy as np
import pytest
import xarray as xr

from calendar_bench.engine import audit, inspect_input
from calendar_bench.samples import make_sample


BASE = {"target_calendar": "proleptic_gregorian",
        "state_gap": "linear", "variables": {"pr": "amount", "tas": "state"}}


@pytest.fixture
def nc(tmp_path):
    return make_sample("360_day", tmp_path / "source.nc")


def edit(src, dst, function):
    with xr.open_dataset(src, decode_cf=False) as raw:
        ds = function(raw.load())
    ds.to_netcdf(dst, engine="scipy")
    return dst


def rows(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


@pytest.mark.parametrize("src_cal", ["360_day", "noleap", "proleptic_gregorian"])
@pytest.mark.parametrize("target", ["360_day", "noleap", "proleptic_gregorian"])
def test_all_nine_pairs_are_accounted_for(tmp_path, src_cal, target):
    src = make_sample(src_cal, tmp_path / "src.nc")
    out = tmp_path / "out"
    info = inspect_input(src)
    summary = audit(src, {**BASE, "target_calendar": target}, out)
    nsrc = {"360_day": 720, "noleap": 730, "proleptic_gregorian": 731}[src_cal]
    ntarget = {"360_day": 720, "noleap": 730, "proleptic_gregorian": 731}[target]
    assert info["days"] == nsrc
    ledger = rows(out / "ledger.csv")
    for mode in ("date", "year"):
        assert sum(summary["counts"][mode].values()) == sum(r["strategy"] == mode for r in ledger)
        for name in ("pr", "tas"):
            record = [r for r in ledger if r["variable"] == name and r["strategy"] == mode]
            sources = [r["source_date"] for r in record if r["source_date"]]
            targets = [r["target_date"] for r in record if r["target_date"]]
            assert len(sources) == len(set(sources)) == nsrc
            assert len(targets) == len(set(targets)) == ntarget
            assert all(r["status"] != "interpolated" for r in record if name == "pr")
        with xr.open_dataset(out / f"{mode}.nc", decode_cf=False) as ds:
            assert ds.time.attrs["calendar"] == target
            assert ds.sizes["time"] == ntarget
            assert set(ds.data_vars) == {"pr", "tas"}
            assert ds.pr.attrs["units"] == "mm"


@pytest.mark.parametrize("label,fn,match", [
    ("missing-day", lambda d: d.isel(time=list(range(10)) + list(range(11, 720))), "Irregular"),
    ("duplicate", lambda d: d.isel(time=[0] + list(range(720))), "Irregular"),
    ("unordered", lambda d: d.isel(time=list(reversed(range(720)))), "Irregular"),
    ("partial", lambda d: d.isel(time=slice(1, None)), "Complete"),
])
def test_rejects_bad_axis(nc, tmp_path, label, fn, match):
    changed = edit(nc, tmp_path / f"{label}.nc", fn)
    with pytest.raises(ValueError, match=match):
        audit(changed, BASE, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_time_metadata_and_missing_roles(nc, tmp_path):
    def with_bounds(ds):
        ds.time.attrs["bounds"] = "time_bounds"
        ds["time_bounds"] = (("time", "bnds"), np.column_stack((ds.time.values, ds.time.values + 1)))
        return ds

    def no_calendar(ds):
        del ds.time.attrs["calendar"]
        return ds

    def noon(ds):
        ds.time.attrs["units"] = "days since 1999-01-01 12:00:00"
        return ds

    for i, (fn, msg) in enumerate([(with_bounds, "bounds"), (no_calendar, "undeclared"),
                                    (noon, "midnight")]):
        bad = edit(nc, tmp_path / f"invalid{i}.nc", fn)
        with pytest.raises(ValueError, match=msg):
            inspect_input(bad)
    for roles in ({"pr": "unknown"}, {"pr": "state"}, {}, {"not_here": "state"}):
        with pytest.raises(ValueError):
            audit(nc, {**BASE, "variables": roles}, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_no_overwrite(nc, tmp_path):
    before = nc.read_bytes()
    with pytest.raises(ValueError):
        make_sample("360_day", nc)
    assert nc.read_bytes() == before
    out = tmp_path / "out"
    out.mkdir()
    (out / "date.nc").write_bytes(b"keep existing")
    with pytest.raises(ValueError, match="exists"):
        audit(nc, BASE, out)
    assert (out / "date.nc").read_bytes() == b"keep existing"
    assert not (out / "ledger.csv").exists()


def test_all_missing_not_zero_and_real_interpolation(nc, tmp_path):
    def change(ds):
        ds["pr"][:] = np.nan
        ds["tas"][:] = np.arange(ds.sizes["time"], dtype=float)
        # With date alignment Jan 31 needs Jan 30 and Feb 1; deny that fill.
        ds["tas"][29] = np.nan
        return ds

    changed = edit(nc, tmp_path / "changed.nc", change)
    out = tmp_path / "out"
    audit(changed, BASE, out)
    for r in rows(out / "stats.csv"):
        if r["variable"] == "pr":
            assert r["valid_days"] == "0"
            assert all(not r[k] for k in ("total", "mean", "maximum", "peak_date"))
        else:
            assert r["total"] == ""
    recs = {r["target_date"]: r for r in rows(out / "ledger.csv")
            if r["strategy"] == "date" and r["variable"] == "tas" and r["target_date"]}
    assert recs["1999-01-30"]["status"] == "source_missing"
    assert recs["1999-01-31"]["reason"] == "no_source_missing_anchor"
    assert recs["1999-12-31"]["reason"] == "no_source_year_boundary"
    assert recs["2000-12-31"]["target_value"] == ""
    gap = recs["1999-03-31"]
    assert (gap["left_source_date"], gap["right_source_date"]) == ("1999-03-30", "1999-04-01")
    assert float(gap["target_value"]) == 89.5


@pytest.mark.parametrize("alias,canonical", [("365_day", "noleap"), ("gregorian", "proleptic_gregorian"),
                                              ("standard", "proleptic_gregorian")])
def test_input_calendar_aliases(tmp_path, alias, canonical):
    src = make_sample(canonical, tmp_path / "src.nc")

    def setcal(ds):
        ds.time.attrs["calendar"] = alias
        return ds

    f = edit(src, tmp_path / "alias.nc", setcal)
    assert inspect_input(f)["declared_calendar"] == alias
    out = tmp_path / "out"
    summary = audit(f, {**BASE, "target_calendar": alias}, out)
    assert summary["source_calendar"] == summary["target_calendar"] == canonical


def test_hdf5_packed_input_and_non_series_exclusion(nc, tmp_path):
    with xr.open_dataset(nc, decode_cf=False) as ds:
        packed = ds.load()
    # Declare packed data, independent fill value and scale factor.
    packed["tas"] = ("time", np.where(np.isfinite(packed.tas), 800, -9999).astype(np.int16),
                     {"scale_factor": 0.1, "add_offset": 200.0, "_FillValue": np.int16(-9999), "units": "K"})
    packed["grid"] = (("time", "site"), np.ones((720, 2)))
    packed["flag"] = ("time", np.zeros(720, dtype=np.int8), {"flag_meanings": "bad"})
    hdf = tmp_path / "packed.nc"
    packed.to_netcdf(hdf, engine="h5netcdf")
    info = inspect_input(hdf)
    assert set(info["excluded"]) == {"flag", "grid"}
    out = tmp_path / "out"
    audit(hdf, BASE, out)
    with xr.open_dataset(out / "date.nc", decode_times=False) as result:
        assert result.tas.values[0] == 280
        assert np.isnan(result.tas.values[165])


def test_unicode_descriptions_roundtrip(nc, tmp_path):
    def relabel(ds):
        ds.tas.attrs.update(long_name="近地面气温 · ΔT", units="°C")
        return ds

    src = edit(nc, tmp_path / "localized.nc", relabel)
    out = tmp_path / "out"
    audit(src, {**BASE, "variables": {"tas": "state"}}, out)
    with xr.open_dataset(out / "date.nc", decode_times=False) as ds:
        assert ds.tas.attrs["long_name"] == "近地面气温 · ΔT"
        assert ds.tas.attrs["units"] == "°C"
    assert all(r["units"] == "°C" for r in rows(out / "stats.csv"))


@pytest.mark.parametrize("unsafe", [2**53 + 1, -(2**53 + 1)])
def test_rejects_large_packed_int64_before_float_decode(nc, tmp_path, unsafe):
    with xr.open_dataset(nc, decode_cf=False) as raw:
        ds = raw.load()
    values = np.ones(ds.sizes["time"], dtype=np.int64)
    values[43] = unsafe
    ds["quantity"] = ("time", values, {"scale_factor": 0.5, "_FillValue": np.int64(-9999)})
    src = tmp_path / "wide_int.nc"
    ds.to_netcdf(src, engine="h5netcdf")
    with pytest.raises(ValueError, match="float64"):
        audit(src, {**BASE, "variables": {"quantity": "state"}}, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_integer_fill_sentinel_not_an_observation(nc, tmp_path):
    with xr.open_dataset(nc, decode_cf=False) as raw:
        ds = raw.load()
    fill = np.iinfo(np.int64).min
    data = np.ones(ds.sizes["time"], dtype=np.int64)
    data[0] = fill
    ds["quantity"] = ("time", data, {"_FillValue": fill})
    src = tmp_path / "wide_fill.nc"
    ds.to_netcdf(src, engine="h5netcdf")
    out = tmp_path / "out"
    audit(src, {**BASE, "variables": {"quantity": "state"}}, out)
    with xr.open_dataset(out / "date.nc", decode_cf=False) as result:
        assert np.isnan(result.quantity.values[0])
        assert result.quantity.values[1] == 1


def test_quality_ranges_are_not_silently_ignored(nc, tmp_path):
    def declare_bounds(ds):
        ds.pr.attrs["valid_range"] = [0, 100]
        return ds

    src = edit(nc, tmp_path / "qc.nc", declare_bounds)
    assert "valid_range" in inspect_input(src)["excluded"]["pr"]
    with pytest.raises(ValueError, match="valid_range"):
        audit(src, BASE, tmp_path / "out")


def test_sample_writer_failure_can_retry(tmp_path, monkeypatch):
    from calendar_bench import samples

    def failed_write(path, *args):
        path.write_bytes(b"partial")
        raise OSError("simulated file write failure")

    dest = tmp_path / "sample.nc"
    with monkeypatch.context() as patch:
        patch.setattr(samples, "_write_nc", failed_write)
        with pytest.raises(OSError, match="simulated"):
            make_sample("360_day", dest)
    assert not list(tmp_path.iterdir())
    assert inspect_input(make_sample("360_day", dest))["days"] == 720
