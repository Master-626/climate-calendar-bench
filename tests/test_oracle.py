"""Black-box calendar oracle. See docs/ORACLE.md for pencil-and-paper derivations.

No cftime, datetime helpers, xarray conversion, application fixtures or engine
helpers are used to construct expected answers. xarray only reads the export.
"""

import csv
from collections import Counter

import numpy as np
import pytest
import xarray as xr
from scipy.io import netcdf_file

from calendar_bench.audit import run_audit


YEARS = (1999, 2000)
CALENDARS = ("360_day", "noleap", "proleptic_gregorian")
ROLES = {"pr": "amount", "tas": "state"}
UNITS = {"pr": "mm", "tas": "K"}
PERIODS = {"ANN": tuple(range(1, 13)), "DJF": (12, 1, 2), "MAM": (3, 4, 5),
           "JJA": (6, 7, 8), "SON": (9, 10, 11)}

# Fixed, one-based day-of-year lookups; literal expected exceptions rather
# than a second invocation of the conversion routine under test.
GAPS = {(360, 365): {37, 109, 183, 255, 329},
        (360, 366): {31, 91, 153, 213, 275, 335}}
DROPS = {(365, 360): {37, 110, 183, 256, 329},
         (366, 360): {31, 92, 153, 214, 275, 336}}


def dates(calendar, year):
    months = [30] * 12
    if calendar != "360_day":
        leap = calendar == "proleptic_gregorian" and year == 2000
        months = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    return [f"{year:04}-{month:02}-{d:02}" for month, end in enumerate(months, 1)
            for d in range(1, end + 1)]


def observations(calendar, var, day):
    year, month, number = map(int, day.split("-"))
    if var == "pr":
        end_feb = 30 if calendar == "360_day" else (
            29 if calendar == "proleptic_gregorian" and year == 2000 else 28)
        if (month, number) == (2, end_feb):
            return 42 if year == 1999 else 62
        if day == "1999-06-15":
            return None
        return 2
    return {"01-30": 10, "02-01": 18, "04-01": None}.get(day[5:], 8)


def write_fixture(path, calendar, remove_day=False):
    days = [d for year in YEARS for d in dates(calendar, year)]
    indices = [i for i in range(len(days)) if not (remove_day and i == 43)]
    with netcdf_file(str(path), "w", version=2) as nc:
        nc.Conventions = b"CF-1.8"
        nc.createDimension("time", len(indices))
        t = nc.createVariable("time", "i", ("time",))
        t.units = b"days since 1999-01-01 00:00:00"
        t.standard_name = b"time"
        t.calendar = calendar.encode("ascii")
        t[:] = indices
        for var in ROLES:
            v = nc.createVariable(var, "d", ("time",))
            v.units = UNITS[var].encode("ascii")
            v._FillValue = np.float64(-9999)
            values = [observations(calendar, var, days[i]) for i in indices]
            v[:] = [-9999 if value is None else value for value in values]


def pairs(source, target, year, strategy):
    src, dst = dates(source, year), dates(target, year)
    if strategy == "date" or "360_day" not in (source, target) or source == target:
        # Calendar date is the join key, not a scaled day-of-year.
        return [(d, d) for d in sorted(set(src).intersection(dst))]
    key = len(src), len(dst)
    kept_src = [d for i, d in enumerate(src, 1) if i not in DROPS.get(key, ())]
    kept_dst = [d for i, d in enumerate(dst, 1) if i not in GAPS.get(key, ())]
    return list(zip(kept_src, kept_dst, strict=True))


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def case(tmp_path, source, target, gap="leave"):
    path = tmp_path / "fixture.nc"
    write_fixture(path, source)
    out = tmp_path / "result"
    run_audit(path, {"target_calendar": target, "state_gap": gap, "variables": ROLES}, out)
    return out


def number(cell):
    return None if cell == "" else float(cell)


