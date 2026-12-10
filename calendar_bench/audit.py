"""Construct a self-contained, deterministic evidence directory; no in-place edits."""

import csv
import hashlib
import json
import re
import shutil
import tempfile
from importlib.metadata import version
from pathlib import Path

from . import __version__
from . import engine

DATA = ("date.nc", "year.nc", "ledger.csv", "stats.csv", "methods.md")
PAYLOAD = (*DATA, "frozen.json")
RUNTIME = ("xarray", "numpy", "pandas", "scipy", "cftime", "h5netcdf", "h5py")


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False,
                                    allow_nan=False) + "\n", encoding="utf-8", newline="\n")


def read_json(path):
    def unique(items):
        obj = {}
        for k, v in items:
            if k in obj:
                raise ValueError(f"Duplicate JSON key: {k}")
            obj[k] = v
        return obj
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def validate_config(cfg):
    if not isinstance(cfg, dict) or set(cfg) != {"target_calendar", "state_gap", "variables"}:
        raise ValueError("Config must explicitly contain only target_calendar, variables and state_gap.")
    if cfg["state_gap"] not in ("leave", "linear"):
        raise ValueError("state_gap must be leave or linear.")
    if cfg["target_calendar"] not in (*engine.CALENDARS, "standard", "gregorian", "365_day"):
        raise ValueError("target_calendar must name a supported CF calendar.")
    vars_ = cfg["variables"]
    if not isinstance(vars_, dict) or not vars_:
        raise ValueError("Select at least one variable with an explicit role.")
    if any(not isinstance(k, str) or not k or v not in ("state", "amount") for k, v in vars_.items()):
        raise ValueError("Each selected variable must have an explicit state or amount role.")
    return {**cfg, "variables": dict(sorted(vars_.items()))}


def runtime():
    return {"calendar-bench": __version__, **{k: version(k) for k in RUNTIME}}


def _methods(stage, info, cfg, sha):
    with (stage / "stats.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    def esc(v):
        return str(v).replace("|", "\\|").replace("\n"," ").replace("\r"," ")
    lines = [
        "# Calendar conversion · methods attachment", "",
        f"Input SHA-256: `{sha}`. Calendar: **{info['source_calendar']} → {cfg['target_calendar']}**. "
        f"Complete daily years: {info['years'][0]}–{info['years'][-1]}.",
        "", "## Decisions", "",
        "Both alternatives were computed from the same original file, not from each other. "
        "xarray.Dataset.convert_calendar was applied to day identifiers. Date alignment preserves "
        "month/day where possible; year alignment uses relative position when a 360_day axis is involved. "
        "Without a 360_day axis xarray ignores align_on, so the two maps can coincide. "
        "Each result uses a complete target-year grid, including unmapped December endpoints.",
        "", "Roles: " + ", ".join(f"`{esc(k)}` = {v}" for k, v in cfg["variables"].items()) + ". "
        "An amount is a per-day amount, not a rate. No rate conversion, redistribution or mass conservation is implied.",
        "", f"Structural state-gap policy: **{cfg['state_gap']}**. Leave keeps new dates missing. Linear "
        "uses finite bracketing mapped observations in the same target year. Source missing values, "
        "unbracketed edges and amounts are never interpolated. See the per-variable ledger for actual decisions.",
        "", "## Annual comparison (finite observations only)", "",
        "|Variable|Role|Map|Year|Valid / grid|Mean|Amount sum|Maximum|First peak date|",
        "|---|---|---|---:|---:|---:|---:|---:|---|"]
    for r in rows:
        if r["period"] == "ANN":
            vals = [r[k] for k in ("variable", "role", "strategy", "year")]
            vals += [r['valid_days'] + " / " + r['days']] + [r[k] or "—" for k in ("mean", "total", "maximum", "peak_date")]
            lines.append("|" + "|".join(map(esc, vals)) + "|")
    lines.extend(["", "The amount sum is a partial sum if coverage is incomplete, not an imputed annual total. "
        "Blank statistics mean unavailable or inapplicable. Tied maxima use the earliest finite date; "
        "dates are expressed in each row's calendar. Units are those of the selected input variable.",
        "", "The accompanying stats.csv includes ANN and DJF/MAM/JJA/SON for source, date and year. "
        "DJF groups January, February and December of the *same labeled year*, not December of the prior year. "
        "The denominator for a mean is valid_days, not days. No area weights or cross-model aggregation.",
        "", "## Evidence and replay", "", "ledger.csv contains source-only dropped rows and complete target-day rows "
        "for each variable and strategy. Empty date/value cells are intentional. date.nc and year.nc encode target CF time. "
        "frozen.json binds input bytes, selected decisions, software versions and evidence hashes. "
        "manifest.json checks the whole bundle (excluding itself); it is not a signature.", "",
        "`calendar-bench replay --input ORIGINAL.nc --frozen frozen.json --out NEW_DIRECTORY`",
        "", "## Interpretation", "", "This comparison does not select a scientifically correct policy. "
        "Inspect changes near events, missing observations and seasonal boundaries before choosing. "
        "[xarray conversion reference](https://docs.xarray.dev/en/stable/generated/xarray.Dataset.convert_calendar.html) · "
        "[xclim discussion #841](https://github.com/Ouranosinc/xclim/issues/841).", ""])
    (stage/"methods.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")


def _build(input_path, config, out_dir, expected=None):
    cfg = validate_config(config)
    out = Path(out_dir).absolute()
    if out.exists() or out.is_symlink():
        raise FileExistsError(f"Refusing to overwrite existing destination: {out.name}")
    inp = Path(input_path)
    if not inp.is_file():
        raise ValueError("Input NetCDF file not found.")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".calendar-bench-", dir=out.parent) as tmp:
        tmp = Path(tmp)
        # Snapshot bytes before decoding, so the hash is for the actual data read.
        snap = tmp/"input.nc"
        shutil.copyfile(inp, snap)
        sha = digest(snap)
        if expected is not None and sha != expected.get("input_sha256"):
            raise ValueError("Replay refused: input SHA-256 mismatch.")
        stage = tmp/"result"
        stage.mkdir()
        info = engine.audit(snap, cfg, stage)
        _methods(stage, info, cfg, sha)
        frozen = {"schema": 1, "input_sha256": sha, "source_calendar": info["source_calendar"],
                  "config": cfg, "runtime": runtime(), "expected": {k: digest(stage/k) for k in DATA}}
        if expected is not None and frozen != expected:
            raise ValueError("Replay differs from frozen evidence; no output committed.")
        write_json(stage/"frozen.json", frozen)
        write_json(stage/"manifest.json", {"schema": 1, "sha256": {k:digest(stage/k) for k in PAYLOAD}})
        verify(stage)
        if out.exists() or out.is_symlink():
            raise FileExistsError("Output created by another process; refusing overwrite.")
        stage.rename(out)
    return info


