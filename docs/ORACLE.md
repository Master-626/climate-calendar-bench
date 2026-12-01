# An audit you can do on paper

The acceptance test in [test_oracle.py](../tests/test_oracle.py) acts like a user:
write a CF file, run an audit, read the CSVs and reopen the two NetCDFs. Its
fixture is intentionally **different from the public demo**. It does not call
the product's sample builder, its statistics or mapping helpers, cftime, or
xarray's calendar conversion to produce expected answers. The test writes
raw day offsets with SciPy. Expected dates come from elementary month lengths;
xarray is used to read the actual exported file.

## Two short records, written as rules

Each test file covers all of 1999 and 2000. A 360-day calendar has twelve
30-day months. A noleap February always has 28 days; a proleptic Gregorian
February has 28 in 1999 and 29 in 2000. The records are synthetic, not weather.

* **Daily amount, `pr` (mm):** each day is 2, except the last day of February
  is 42 in 1999 and 62 in 2000. June 15, 1999 is missing, not zero.
* **Daily state, `tas` (test units K):** each day is 8, except January 30
  is 10, February 1 is 18, and April 1 is missing in both years. The
  numbers are chosen for easy arithmetic, not physical realism.

## Recover every expected pairing from a small table

**Date:** match the month and day. Unmatched source dates are dropped;
unmatched target dates have no donor. For example, February 30 of a 360-day
record has no Gregorian target, and Gregorian January 31 no 360-day donor.
For pairs without a 360-day member xarray ignores the alignment option:
both records show a February 29 difference when appropriate, not year-scaling.

**Relative year, with a 360-day member:** multiply a one-based source ordinal
by target-year length / source-year length and round to the nearest integer
(half ties go to even). Keep the first donor when two land on one date. The
table below is a compact independent answer key: cross out the listed
ordinals on the specified side, then pair all remaining dates in order.

| Source → target days | Cross out on | One-based ordinals |
|---|---|---|
| 360 → 365 | target | 37, 109, 183, 255, 329 |
| 360 → 366 | target | 31, 91, 153, 213, 275, 335 |
| 365 → 360 | source | 37, 110, 183, 256, 329 |
| 366 → 360 | source | 31, 92, 153, 214, 275, 336 |

For example, in 360 → 365, ordinal 36 scales to 36.5, which rounds to
36, and 37 scales to 37.513…, which rounds to 38. **Target ordinal 37
(February 6), not ordinal 36, has no source.** For 366 → 360, source 30 and
31 both round to target 30; source 31 has no surviving target. A repeated
maximum is assigned its first valid date.

## Worked example: 360-day amount → Gregorian, leave gaps

| Year | Mapping | Target/baseline days | Valid amounts | Sum (mm) | Earliest maximum |
|---|---|---:|---:|---:|---|
| 1999 | source | 360 | 359 | 758 | Feb 30 (42) |
| 1999 | date | 365 | 357 | 714 | Jan 01 (2) |
| 1999 | year | 365 | 359 | 758 | Mar 02 (42) |
| 2000 | source | 360 | 360 | 780 | Feb 30 (62) |
| 2000 | date | 366 | 359 | 718 | Jan 01 (2) |
| 2000 | year | 366 | 360 | 780 | Mar 01 (62) |

1999 source: 359 valid × 2 + (42 − 2) = 758. By date, February 29 and
30 are both removed, so 357 valid × 2 = 714. By year, ordinal 60
lands on 61 (March 2); the pulse survives. In leap-year 2000 the pulse
also lands on 61, but this is March 1. The 2000 date map loses just
February 30. A total here refers to **valid daily amounts only**; these are
not estimates of missing rainfall, nor evidence that one strategy wins.

**March–May, 2000:** source has 90 valid days × 2 → mean 2. The date
result has 92 target slots, but March 31 and May 31 have no donors:
90 valid, mean 2. The year result has 91 valid and now includes the pulse,
so the mean is (91 × 2 + 60) / 91 = 242/91 ≈ 2.65934 mm per valid day.
For all seasons a mean uses the count of valid mapped values, not the
number of dates printed on the calendar. DJF in this product groups January,
February and December **of the same labeled year**; it is not a continuous
cross-year meteorological winter.

## Which blanks may change?

In the 360 → Gregorian date map, with linear interpolation explicitly
enabled for states:

| Target date | Expected state result | Why |
|---|---|---|
| Jan 31 | 14 | Same-year adjacent donors: (10 + 18) / 2. Record both source dates. |
| Mar 31 | missing | April 1 is a mapped observation with no value; never skip it to borrow April 2. |
| Apr 01 | missing | Missing in input; not a calendar-created date. |
| Dec 31, either year | missing | No extrapolation at the end; no bridge into the next year. |

A daily **amount** remains missing on all such target-only dates, even
when the state policy is linear. Interpolation is a declared choice, not
the default answer for a physical variable.

## Run the check

From an installed checkout with test dependencies:

```console
python -m pytest -q tests/test_oracle.py
```

The matrix checks all nine ordered calendar pairs,
including identities, both strategies, both variables, every source/target
date and output value, all annual and seasonal statistics, and actual output
calendar encodings. Additional cases distinguish a measured zero from an
empty seasonal sum, check linear interpolation, and retry a failed
irregular-axis or unknown-role audit at the same destination.

中文速查：这里用独立构造的两年样本，不调用产品的样本生成器或转换函数来生成期望值。
按日期对齐会删掉 360 天历的 2 月 30 日；按年内位置对齐则可能把同一脉冲移到 3 月。
累计量的缺日不补零；只有用户指定的状态量才可在同年有效邻点之间插值。以上表格给出
有效日数和分母，可逐行对照 `ledger.csv`、`stats.csv` 与导出的 NetCDF。
