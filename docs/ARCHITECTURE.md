# Where each decision lives

**One input, two independent maps, one evidence bundle.** Calendar Bench is a coordinate audit on individual daily series before multi-model alignment. It never opens a remote dataset, guesses a calendar, or fits a prediction model.

1. **Inspect.** `engine.inspect_input` decodes explicit CF time with cftime. It verifies an unbroken axis of midnight labels over full nominal years. It enumerates eligible variables and reasons for exclusions; it does not infer roles.
2. **Declare.** The CLI and loopback HTTP studio share one public API, `audit.run_audit(input_path, config, out_dir)`. Choose a target, a mapping-wide state-gap policy and a role for each selected variable. A rate is not a daily amount. These choices are part of the computation.
3. **Map provenance first.** A temporary xarray Dataset contains a unique integer source-day ID for every input label, even when data are NaN. `convert_calendar(align_on="date"|"year", use_cftime=True)` maps that coordinate. The result is joined to full target years. The complement of retained donor IDs gives the source-only drops. This avoids incorrectly calling missing observations new days, or accidentally truncating December 31.
4. **Apply data and policy.** Look up original series values from the same IDs. An unmatched date can receive linear state interpolation only between finite neighboring mapped dates in one target year. The ledger records both source anchors; the gap may remain unfilled. No random mapping or implied mass conservation.
5. **Compare.** Descriptive summaries share identical arithmetic over source and targets, with grid and finite-day denominators side by side. Maxima are unweighted, with first finite peak on ties. Synthetic finite baselines, missing observations and an isolated pulse expose different failure modes.
6. **Commit evidence.** Stage into a new directory next to the destination; promote only after hashing and verification. Replay checks the source SHA, exact science-stack versions and expected artifact hashes before committing output. Dates and timestamps from the wall clock are not dependencies. SHA-256 detects change against a trusted manifest; it does not authenticate an author.

## Local studio and data handling

The server is single-operator, loopback only, with fixed assets and artifact names. It does not serve arbitrary paths, use a CDN, share input data with GitHub or persist uploaded climate files beyond the local temporary workspace during normal shutdown. Do not expose it through a tunnel or shared reverse proxy. Its current run is transient; download evidence before stopping it. The public Pages site serves **only** static material.

## What is not modeled

Grid geometry, ensembles as dimensions, spatial averaging, leap seconds, subdaily timestamps, offset-day conventions, CF time bounds, pre-reform calendars, random gap placement, interval-overlap redistribution and variable-specific domain modeling are outside v0.1. Prepare an explicit one-dimensional daily series externally and keep a separate preprocessing record. DJF is a within-year descriptive bin, not a winter-year convention. This is an audit, not data harmonization approval.
