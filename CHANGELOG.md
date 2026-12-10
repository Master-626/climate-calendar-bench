# Changes

## Unreleased — focused maintenance

- Add `calendar-bench summary BUNDLE [--year YEAR]` and `audit.summarize()` to verify
  an existing bundle and count all five mapping statuses by strategy and variable,
  including source-only dropped dates, without changing the evidence.
- Fix auxiliary coordinates named `row` colliding with the internal source-index
  marker; only the time variable is carried into the mapping dataset.
- Require integer schema version 1 in both manifests and replay records; JSON
  `true` and `1.0` no longer pass via Python's numeric equality.
- Add regression coverage for coordinate collisions, evidence schemas and summary
  integrity, year selection, missing values and guarded state interpolation.
- Add pinned Ruff linting, preserve the existing oracle/release jobs and action
  SHA pins, and extend push/PR science coverage to Windows/Python 3.12.
- Expand English and Chinese usage, configuration and offline validation guidance;
  include new tests in the source-release allowlist. Runtime dependencies and
  existing evidence formats are unchanged.

## 0.1.0 — First public release

- Daily CF inspection and side-by-side date/relative-year conversion for 360-day, noleap and modern Gregorian series.
- Explicit state/amount roles; traceable state-only interpolation; complete target grids and separate source-only drops.
- Calendar plate studio, daily ledger, seasonal and annual comparisons, NetCDF downloads, frozen configuration and deterministic replay.
- Three two-year synthetic inputs, an inspectable evidence bundle, independent hand-oracle tests, reproducible build recipe and live-session recording.
