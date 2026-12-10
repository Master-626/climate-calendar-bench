"""Explicit, daily-only calendar conversion and a trace for every observation.

Only coordinate provenance is obtained from xarray. Source NaNs never erase a
mapping, and no missing value is interpreted as a zero daily accumulation.
"""
from __future__ import annotations

import csv
import math
import re
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path

import cftime
import numpy as np
import xarray as xr
from xarray.coding.times import CFDatetimeCoder

CALENDARS = ("360_day", "noleap", "proleptic_gregorian")
_ALIASES = {"365_day": "noleap", "standard": "proleptic_gregorian",
            "gregorian": "proleptic_gregorian", **{k: k for k in CALENDARS}}
STRATEGIES = ("date", "year")
STATUSES = ("mapped", "source_missing", "inserted", "dropped", "interpolated")
LEDGER_FIELDS = ("strategy", "variable", "role", "source_date", "target_date", "status",
                 "source_value", "target_value", "reason", "left_source_date", "right_source_date")
STATS_FIELDS = ("strategy", "variable", "role", "units", "year", "period", "days",
                "valid_days", "mean", "total", "maximum", "peak_date")
_SEASONS = ("DJF", "DJF", "MAM", "MAM", "MAM", "JJA", "JJA", "JJA", "SON", "SON", "SON", "DJF")
_ONE_DAY = timedelta(days=1)
_RESERVED = {"time", "calendar", "Conventions"}


def _calendar(name):
    if not isinstance(name, str) or name not in _ALIASES:
        raise ValueError(f"Unsupported or undeclared CF calendar: {name!r}. "
                         "Choose 360_day, noleap or proleptic_gregorian.")
    return _ALIASES[name]


def _as_date(x):
    return f"{x.year:04d}-{x.month:02d}-{x.day:02d}"


def _open(path):
    p = Path(path)
    if not p.is_file():
        raise ValueError("Input must be a local NetCDF file.")
    try:
        return xr.open_dataset(p, decode_times=CFDatetimeCoder(use_cftime=True),
                               decode_timedelta=False, cache=False)
    except (ValueError, TypeError, OverflowError, KeyError, OSError) as exc:
        raise ValueError(f"Cannot decode CF NetCDF time/data: {exc}") from exc


def _metadata(ds):
    if "time" not in ds.coords or ds.time.dims != ("time",):
        raise ValueError("A one-dimensional CF coordinate named time is required.")
    for key in ("bounds", "climatology"):
        if key in ds.time.attrs or key in ds.time.encoding:
            raise ValueError(f"Explicit time {key} are outside this timestamp-only audit; "
                             "review the intervals before preparing daily point labels.")
    native = ds.time.encoding.get("calendar")
    cal = _calendar(native)
    dates = ds.time.values.tolist()
    if not dates or not all(isinstance(d, cftime.datetime) for d in dates):
        raise ValueError("Expected daily CF dates with explicit calendar and '<unit> since ...' units.")
    a, b = dates[0], dates[-1]
    if any(d.year < 1583 or d.year > 9999 for d in dates):
        raise ValueError("Only modern calendar years 1583 through 9999 are supported.")
    if any(d.hour or d.minute or d.second or d.microsecond for d in dates):
        raise ValueError("Time values must be at midnight; subdaily/non-midnight axes are unsupported.")
    for p, q in zip(dates, dates[1:]):
        if q - p != _ONE_DAY:
            raise ValueError(f"Irregular daily time axis between {_as_date(p)} and {_as_date(q)}: "
                             "refusing to infer, merge or fill source dates.")
    if (a.month, a.day) != (1, 1) or (b.month, b.day) != (12, b.daysinmonth):
        raise ValueError("Complete calendar years are required (Jan 1 through the last day of Dec).")

    candidates = {}
    excluded = {}
    for name, v in ds.data_vars.items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) or name in _RESERVED:
            excluded[name] = "Use an ASCII CF variable identifier distinct from time/calendar."
        elif v.dims != ("time",):
            excluded[name] = "Select a single daily time series first; extra dimensions are unsupported."
        elif v.dtype.kind not in "fiu":
            excluded[name] = "Only real-valued numeric variables are supported."
        elif any(k in v.attrs for k in ("sample_dimension", "instance_dimension",
                                        "flag_values", "flag_masks", "flag_meanings")):
            excluded[name] = "Categorical flags and ragged sampling arrays are unsupported."
        elif any(k in v.attrs for k in ("valid_min", "valid_max", "valid_range", "ancillary_variables")):
            keys = [k for k in ("valid_min", "valid_max", "valid_range", "ancillary_variables") if k in v.attrs]
            excluded[name] = (f"Resolve input {', '.join(keys)} explicitly and document your "
                              "quality mask; these constraints are not silently discarded.")
        else:
            candidates[name] = {"units": str(v.attrs.get("units", "")),
                                "long_name": str(v.attrs.get("long_name", name)),
                                "cell_methods": str(v.attrs.get("cell_methods", ""))}
    return {"source_calendar": cal, "declared_calendar": str(native),
            "years": list(range(a.year, b.year + 1)), "days": len(dates),
            "variables": candidates, "excluded": excluded}, dates


