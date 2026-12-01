# Calendar conversion · methods attachment

Input SHA-256: `f69fa91ba4504f3b4dabee85e75017afa40daf3c0bc82a7728d0879065ca7376`. Calendar: **360_day → proleptic_gregorian**. Complete daily years: 1999–2000.

## Decisions

Both alternatives were computed from the same original file, not from each other. xarray.Dataset.convert_calendar was applied to day identifiers. Date alignment preserves month/day where possible; year alignment uses relative position when a 360_day axis is involved. Without a 360_day axis xarray ignores align_on, so the two maps can coincide. Each result uses a complete target-year grid, including unmapped December endpoints.

Roles: `pr` = amount, `tas` = state. An amount is a per-day amount, not a rate. No rate conversion, redistribution or mass conservation is implied.

Structural state-gap policy: **leave**. Leave keeps new dates missing. Linear uses finite bracketing mapped observations in the same target year. Source missing values, unbracketed edges and amounts are never interpolated. See the per-variable ledger for actual decisions.

## Annual comparison (finite observations only)

|Variable|Role|Map|Year|Valid / grid|Mean|Amount sum|Maximum|First peak date|
|---|---|---|---:|---:|---:|---:|---:|---|
|pr|amount|source|1999|359 / 360|1.0|359.0|1.0|1999-01-01|
|pr|amount|source|2000|360 / 360|1.2777777777777777|460.0|101.0|2000-02-30|
|tas|state|source|1999|359 / 360|280.0|—|280.0|1999-01-01|
|tas|state|source|2000|360 / 360|280.0|—|280.0|2000-01-01|
|pr|amount|date|1999|357 / 365|1.0|357.0|1.0|1999-01-01|
|pr|amount|date|2000|359 / 366|1.0|359.0|1.0|2000-01-01|
|tas|state|date|1999|357 / 365|280.0|—|280.0|1999-01-01|
|tas|state|date|2000|359 / 366|280.0|—|280.0|2000-01-01|
|pr|amount|year|1999|359 / 365|1.0|359.0|1.0|1999-01-01|
|pr|amount|year|2000|360 / 366|1.2777777777777777|460.0|101.0|2000-03-01|
|tas|state|year|1999|359 / 365|280.0|—|280.0|1999-01-01|
|tas|state|year|2000|360 / 366|280.0|—|280.0|2000-01-01|

The amount sum is a partial sum if coverage is incomplete, not an imputed annual total. Blank statistics mean unavailable or inapplicable. Tied maxima use the earliest finite date; dates are expressed in each row's calendar. Units are those of the selected input variable.

The accompanying stats.csv includes ANN and DJF/MAM/JJA/SON for source, date and year. DJF groups January, February and December of the *same labeled year*, not December of the prior year. The denominator for a mean is valid_days, not days. No area weights or cross-model aggregation.

## Evidence and replay

ledger.csv contains source-only dropped rows and complete target-day rows for each variable and strategy. Empty date/value cells are intentional. date.nc and year.nc encode target CF time. frozen.json binds input bytes, selected decisions, software versions and evidence hashes. manifest.json checks the whole bundle (excluding itself); it is not a signature.

`calendar-bench replay --input ORIGINAL.nc --frozen frozen.json --out NEW_DIRECTORY`

## Interpretation

This comparison does not select a scientifically correct policy. Inspect changes near events, missing observations and seasonal boundaries before choosing. [xarray conversion reference](https://docs.xarray.dev/en/stable/generated/xarray.Dataset.convert_calendar.html) · [xclim discussion #841](https://github.com/Ouranosinc/xclim/issues/841).
