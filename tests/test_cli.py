"""The CLI is a contract: JSON success, actionable stderr, no partial output.

Only the first test needs separate interpreter startups. Failure tests exercise
the exact CLI entry point with isolated temporary inputs and directories.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from calendar_bench import audit, cli


CONFIG = {"target_calendar": "proleptic_gregorian", "state_gap": "linear",
          "variables": {"pr": "amount", "tas": "state"}}
MEMBERS = {"date.nc", "year.nc", "ledger.csv", "stats.csv",
           "methods.md", "frozen.json", "manifest.json"}
ROOT = Path(__file__).resolve().parents[1]


def h(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def filesums(parent):
    return {p.name: h(p) for p in parent.iterdir() if p.is_file()}


def write(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def call(capsys, *args, code=0):
    result = cli.main([str(a) for a in args])
    out, err = capsys.readouterr()
    assert result == code, (out, err)
    if code:
        assert not out.strip() and "calendar-bench:" in err and "Traceback" not in err
        return err
    assert not err.strip()
    return json.loads(out)


@pytest.fixture
def fresh(tmp_path, capsys):
    source, config, bundle = (tmp_path / name for name in ("source.nc", "config.json", "old run"))
    call(capsys, "sample", "--calendar", "360_day", "--out", source)
    write(config, CONFIG)
    call(capsys, "run", "--input", source, "--config", config, "--out", bundle)
    return source, config, bundle


def test_new_user_cli_round_trip_from_unrelated_workdir(tmp_path):
    cwd = tmp_path / "not a checkout"
    home = tmp_path / "empty home"
    cwd.mkdir()
    home.mkdir()
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONNOUSERSITE": "1",
           "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1",
           "HOME": str(home), "USERPROFILE": str(home),
           "XDG_CONFIG_HOME": str(home / "config"), "XDG_CACHE_HOME": str(home / "cache")}
    def run(*args):
        r = subprocess.run([sys.executable, "-m", "calendar_bench", *args], cwd=cwd,
                           env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert r.returncode == 0, (r.stdout, r.stderr)
        return json.loads(r.stdout)

    run("sample", "--calendar", "360_day", "--out", "sample.nc")
    initial_sha = h(cwd / "sample.nc")
    attrs = run("inspect", "--input", "sample.nc")
    assert attrs["days"] == 720 and set(attrs["variables"]) == {"pr", "tas"}
    write(cwd / "decisions.json", CONFIG)
    run("run", "--input", "sample.nc", "--config", "decisions.json", "--out", "study run")
    result = run("verify", "study run")
    original = cwd / "study run"
    assert set(filesums(original)) == MEMBERS
    assert result["sha256"] == {f: h(original / f) for f in MEMBERS - {"manifest.json"}}
    assert read(original / "frozen.json")["input_sha256"] == initial_sha
    # Different folder, filename and working-directory history are not evidence.
    folder = cwd / "moved data"
    folder.mkdir()
    shutil.copyfile(cwd / "sample.nc", folder / "identical.nc")
    rv = run("replay", "--input", "moved data/identical.nc", "--frozen", "study run/frozen.json",
             "--out", "replayed")
    assert rv["byte_match"] is True and filesums(cwd / "replayed") == filesums(original)
    assert h(cwd / "sample.nc") == initial_sha


def test_reject_existing_outputs_and_duplicate_decisions(fresh, capsys):
    source, cfg, output = fresh
    original = filesums(output)
    source_hash = h(source)
    assert "exist" in call(capsys, "sample", "--calendar", "noleap", "--out", source, code=2).lower()
    assert "overwrite" in call(capsys, "run", "--input", source, "--config", cfg,
                               "--out", output, code=2).lower()
    cfg.write_text('{"target_calendar":"noleap","state_gap":"leave","state_gap":"linear",'
                   '"variables":{"pr":"amount"}}', encoding="utf-8")
    new = output.parent / "retry"
    assert "duplicate" in call(capsys, "run", "--input", source, "--config", cfg,
                               "--out", new, code=2).lower()
    assert not new.exists()
    assert h(source) == source_hash and filesums(output) == original
    write(cfg, CONFIG)
    call(capsys, "run", "--input", source, "--config", cfg, "--out", new)
    assert filesums(new) == original


@pytest.mark.parametrize("change", ["input", "runtime", "scientific-policy", "expected-hash"])
def test_replay_refuses_mismatch_then_accepts_original(fresh, capsys, change):
    source, _, bundle = fresh
    new = bundle.parent / "retry here"
    target = bundle.parent / "copy.nc"
    shutil.copyfile(source, target)
    initial = filesums(bundle)
    record = read(bundle / "frozen.json")
    if change == "input":
        # The data may still decode unchanged, but this is not the frozen input.
        with target.open("ab") as f:
            f.write(b"changed")
    elif change == "runtime":
        record["runtime"]["xarray"] = "0.0.0"
    elif change == "scientific-policy":
        record["config"]["state_gap"] = "leave"
    else:
        record["expected"]["stats.csv"] = "0" * 64
    frozen = bundle.parent / "copy.json"
    write(frozen, record)
    err = call(capsys, "replay", "--input", target, "--frozen", frozen,
               "--out", new, code=2).lower()
    assert "replay" in err
    assert not new.exists()
    assert not any(bundle.parent.glob(".calendar-bench-*"))
    call(capsys, "replay", "--input", source, "--frozen", bundle / "frozen.json", "--out", new)
    assert filesums(bundle) == initial == filesums(new)


def test_verify_detects_modified_missing_and_extra_members(fresh, capsys):
    _, _, bundle = fresh
    path = bundle / "stats.csv"
    good = path.read_bytes()
    path.write_bytes(good + b"\n")
    assert "mismatch" in call(capsys, "verify", bundle, code=2).lower()
    path.unlink()
    call(capsys, "verify", bundle, code=2)
    path.write_bytes(good)
    extra = bundle / "notes.txt"
    extra.write_text("not part of the export", encoding="utf-8")
    call(capsys, "verify", bundle, code=2)
    extra.unlink()
    call(capsys, "verify", bundle)


@pytest.mark.parametrize("bad_record", ["list", "incomplete"])
def test_manifested_record_still_needs_frozen_schema(fresh, capsys, bad_record):
    _, _, bundle = fresh
    record = read(bundle / "frozen.json")
    record = [] if bad_record == "list" else {"expected": record["expected"]}
    write(bundle / "frozen.json", record)
    manifest = read(bundle / "manifest.json")
    manifest["sha256"]["frozen.json"] = h(bundle / "frozen.json")
    write(bundle / "manifest.json", manifest)
    # A generator can produce consistent file hashes for an incomplete record.
    # This is schema validation, not a claim that manifests authenticate origin.
    call(capsys, "verify", bundle, code=2)


def test_late_write_failure_rolls_back_and_restores(fresh, capsys, monkeypatch):
    source, cfg, prior = fresh
    before, source_before = filesums(prior), h(source)
    dest = prior.parent / "interrupted"
    def interrupted(*args, **kwargs):
        raise OSError("test: input/output error creating methods attachment")
    with monkeypatch.context() as m:
        m.setattr(audit, "_methods", interrupted)
        assert "input/output error" in call(capsys, "run", "--config", cfg, "--input", source,
                                            "--out", dest, code=2)
    assert not dest.exists() and not any(prior.parent.glob(".calendar-bench-*"))
    assert h(source) == source_before and filesums(prior) == before
    call(capsys, "run", "--config", cfg, "--input", source, "--out", dest)
    assert filesums(dest) == before
