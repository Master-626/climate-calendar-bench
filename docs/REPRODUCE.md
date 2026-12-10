# Rebuild, verify, recover

## Audit replay

Use Python 3.12 in a new virtual environment (Ubuntu 3.11/3.13 and Windows 3.12 are exercised in CI). Install the project from the tagged source directory with `python -m pip install .`. The seven scientific/file-format packages are pinned. Read the methods attachment before comparing stats. The following commands need **no network** after dependency installation.

```sh
calendar-bench verify examples/reference
calendar-bench summary examples/reference --year 2000
calendar-bench replay --input examples/360_day.nc --frozen examples/reference/frozen.json --out runs/replayed
```

Replay refuses if the original bytes, release or science stack differ, or if rebuilding gives different evidence. Renaming the source does not change its identity. A manifest is not a signature: do not treat hashes supplied by an untrusted party as authentication. If publishing a real research example, review permissions and metadata before sharing. The studio is local and does not publish anything.

## Lint and tests, including offline setup

The commands below run from the repository root. Use a local wheelhouse containing
the versions pinned in `pyproject.toml` plus pytest 8.4.1, Ruff 0.11.13 and their
transitive dependencies, built for the selected OS and Python version. Replace
`/path/to/wheelhouse` with its real path (for example `C:\wheelhouse` on Windows).
No dependency index is contacted:

```sh
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install --no-index --find-links /path/to/wheelhouse setuptools==80.9.0 wheel==0.45.1
python -m pip install --no-index --find-links /path/to/wheelhouse --no-build-isolation -e . pytest==8.4.1 ruff==0.11.13
python -m ruff check .
python -m pytest -q
```

For an already prepared environment, only the last two commands are needed.
`pytest -q` also works because pytest explicitly includes the checkout on its
import path. Tests use generated synthetic data or the shipped reference bundle;
the suite makes no network requests and does not need a browser. Ruff checks
correctness rules while retaining the existing compact formatting.

Pushes and pull requests run a dedicated Ruff job and the science matrix:
Ubuntu/Python 3.11 and 3.13, Windows/Python 3.12. The original release/browser job
is retained. GitHub Actions installs dependencies during environment setup;
the scientific and integrity checks themselves operate offline.

## Release kits

From a checkout of the tag or the official extracted source kit:

```sh
python -m pip install -r requirements-dev.txt .
python -m ruff check .
python -m pytest -q
python -m playwright install chromium
python scripts/ui_acceptance.py
python scripts/build_release.py --out dist/release-a
python scripts/build_release.py --out dist/release-b
python scripts/release_check.py
```

Browser CI uses the hosted Chrome on Ubuntu 24.04 and falls back to Playwright Chromium with `--with-deps`. The release builder uses only the names listed in `release-files.txt`; it does not require Git and does not inspect credentials. It normalizes text to LF, builds the universal wheel using the pinned backend, and writes ZIP members in sorted order with fixed metadata. Copied media are already-captured assets, not regenerated on each build. The checksum list covers the source ZIP, wheel and evidence ZIP. The independent installed-wheel smoke test runs outside the checkout, verifies exact artifact hashes and regenerates the three original NetCDFs.

Use `python -m pip install /path/to/the.whl` to install the released wheel. Dependencies still need to be installed (or available from an offline wheelhouse). For downloadable checksums: on Linux use `sha256sum -c SHA256SUMS.txt` in the download directory; in PowerShell use `Get-FileHash -Algorithm SHA256 -LiteralPath <file>` and compare each result.

## Failure and recovery

|Problem|What to do|
|---|---|
|Missing/irregular time, partial year, unknown role or unsupported interval|Inspect the axis and original metadata; prepare an explicit complete daily series externally. Do not manufacture dates to silence the error. Correct the role/config, then retry.|
|Existing destination|Keep the old run. Choose a fresh path. A successful run is never updated in place.|
|Output error or interrupted compute|Ordinary exceptions clean the staging area and publish no partial bundle. A hard kill may leave a sibling `.calendar-bench-*` scratch directory. Stop the process, distinguish scratch from real output, inspect it and remove only that isolated scratch if no longer needed. Re-run into a new path.|
|Checksum or frozen mismatch|Restore original input/artifacts from a trusted copy and compare hashes. Do not edit the manifest to make a damaged bundle pass. Use a different output directory for a genuinely new analysis.|
|Studio rejects a file|Check the explicit calendar/time axis and variable eligibility. Studio accepts single local NetCDF3 uploads up to 12 MiB with a per-run 30,000 variable-day cap; use CLI for supported NetCDF4 or larger trusted inputs. An invalid run must not replace the last downloadable result.|
|Paper needs cross-year DJF or conserved redistribution|Those are different scientific questions; derive the desired statistic or strategy explicitly outside this release.|

For changed behavior, include a small synthetic case in the issue, expected versus observed ledger rows, manifest hashes and pinned versions. Never share credentials or unpublished datasets.
