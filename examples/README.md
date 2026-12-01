# Synthetic evidence kit · Calendar Bench 0.1.0

These are **project-authored synthetic CF NetCDFs**, not field observations or forecasts. The 360-day, noleap and proleptic Gregorian files span 1999–2000; each has a known missing day and a pulse. `config.json` assigns precipitation amounts and temperature states and keeps structural gaps missing. `reference/` is the complete result for the **360-day input only**. See its methods.md first.

Installed Calendar Bench (Python 3.11–3.13) can inspect or reproduce the bundle. From the parent of the examples directory:

```bash
calendar-bench verify examples/reference
calendar-bench replay --input examples/360_day.nc --frozen examples/reference/frozen.json --out replayed
```

To rebuild a fixture from its recipe: `calendar-bench sample --calendar 360_day --out new.nc`; compare its SHA-256 with the `input_sha256` in the frozen record. For the other fixtures, use `run` rather than the 360-day reference's `replay`. Source, docs and instructions: [Calendar Bench](https://github.com/Master-626/climate-calendar-bench).
