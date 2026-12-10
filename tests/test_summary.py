"""Read-only summaries of real bundles, including source-only dropped dates."""

import json
import shutil
from pathlib import Path

import pytest

from calendar_bench import audit, cli


REFERENCE = Path(__file__).resolve().parents[1] / "examples" / "reference"


@pytest.fixture
def bundle(tmp_path):
    return Path(shutil.copytree(REFERENCE, tmp_path / "review bundle"))


def hashes(bundle):
    return {p.name: audit.digest(p) for p in bundle.iterdir()}


@pytest.mark.parametrize(
    "year,date_counts,year_counts",
    [
        (None, (716, 1, 14, 3, 0), (719, 1, 11, 0, 0)),
        (1999, (357, 1, 7, 2, 0), (359, 1, 5, 0, 0)),
        (2000, (359, 0, 7, 1, 0), (360, 0, 6, 0, 0)),
    ],
)
def test_reference_summary_counts_and_preserves_bytes(bundle, year, date_counts, year_counts):
    before = hashes(bundle)
    result = audit.summarize(bundle, year=year)
    assert result["source_calendar"] == "360_day"
    assert result["target_calendar"] == "proleptic_gregorian"
    assert result["years"] == ([1999, 2000] if year is None else [year])
    assert result["variables"] == {"pr": "amount", "tas": "state"}
    fields = ("mapped", "source_missing", "inserted", "dropped", "interpolated")
    expected = {"date": dict(zip(fields, date_counts, strict=True)),
                "year": dict(zip(fields, year_counts, strict=True))}
    assert result["counts"] == {
        strategy: {"pr": counts, "tas": counts} for strategy, counts in expected.items()
    }
    assert hashes(bundle) == before


@pytest.mark.parametrize("year_args,years", [((), [1999, 2000]), (("--year", "2000"), [2000])])
def test_summary_cli_json(bundle, capsys, year_args, years):
    assert cli.main(["summary", str(bundle), *year_args]) == 0
    stdout, stderr = capsys.readouterr()
    assert not stderr
    result = json.loads(stdout)
    assert result["years"] == years
    assert result == audit.summarize(bundle, year=2000 if year_args else None)


@pytest.mark.parametrize("year", [1582, 10000, 1998, 2001, True, 2000.0, "2000"])
def test_summary_rejects_invalid_or_absent_year(bundle, year):
    before = hashes(bundle)
    with pytest.raises(ValueError, match="[Yy]ear"):
        audit.summarize(bundle, year=year)
    assert hashes(bundle) == before


def test_summary_cli_rejects_absent_year(bundle, capsys):
    assert cli.main(["summary", str(bundle), "--year", "2001"]) == 2
    stdout, stderr = capsys.readouterr()
    assert stdout == ""
    assert "not present" in stderr and "Traceback" not in stderr


def test_summary_verifies_integrity_before_counting(bundle, capsys):
    ledger = bundle / "ledger.csv"
    ledger.write_bytes(ledger.read_bytes() + b"\n")
    before = hashes(bundle)
    assert cli.main(["summary", str(bundle)]) == 2
    stdout, stderr = capsys.readouterr()
    assert stdout == ""
    assert "SHA-256 mismatch" in stderr and "Traceback" not in stderr
    assert hashes(bundle) == before


def test_summary_does_not_require_the_recorded_runtime(bundle, monkeypatch):
    def unexpected_runtime_check():
        pytest.fail("Reading verified evidence must not require a replay runtime match.")

    monkeypatch.setattr(audit, "runtime", unexpected_runtime_check)
    assert audit.summarize(bundle, year=2000)["counts"]["date"]["pr"]["dropped"] == 1


@pytest.mark.parametrize("ledger", ["wrong,header\n", "strategy,variable,role,source_date,target_date,status\n",
                                  "strategy,variable,role,source_date,target_date,status\n"
                                  "date,pr,amount,2000-02-30,,unknown\n"])
def test_summary_rejects_unusable_ledger_even_when_hashes_match(bundle, ledger):
    (bundle / "ledger.csv").write_text(ledger, encoding="utf-8", newline="\n")
    frozen = audit.read_json(bundle / "frozen.json")
    frozen["expected"]["ledger.csv"] = audit.digest(bundle / "ledger.csv")
    audit.write_json(bundle / "frozen.json", frozen)
    manifest = audit.read_json(bundle / "manifest.json")
    for name in ("ledger.csv", "frozen.json"):
        manifest["sha256"][name] = audit.digest(bundle / name)
    audit.write_json(bundle / "manifest.json", manifest)
    audit.verify(bundle)
    with pytest.raises(ValueError, match="Ledger"):
        audit.summarize(bundle)


def test_summary_distinguishes_interpolated_state_gaps(tmp_path):
    from calendar_bench.samples import make_sample

    source = make_sample("360_day", tmp_path / "source.nc")
    output = tmp_path / "linear"
    audit.run_audit(source, {"target_calendar": "proleptic_gregorian", "state_gap": "linear",
                             "variables": {"pr": "amount", "tas": "state"}}, output)
    counts = audit.summarize(output)["counts"]
    assert counts["date"]["tas"] == {
        "mapped": 716, "source_missing": 1, "inserted": 2, "dropped": 3, "interpolated": 12,
    }
    assert counts["year"]["tas"] == {
        "mapped": 719, "source_missing": 1, "inserted": 0, "dropped": 0, "interpolated": 11,
    }
    for strategy, gaps in (("date", 14), ("year", 11)):
        assert counts[strategy]["pr"]["inserted"] == gaps
        assert counts[strategy]["pr"]["interpolated"] == 0
