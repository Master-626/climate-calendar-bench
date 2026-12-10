"""Evidence schemas must distinguish JSON integers from booleans and floats."""

from pathlib import Path
import shutil

import pytest

from calendar_bench import audit


ROOT = Path(__file__).resolve().parents[1]
INVALID_SCHEMAS = [True, 1.0, False, 2, "1", None]


@pytest.fixture
def reference_bundle(tmp_path):
    """Use the shipped payload bytes without requiring a new NetCDF conversion."""
    return shutil.copytree(ROOT / "examples" / "reference", tmp_path / "bundle")


@pytest.mark.parametrize("schema", INVALID_SCHEMAS)
def test_verify_rejects_non_version_one_integer_schema(reference_bundle, schema):
    path = reference_bundle / "manifest.json"
    manifest = audit.read_json(path)
    manifest["schema"] = schema
    audit.write_json(path, manifest)

    with pytest.raises(ValueError):
        audit.verify(reference_bundle)


def test_verify_accepts_integer_one_schema(reference_bundle):
    manifest = audit.verify(reference_bundle)
    assert type(manifest["schema"]) is int
    assert manifest["schema"] == 1


@pytest.mark.parametrize("schema", INVALID_SCHEMAS)
def test_replay_rejects_invalid_schema_before_build(
    reference_bundle, tmp_path, monkeypatch, schema
):
    path = reference_bundle / "frozen.json"
    record = audit.read_json(path)
    record["schema"] = schema
    audit.write_json(path, record)
    monkeypatch.setattr(audit, "runtime", lambda: record["runtime"])

    def unexpected_build(*args, **kwargs):
        pytest.fail("An invalid schema must be rejected before rebuilding evidence.")

    monkeypatch.setattr(audit, "_build", unexpected_build)
    destination = tmp_path / "replayed"
    with pytest.raises(ValueError):
        audit.replay(tmp_path / "input.nc", path, destination)
    assert not destination.exists()


def test_replay_accepts_integer_one_schema(reference_bundle, tmp_path, monkeypatch):
    path = reference_bundle / "frozen.json"
    record = audit.read_json(path)
    assert type(record["schema"]) is int and record["schema"] == 1
    monkeypatch.setattr(audit, "runtime", lambda: record["runtime"])
    calls = []
    result = object()

    def build(input_path, config, out_dir, expected):
        calls.append((input_path, config, out_dir, expected))
        return result

    monkeypatch.setattr(audit, "_build", build)
    source = tmp_path / "input.nc"
    destination = tmp_path / "replayed"
    assert audit.replay(source, path, destination) is result
    assert calls == [(source, record["config"], destination, record)]