def inspect_input(input_path):
    """Read the axis and eligible variables, without guessing variable roles."""
    with _open(input_path) as ds:
        info, _ = _metadata(ds)
        return info


def _target_dates(years, calendar):
    # A complete year envelope includes terminal structural holes (e.g. Dec 31).
    start = cftime.datetime(years[0], 1, 1, calendar=calendar)
    end = cftime.datetime(years[-1], 12, 30 if calendar == "360_day" else 31, calendar=calendar)
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def _index_map(source_axis, target, strategy, target_labels):
    marker = xr.Dataset({"row": ("time", np.arange(source_axis.size, dtype=np.int64))},
                        # Auxiliary coordinates can be named "row" too. Only
                        # the time variable belongs in this provenance marker.
                        coords={"time": source_axis.variable})
    remapped = marker.convert_calendar(target, align_on=strategy, use_cftime=True)
    lookup = {_as_date(d): int(i) for d, i in zip(remapped.time.values, remapped.row.values)}
    if len(lookup) != remapped.sizes["time"] or not set(lookup).issubset(target_labels):
        raise ValueError("Unexpected duplicated or out-of-range target coordinate from xarray.")
    pairing = np.asarray([lookup.get(s, -1) for s in target_labels], dtype=np.int64)
    dropped = sorted(set(range(source_axis.size)).difference(lookup.values()))
    return pairing, dropped


def _value(x):
    return None if not np.isfinite(x) else float(x)


def _group_dates(dates):
    result = defaultdict(list)
    for i, d in enumerate(dates):
        result[(d.year, "ANN")].append(i)
        result[(d.year, _SEASONS[d.month - 1])].append(i)
    return result


def _stats(writer, strategy, name, role, units, groups, labels, data):
    for (yr, period), indices in groups.items():
        arr = data[indices]
        valid = np.isfinite(arr)
        n = int(np.count_nonzero(valid))
        mean = total = maximum = peak = None
        if n:
            good = arr[valid]
            try:
                complete_sum = math.fsum(good)
            except OverflowError as exc:
                raise ValueError(f"Floating-point overflow in {name} {yr} {period}.") from exc
            mean = complete_sum / n
            if role == "amount":
                total = complete_sum
            maximum = float(good.max())
            peak = labels[indices[int(np.flatnonzero(arr == maximum)[0])]]
        writer.writerow((strategy, name, role, units, yr, period, len(indices), n,
                         mean, total, maximum, peak))


