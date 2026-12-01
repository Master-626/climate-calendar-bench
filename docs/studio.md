# Review studio field guide

Start `calendar-bench studio` and open the printed loopback URL. This is a local application: no account, telemetry, external fonts or hosted data processing. The public project homepage is a guide with a real recording, not a place to upload datasets.

## From a file to an evidence set

1. A freshly computed synthetic 360-day example opens on the day plates. Choose **Configure run** to load one of the other two sample calendars or upload a local classic NetCDF3 file. An uploaded file never gets automatic variable roles. Select **State**, **Daily amount**, or leave a variable out. An amount is already integrated over a day; do not mark a rate as an amount.
2. Choose the target calendar. Leave structural gaps missing, or interpolate bracketed gaps for state variables only. **Run both mappings** recomputes both alignments. A failed import or failed run reports a reason and retains the last successful review; a changed draft is not a changed result.
3. On **Day plates**, pick a variable and year. Each 12-by-31 plate is a target calendar, not an intensity plot. Select a cell to see the source and target dates and value. The two lettered panels have independent tab stops: use the arrow keys to move between dates. The ledger provides the same data as a filterable text table. Counts beneath each plate refer only to the selected variable and year.
4. **Trace in ledger** opens the exact target date. Clear the strategy filter and search `2000-02-30` with `pr` selected in the 360-day example: one row records deletion, the other maps the 101 mm pulse to March 1. Search applies to both source and target dates; blank dates mean there is no counterpart. Interpolated rows have no direct source date, but name both measured endpoints.
5. In **Statistics**, compare a source baseline with both outputs. Select ANN, DJF, MAM, JJA or SON. DJF means January, February and December *of that nominal year*, not a cross-year winter. Totals apply only to amounts and sum valid days. A blank statistic is not zero. Maximum ties report the earliest date.
6. In **Export files**, download the NetCDF pair, ledger and statistics CSVs, methods attachment, frozen JSON and manifest. Keep the input to replay. Command-line users can run `calendar-bench verify BUNDLE` after saving all seven files under their original names. See the main README for the replay command.

## Limits and privacy

The studio accepts classic NetCDF3 CDF-1 / CDF-2 inputs up to 12 MiB, with up to 32 eligible variables, 30,000 source days and 30,000 selected variable-days per run. The scientific scope is narrower than NetCDF: complete contiguous years from 1583 onward, explicit daily midnight CF time, one-dimensional series, supported calendars and explicit roles. For local NetCDF4/HDF5 or larger files, use the CLI within the same scientific scope.

The server binds only to IPv4 loopback and checks Host, Origin and an application-specific request header. No filename from an upload is used as a filesystem path. Each browser tab has a private local workspace; loading another tab does not overwrite its run. Up to eight recent tabs are retained during a server process. Download files **before** closing the server, restarting, reloading the tab, or cycling through more than eight tabs. Clean server shutdown removes session data. Only use your own trusted NetCDF files.

## Reproduce the screenshots and recording

From a versioned source checkout with the project's dependencies installed:

```sh
python -m pip install playwright==1.55.0 imageio-ffmpeg==0.6.0
python -m playwright install chromium
python scripts/ui_acceptance.py
python scripts/ui_acceptance.py --media docs/media
```

On a Linux CI host, use `python -m playwright install --with-deps chromium`. To run a compatible installed Chromium browser instead, set `CALBENCH_BROWSER_EXECUTABLE` to its executable. Recording requires Playwright's ffmpeg browser payload. The script starts its own loopback service, downloads and verifies all seven real output files, tests upload recovery, and checks both tab isolation and narrow-screen layout. Media mode records actual browser interaction with the synthetic example, encodes and decodes the silent H.264 MP4, takes browser screenshots and renders the cover from its editable HTML and the real overview screenshot. Video timing, fonts and encoded bytes can differ between captures; this is separate from deterministic scientific artifact replay.