def run_audit(input_path, config, out_dir):
    return _build(input_path, config, out_dir)


def replay(input_path, frozen_path, out_dir):
    record = read_json(frozen_path)
    if (not isinstance(record, dict) or type(record.get("schema")) is not int
            or record["schema"] != 1 or record.get("runtime") != runtime()):
        raise ValueError("Replay needs schema 1 and the exact recorded engine/science dependency versions.")
    return _build(input_path, record.get("config"), out_dir, record)


def verify(path):
    path = Path(path)
    expected = set(PAYLOAD) | {"manifest.json"}
    if {p.name for p in path.iterdir()} != expected or any(
        (path/k).is_symlink() or not (path/k).is_file() for k in expected
    ):
        raise ValueError("Incomplete, unexpected or linked files in bundle.")
    manifest = read_json(path/"manifest.json")
    if not isinstance(manifest, dict) or type(manifest.get("schema")) is not int:
        raise ValueError("Invalid manifest schema: expected integer 1.")
    if manifest != {"schema": 1, "sha256": {k:digest(path/k) for k in PAYLOAD}}:
        raise ValueError("Evidence SHA-256 mismatch; use a clean run or trusted original.")
    frozen = read_json(path/"frozen.json")
    keys = {"schema", "input_sha256", "source_calendar", "config", "runtime", "expected"}
    if (not isinstance(frozen, dict) or set(frozen) != keys or type(frozen["schema"]) is not int
            or frozen["schema"] != 1 or frozen["source_calendar"] not in engine.CALENDARS
            or not isinstance(frozen["input_sha256"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", frozen["input_sha256"])
            or not isinstance(frozen["runtime"], dict)
            or set(frozen["runtime"]) != {"calendar-bench", *RUNTIME}
            or not all(isinstance(x, str) and x for x in frozen["runtime"].values())):
        raise ValueError("Invalid frozen evidence schema, input checksum or version record.")
    validate_config(frozen["config"])
    if frozen.get("expected") != {k:digest(path/k) for k in DATA}:
        raise ValueError("Frozen evidence mismatch.")
    return manifest


def summarize(path, year=None):
    """Verify a bundle and count ledger statuses by strategy and variable.

    An optional year selects target dates and source-only drops in that year.
    Counts include zero-valued statuses and never modify or recompute evidence.
    """
    if year is not None and (type(year) is not int or not 1583 <= year <= 9999):
        raise ValueError("Summary year must be an integer from 1583 through 9999.")
    path = Path(path)
    verify(path)
    frozen = read_json(path / "frozen.json")
    config = frozen["config"]
    variables = dict(sorted(config["variables"].items()))
    counts = {strategy: {name: dict.fromkeys(engine.STATUSES, 0) for name in variables}
              for strategy in engine.STRATEGIES}
    years = set()
    with (path / "ledger.csv").open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        required = {"strategy", "variable", "role", "source_date", "target_date", "status"}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError("Ledger is missing columns required for a summary.")
        for row in reader:
            strategy, name, status = row["strategy"], row["variable"], row["status"]
            date = row["target_date"] or row["source_date"]
            if (strategy not in counts or name not in variables or status not in engine.STATUSES
                    or row["role"] != variables[name] or not isinstance(date, str)
                    or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", date)):
                raise ValueError("Ledger contains an invalid strategy, variable, role, status or date.")
            row_year = int(date[:4])
            years.add(row_year)
            if year is None or row_year == year:
                counts[strategy][name][status] += 1
    if not years:
        raise ValueError("Ledger contains no daily rows.")
    if year is not None and year not in years:
        raise ValueError(f"Year {year} is not present in this bundle.")
    return {"source_calendar": frozen["source_calendar"],
            "target_calendar": config["target_calendar"],
            "years": sorted(years) if year is None else [year],
            "variables": variables, "counts": counts}