def _roles_and_settings(config, info):
    if not isinstance(config, dict):
        raise ValueError("Configuration must be an object.")
    if "target_calendar" not in config:
        raise ValueError("A target_calendar must be explicitly declared.")
    target = _calendar(config["target_calendar"])
    roles = config.get("variables")
    if not isinstance(roles, dict) or not roles:
        raise ValueError("Declare each selected variable as 'state' or 'amount'; no roles are inferred.")
    for name, role in roles.items():
        if name not in info["variables"]:
            reason = info["excluded"].get(name, "not present in the input")
            raise ValueError(f"Cannot audit variable {name!r}: {reason}")
        if role not in ("state", "amount"):
            raise ValueError(f"Unknown role {role!r} for {name!r}: declare 'state' or 'amount'.")
        methods = info["variables"][name]["cell_methods"]
        if ((role == "state" and re.search(r"\btime\s*:\s*sum\b", methods))
            or (role == "amount" and re.search(r"\btime\s*:\s*(mean|minimum|maximum|variance)\b", methods))):
            raise ValueError(f"Role {role!r} for {name!r} conflicts with its declared CF "
                             f"cell_methods {methods!r}; supply a suitable series and explicit role.")
    gap = config.get("state_gap")
    if gap not in ("leave", "linear"):
        raise ValueError("Declare state_gap as 'leave' or 'linear'.")
    return target, dict(sorted(roles.items())), gap


def _target_series(source, pairing, years, role, policy):
    values = np.full(len(pairing), np.nan)
    matched = pairing >= 0
    values[matched] = source[pairing[matched]]
    audit_gaps = {}
    # Traverse maximal runs of unmatched labels. A mapped source NaN is an
    # absolute barrier, not a hole to bridge; neither end may cross a year.
    i = 0
    while i < len(pairing):
        if matched[i]:
            i += 1
            continue
        left = i - 1
        while i < len(pairing) and not matched[i]:
            i += 1
        right = i
        if role == "amount":
            why = "no_source_amount_not_filled"
        elif policy == "leave":
            why = "no_source_leave_policy"
        elif left < 0 or right >= len(pairing) or years[left] != years[right]:
            why = "no_source_year_boundary"
        elif not np.isfinite([values[left], values[right]]).all():
            why = "no_source_missing_anchor"
        else:
            why = "linear_bounded_structural_gap"
        for k in range(left + 1, right):
            if why == "linear_bounded_structural_gap":
                w = (k - left) / (right - left)
                values[k] = (1 - w) * values[left] + w * values[right]
                audit_gaps[k] = (why, int(pairing[left]), int(pairing[right]))
            else:
                audit_gaps[k] = (why, None, None)
    return values, audit_gaps


def _write_nc(path, ds, target, start_year):
    # NetCDF3 classic via scipy gives an interoperable, timestamp-free product.
    encoding = {"time": {"units": f"days since {start_year:04d}-01-01 00:00:00",
                         "calendar": target, "dtype": "int32", "_FillValue": None}}
    for name in ds.data_vars:
        encoding[name] = {"dtype": "float64", "_FillValue": np.float64(np.nan)}
    ds.to_netcdf(path, engine="scipy", format="NETCDF3_64BIT", encoding=encoding)


def _observations(ds, name, input_path):
    v = ds[name]
    for key in ("add_offset", "scale_factor"):
        if key in v.encoding:
            x = np.asarray(v.encoding[key])
            if x.ndim != 0 or x.dtype.kind != "f" or not np.isfinite(x):
                raise ValueError(f"{name} requires a finite floating-point scalar for packed {key}.")
    decoded = v.values
    numbers = decoded.astype(np.float64)
    if np.isinf(numbers).any():
        raise ValueError(f"Infinite observation in {name}: clean to a finite value or CF missing.")
    disk = np.dtype(v.encoding.get("dtype", decoded.dtype))
    # A CF missing sentinel or scale/offset can turn a stored integer into
    # float *during* decoding. Checking only the decoded array comes too late.
    mantissa = min(53, np.finfo(decoded.dtype).nmant + 1) if decoded.dtype.kind == "f" else 53
    if disk.kind in "iu" and disk.itemsize * 8 > mantissa:
        with xr.open_dataset(input_path, decode_cf=False, cache=False) as raw_ds:
            stored = raw_ds[name]
            codes = stored.values[np.isfinite(numbers)]
            how = str(stored.attrs.get("_Unsigned", "")).lower()
            if (codes.dtype.kind, how) in (("i", "true"), ("u", "false")):
                codes = codes.view(codes.dtype.str.replace(codes.dtype.kind, "u" if how == "true" else "i"))
            if np.any(codes > 2**mantissa) or (codes.dtype.kind == "i" and np.any(codes < -(2**mantissa))):
                raise ValueError(f"Stored integers for {name} exceed the exact decoding range "
                                 f"(2**{mantissa}); refusing to round input codes into float64 output.")
    return numbers