def check_stats(rows, *, strategy, var, year, values):
    for period, months in PERIODS.items():
        row = rows[(strategy, var, year, period)]
        selected = [(day, val) for day, val in values if int(day[5:7]) in months]
        available = [(day, val) for day, val in selected if val is not None]
        assert row["role"] == ROLES[var]
        assert row["units"] == UNITS[var]
        assert int(row["days"]) == len(selected)
        assert int(row["valid_days"]) == len(available)
        total = sum(v for day, v in available)
        peak = max(v for day, v in available)
        assert number(row["mean"]) == pytest.approx(total / len(available))
        assert number(row["total"]) == (total if var == "pr" else None)
        assert number(row["maximum"]) == peak
        assert row["peak_date"] == min(d for d, v in available if v == peak)


@pytest.mark.parametrize("source", CALENDARS)
@pytest.mark.parametrize("target", CALENDARS)
def test_every_calendar_pair_against_literal_lookup(tmp_path, source, target):
    out = case(tmp_path, source, target)
    ledger = table(out / "ledger.csv")
    stats = table(out / "stats.csv")
    counts = Counter((r["strategy"], r["variable"], int(r["year"]), r["period"]) for r in stats)
    assert len(counts) == 3 * 2 * 2 * 5 and set(counts.values()) == {1}
    stats = {(r["strategy"], r["variable"], int(r["year"]), r["period"]): r for r in stats}
    for year in YEARS:
        for var in ROLES:
            check_stats(stats, strategy="source", var=var, year=year,
                        values=[(d, observations(source, var, d)) for d in dates(source, year)])
    for strategy in ("date", "year"):
        expected_count = 0
        with xr.open_dataset(out / f"{strategy}.nc", decode_times=xr.coders.CFDatetimeCoder(use_cftime=True)) as nc:
            target_days = [d for y in YEARS for d in dates(target, y)]
            assert [x.strftime("%Y-%m-%d") for x in nc.time.values] == target_days
            assert nc.time.encoding["calendar"] == target
            for var, role in ROLES.items():
                expected_values = []
                actual = [r for r in ledger if r["strategy"] == strategy and r["variable"] == var]
                wanted = {}
                for year in YEARS:
                    src, dst = dates(source, year), dates(target, year)
                    mapping = pairs(source, target, year, strategy)
                    by_target = {d: s for s, d in mapping}
                    covers = {s for s, d in mapping}
                    for d in dst:
                        s = by_target.get(d)
                        v = observations(source, var, s) if s else None
                        status = "inserted" if s is None else ("source_missing" if v is None else "mapped")
                        wanted[(s or "", d)] = (status, v, v)
                        expected_values.append((d, v))
                    for s in set(src) - covers:
                        wanted[(s, "")] = ("dropped", observations(source, var, s), None)
                    check_stats(stats, strategy=strategy, var=var, year=year,
                                values=expected_values[-len(dst):])
                expected_count += len(wanted)
                assert len(actual) == len(wanted)
                assert {r["role"] for r in actual} == {role}
                observed = {(r["source_date"], r["target_date"]):
                            (r["status"], number(r["source_value"]), number(r["target_value"]))
                            for r in actual}
                assert observed == wanted
                np.testing.assert_equal(nc[var].values, np.array(
                    [np.nan if v is None else v for d, v in expected_values]))
        assert sum(r["strategy"] == strategy for r in ledger) == expected_count