def audit(input_path, config, out_dir):
    """Write two calendar datasets, a row ledger and source/target statistics.

    Writes only new files; the CLI manages transactional promotion/cleanup. For
    amount variables, totals sum the valid daily amounts only; inspect valid_days
    before comparing partial totals. The declared physical role is never guessed.
    """
    with _open(input_path) as ds:
        info, source_dates = _metadata(ds)
        target, roles, gap = _roles_and_settings(config, info)
        source_values = {name: _observations(ds, name, input_path) for name in roles}

        years = info["years"]
        targets = _target_dates(years, target)
        sl = list(map(_as_date, source_dates))
        tl = list(map(_as_date, targets))
        ty = [d.year for d in targets]
        sgroups, tgroups = _group_dates(source_dates), _group_dates(targets)
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        if any((out / n).exists() or (out / n).is_symlink()
               for n in ("date.nc", "year.nc", "ledger.csv", "stats.csv")):
            raise ValueError("Audit output member already exists; select a fresh output directory.")
        counts = {}
        with (out / "ledger.csv").open("x", encoding="utf-8", newline="") as lf, \
             (out / "stats.csv").open("x", encoding="utf-8", newline="") as sf:
            led = csv.writer(lf, lineterminator="\n")
            stats = csv.writer(sf, lineterminator="\n")
            led.writerow(LEDGER_FIELDS)
            stats.writerow(STATS_FIELDS)
            for name, role in roles.items():
                _stats(stats, "source", name, role, info["variables"][name]["units"],
                       sgroups, sl, source_values[name])
            for strategy in STRATEGIES:
                pairing, dropped = _index_map(ds.time, target, strategy, tl)
                cube = xr.Dataset(coords={"time": targets}, attrs={
                    "Conventions": "CF-1.8", "title": "Calendar Bench daily conversion",
                    "source_calendar": info["declared_calendar"], "mapping_strategy": strategy,
                    "state_gap_policy": gap, "amount_gap_policy": "leave missing",
                    "note": "See ledger.csv and stats.csv for provenance and valid-day denominators.",
                })
                cube.time.attrs.update(standard_name="time", axis="T")
                counter = Counter(dict.fromkeys(STATUSES, 0))
                for name, role in roles.items():
                    source = source_values[name]
                    values, gaps = _target_series(source, pairing, ty, role, gap)
                    for i, j in enumerate(pairing):
                        left = right = source_date = source_value = None
                        if j >= 0:
                            source_date = sl[j]
                            source_value = _value(source[j])
                            if source_value is None:
                                status, why = "source_missing", "missing_in_source_retained"
                            else:
                                status, why = "mapped", "xarray_coordinate_pair"
                        else:
                            why, a, b = gaps[i]
                            if a is None:
                                status = "inserted"
                            else:
                                status = "interpolated"
                                left, right = sl[a], sl[b]
                        counter[status] += 1
                        led.writerow((strategy, name, role, source_date, tl[i], status,
                                      source_value, _value(values[i]), why, left, right))
                    for j in dropped:
                        counter["dropped"] += 1
                        led.writerow((strategy, name, role, sl[j], None, "dropped",
                                      _value(source[j]), None, "no_xarray_target_date", None, None))
                    _stats(stats, strategy, name, role, info["variables"][name]["units"],
                           tgroups, tl, values)
                    # Keep descriptive metadata only: bounds/grid mapping/
                    # ancillary links would point to objects outside this file.
                    attrs = {k: str(ds[name].attrs[k]) for k in
                             ("units", "long_name", "standard_name", "cell_methods") if k in ds[name].attrs}
                    attrs["calendar_bench_role"] = role
                    cube[name] = ("time", values, attrs)
                _write_nc(out / f"{strategy}.nc", cube, target, years[0])
                counts[strategy] = dict(counter)
    return {"source_calendar": info["source_calendar"], "declared_calendar": info["declared_calendar"],
            "target_calendar": target, "years": years, "variables": roles,
            "state_gap": gap, "counts": counts}