def test_arithmetic_examples_and_guarded_interpolation(tmp_path):
    out = case(tmp_path, "360_day", "proleptic_gregorian", gap="linear")
    stats = {(r["strategy"], r["variable"], int(r["year"]), r["period"]): r
             for r in table(out / "stats.csv")}
    # This is an additional direct check, not an expected value aggregated from
    # a computed per-day sequence. See the worked table in the documentation.
    for y, key, valid, total, peak in [
        (1999, "source", 359, 758, "1999-02-30"),
        (1999, "date", 357, 714, "1999-01-01"),
        (1999, "year", 359, 758, "1999-03-02"),
        (2000, "source", 360, 780, "2000-02-30"),
        (2000, "date", 359, 718, "2000-01-01"),
        (2000, "year", 360, 780, "2000-03-01"),
    ]:
        r = stats[(key, "pr", y, "ANN")]
        assert (int(r["valid_days"]), number(r["total"]), r["peak_date"]) == (valid, total, peak)
    for key, valid, total in [("source", 90, 180), ("date", 90, 180), ("year", 91, 242)]:
        r = stats[(key, "pr", 2000, "MAM")]
        assert int(r["valid_days"]) == valid
        assert number(r["mean"]) == pytest.approx(total / valid)
    ledger = table(out / "ledger.csv")
    rows = {(r["variable"], r["target_date"]): r for r in ledger
            if r["strategy"] == "date" and r["target_date"]}
    for var, day, status, expected in [
        ("tas", "2000-01-31", "interpolated", 14),
        ("pr",  "2000-01-31", "inserted", None),
        ("tas", "2000-03-31", "inserted", None),  # adjacent observed April 1 is missing
        ("tas", "2000-04-01", "source_missing", None),
        ("tas", "1999-12-31", "inserted", None),  # no cross-year bridge
        ("tas", "2000-12-31", "inserted", None),  # no extrapolation
    ]:
        row = rows[(var, day)]
        assert (row["status"], number(row["target_value"])) == (status, expected)
        assert row["reason"]
    jan = rows[("tas", "2000-01-31")]
    assert jan["source_date"] == ""
    assert (jan["left_source_date"], jan["right_source_date"]) == ("2000-01-30", "2000-02-01")
    assert not any(r["variable"] == "pr" and r["status"] == "interpolated" for r in ledger)
    with xr.open_dataset(out / "date.nc", decode_times=False) as nc:
        jan31 = 365 + 30
        assert nc.tas.values[jan31] == 14
        assert np.isnan(nc.pr.values[jan31])


@pytest.mark.parametrize("problem", ["unknown-role", "irregular-axis"])
def test_failed_audit_can_retry_same_destination(tmp_path, problem):
    path, out = tmp_path / "source.nc", tmp_path / "ticket"
    cfg = {"target_calendar": "proleptic_gregorian", "state_gap": "linear",
           "variables": {"pr": "guess" if problem == "unknown-role" else "amount", "tas": "state"}}
    write_fixture(path, "360_day", remove_day=problem == "irregular-axis")
    with pytest.raises(ValueError) as error:
        run_audit(path, cfg, out)
    assert str(error.value).strip()
    assert not out.exists(), "Invalid input/config must not leave a partial audit"
    # Correct the input and rerun with the exact same destination.
    cfg["variables"]["pr"] = "amount"
    write_fixture(path, "360_day")
    run_audit(path, cfg, out)
    assert all((out / name).stat().st_size > 0 for name in
               ("ledger.csv", "stats.csv", "date.nc", "year.nc", "manifest.json", "frozen.json", "methods.md"))


def test_zero_and_no_observations_are_different(tmp_path):
    path, out = tmp_path / "observations.nc", tmp_path / "audit"
    write_fixture(path, "noleap")
    # All observed zero in Jan/Feb/Dec; all unobserved in March/April/May.
    # The two summaries must not both report a numerical zero total.
    with netcdf_file(str(path), "a", mmap=False) as nc:
        pr = nc.variables["pr"]
        d0 = dates("noleap", 1999)
        pr[:365] = [-9999 if d[5:7] in ("03", "04", "05") else 0 for d in d0]
    run_audit(path, {"target_calendar": "proleptic_gregorian", "state_gap": "linear",
                     "variables": {"pr": "amount"}}, out)
    stats = {(r["strategy"], int(r["year"]), r["period"]): r for r in table(out / "stats.csv")}
    for strategy in ("source", "date", "year"):
        winter, spring = (stats[(strategy, 1999, period)] for period in ("DJF", "MAM"))
        assert (int(winter["valid_days"]), number(winter["total"]), winter["peak_date"]) == (90, 0, "1999-01-01")
        assert (int(spring["days"]), int(spring["valid_days"])) == (92, 0)
        assert [spring[k] for k in ("total", "mean", "maximum", "peak_date")] == [""] * 4
