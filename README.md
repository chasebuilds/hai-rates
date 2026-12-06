# hai-rates

[![ci](https://github.com/chasebuilds/hai-rates/actions/workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/hai-rates/actions) ![python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![license MIT](https://img.shields.io/badge/license-MIT-green)

A surveillance math tool for infection prevention analysts, modeled on NHSN-style surveillance
definitions. Feed it monthly denominators per unit (patient days, central line days, urinary
catheter days, ventilator days, unit type), an event list (CLABSI, CAUTI, VAE, C. diff and MRSA
bacteremia, with a present-on-admission flag, an attribution unit and a patient key), and
optionally a table of predicted rates per unit. It reports rates per 1,000 device days and per
10,000 patient days with exact or mid-p Poisson intervals, device utilization ratios, the
standardized infection ratio (SIR, observed over predicted) with its interval, unit and hospital
roll-ups, month and quarter trends, and u-charts and g-charts with the usual special-cause
rules. It also flags records that look wrong so you can review them before you trust a number.

**Who it's for:** infection prevention and hospital epidemiology analysts who need to turn unit denominators and an event list into rates, SIRs and control charts, and to see which records to check first.

**All data in this repository is synthetic.** The demo files come from a seeded generator in the
repo. They describe no real patient, hospital, unit or date of care, and no protected health
information (PHI) is used, stored or needed. Units have invented names such as "MICU" and "3W",
patient keys are placeholders such as "P000123", and the predicted rates are illustrative, not
NHSN baselines. Do not put real patient data into the demo folders, an issue or a pull request.

![Overview of the HAI rates report, light theme](docs/overview-light.png)

![u-charts for CLABSI, CAUTI and VAE, dark theme](docs/control-dark.png)

[Live example report](https://chasebuilds.github.io/hai-rates/example-report.html) (the committed demo, rendered from synthetic data).

## What it answers

Numbers below are from the committed synthetic demo.

- What is the hospital CLABSI rate? 1.38 per 1,000 central line days (43 events over 31,146 line days, exact 95% interval 1.00 to 1.86).
- Is the CLABSI count above what was predicted? Yes: the hospital SIR is 1.93 (29 observed, 15.04 predicted, interval 1.29 to 2.77), and the MICU SIR is 3.15 (19 observed, 6.03 predicted).
- Did anything leave the control limits? The hospital CLABSI u-chart is above its upper limit in 2026-08, 2026-09 and 2026-10 (4.07, 4.98 and 4.07 per 1,000 line days against limits near 3.3), a cluster the generator plants on purpose.
- Which units rely most on devices? The MICU has a central line utilization ratio of 0.610 (the hospital as a whole is 0.224) and a urinary catheter ratio of 0.722.
- Which SIRs should not be read? Six unit rows have a predicted count under 1 and are marked "do not interpret" (for example REHAB CLABSI at 0.17 predicted).
- Which records need review first? 244 events were read, 200 counted, 19 were present on admission and 25 were left out; 45 flags (26 error, 19 warning) cover every rule.

- Stdlib only at runtime (Python 3.11+). No numpy, no pandas, no scipy: the gamma and
  chi-square quantiles behind the intervals are written here and tested against published values.
- Outputs: text, JSON, CSV, and a self-contained HTML report with inline SVG control charts (no
  CDN, no external assets, no chart library).
- Rules are labelled `HR001` to `HR012` so a flag can be cited, filtered and tracked.
- Modeled on NHSN-style surveillance definitions. It is not an official implementation, and the
  predicted values in the demo are illustrative, not NHSN baselines.
- Related: [readmit-lab](https://github.com/chasebuilds/readmit-lab), a hospital readmissions
  analyzer, [bed-census](https://github.com/chasebuilds/bed-census), an inpatient census
  analyzer, and [denial-lab](https://github.com/chasebuilds/denial-lab), a claim denial analyzer,
  all built the same way.

## Quickstart

```sh
git clone https://github.com/chasebuilds/hai-rates
cd hai-rates
python -m pip install .

hai-rates demo demo-data                        # writes synthetic inputs + every report
hai-rates report demo-data                      # text report to stdout
hai-rates report demo-data --format html -o report.html
hai-rates report demo-data --format json -o report.json
hai-rates rates demo-data --by quarter          # rates as CSV (unit, type, month, quarter, ...)
hai-rates sir demo-data                         # SIR with intervals as CSV
hai-rates spc demo-data --chart u               # control chart points and signals as CSV
hai-rates flags demo-data --rule HR005          # data-quality flags, one rule
hai-rates events demo-data -o events_out.csv    # one row per event with its status
```

`--as-of YYYY-MM-DD` sets the date after which an event counts as future (default: `as_of` in
the policy file, else today). `--policy PATH` and `--predicted PATH` point at other files.
`--method exact|mid-p`, `--confidence`, `--repeat-window`, `--baseline-start`, `--baseline-end`
and `--count-poa` override the policy for one run. Exit code 2 means bad input, and the message
names the file and line.

The committed demo lives in [examples/demo](examples/demo) (inputs) and
[examples/demo/out](examples/demo/out) (every report). The HTML report is
[docs/example-report.html](docs/example-report.html).

## Input

One folder per dataset.

| File | Columns | Notes |
|---|---|---|
| `denominators.csv` | `unit, month, unit_type, patient_days, central_line_days, urinary_catheter_days, ventilator_days` | Required. `unit`, `month` and `patient_days` must exist as columns; one row per unit and month. A blank device column counts as 0 days. |
| `events.csv` | `event_id, unit, date, event_type, poa, attribution_unit, patient_key, admit_date` | Required. `event_id`, `unit`, `date` and `event_type` must exist as columns. |
| `predicted.csv` | `unit, event_type, predicted_rate` | Optional. Predicted events per 1,000 device days (CLABSI, CAUTI, VAE) or per 10,000 patient days (C. diff, MRSA). Enables the SIR. |
| `policy.toml` | see below | Optional; defaults shown below. |

Months are `YYYY-MM` and dates are `YYYY-MM-DD`. Header matching ignores case and punctuation,
and common names are accepted (`ward`, `pt_days`, `foley_days`, `hai_type`, ...). Event types
are read from `CLABSI`, `CAUTI`, `VAE`, `C. diff` (also `CDI`, `CDIFF`) and `MRSA` or `MRSA
bacteremia`. `poa` is `Y` or `N` (blank is no). When `attribution_unit` is given, the event
counts toward that unit, not the reporting unit.

A bad value in a row never stops the run: it becomes a flag and the row is left out. Only a
missing file, a missing required column, a blank `unit` or `event_id`, or a bad policy file raises
an error.

## Policy file

```toml
org_name = "Synthetic Community Hospital (fictional)"
as_of = 2026-12-01             # events after this date are left out (HR008)

[events]
repeat_window_days = 14        # same patient and type inside this window is one infection (HR005)
poa_days = 2                   # hospital-onset needs at least this many days after admission
count_poa = false              # present-on-admission events stay out of the numerators

[spc]
baseline_start = "2024-11"     # control limits come from these months
baseline_end = "2025-10"
run_length = 8                 # points in a row on one side of the center line
trend_length = 6               # points rising or falling in a row
limit_sigma = 3.0
warn_sigma = 2.0
g_min_events = 6               # fewest baseline events for a g-chart
u_min_events = 10              # fewest baseline events for a u-chart

[sir]
confidence = 0.95
method = "exact"               # or "mid-p"
min_predicted = 1.0            # under this predicted count, do not interpret the SIR
start = "2025-11"
end = "2026-10"
```

Unknown keys are errors, so a typo does not silently do nothing. `[events]` sets the repeat
infection window, the present-on-admission window and whether to count POA events. `[spc]` sets
the baseline months that fix the control limits (default: the first 12 months in the data) and
the rule thresholds. `[sir]` sets the interval method and confidence, the smallest predicted
count worth interpreting and the months the SIR covers.

## How the measures are built

1. **Counting events.** An event counts when it has a readable date on or before the as-of date,
   a unit and month with a usable denominator row, an id not seen before, and is not a repeat of
   the same patient and type inside the repeat window (default 14 days, measured from the last
   counted event). Present-on-admission events (`poa` = Y) stay out of the numerators.
2. **Rates.** CLABSI, CAUTI and VAE are events per 1,000 days of the matching device (central
   line, urinary catheter, ventilator). C. diff and MRSA bacteremia are events per 10,000 patient
   days. Every rate is also shown per 10,000 patient days. A unit, type or hospital roll-up sums
   events and days first, then divides.
3. **Intervals.** The exact (Garwood) interval for a count x uses chi-square quantiles: the lower
   bound is chi-square(0.025, 2x) / 2 and the upper bound is chi-square(0.975, 2x + 2) / 2. The
   mid-p option counts half the probability of the observed value in each tail, so it is narrower.
   Both are divided by the exposure to give a rate interval.
4. **Device utilization ratio.** Device days divided by patient days, per unit and for the
   hospital.
5. **SIR.** Observed events divided by predicted events. Predicted events for a unit and type are
   the predicted rate times that unit's exposure days in the SIR window, divided by the rate
   scale. The interval is the interval for the observed count divided by the predicted count; it
   signals "above 1" when its lower bound is over 1 and "below 1" when its upper bound is under
   1. When the predicted count is under the minimum (default 1) the row is marked "do not
   interpret" and flagged HR010. The hospital row pools observed and predicted over all units.
6. **u-chart.** Rates per month with a center line from the baseline (baseline events over
   baseline exposure) and limits at plus and minus 3 sigma, where sigma is the square root of the
   center rate over that month's exposure. Limits are computed per point because exposure changes
   from month to month, and the lower limit is never below 0. A u-chart is built only when the
   baseline holds at least 10 events; rarer events belong on a g-chart.
7. **g-chart.** For rare events: the number of event-free days between consecutive events. The
   center line is the mean baseline gap. Gaps are skewed, so the upper limit is the geometric
   probability limit matching a 3 sigma tail, not the mean plus 3 sigma. A g-chart is built only
   when the baseline holds at least 6 events. Runs are counted against the median gap.
8. **Special-cause rules.** R1: a point outside the limits. R2: 8 points in a row on one side of
   the center line (a point on the line breaks the run). R3: 6 points in a row each rising (or
   each falling). R4: 2 of 3 points in a row beyond 2 sigma on the same side. A signal on a
   u-chart above the center is adverse; on a g-chart a short gap is adverse. Only signals after
   the baseline months are reported as new.
9. **Trends.** Hospital rates per month and per quarter, and per-unit rates per period
   (`rates --by unit-month` or `unit-quarter`).

## Flags

| Rule | Flag | Severity | Row left out? |
|---|---|---|---|
| HR001 | Event has no matching unit and month denominator | error | yes |
| HR002 | Device days exceed patient days | error | no |
| HR003 | Device event in a month with 0 device days | error | yes |
| HR004 | Duplicate event id | warning | yes |
| HR005 | Repeat infection inside the repeat window | warning | yes |
| HR006 | Event in the POA window counted as hospital-onset | warning | no |
| HR007 | Event date missing or unreadable | error | yes |
| HR008 | Event date after the as-of date | error | yes |
| HR009 | Denominator negative or not a number | error | yes |
| HR010 | SIR predicted count under the minimum, do not interpret | warning | no |
| HR011 | Value could not be read | error | yes |
| HR012 | Duplicate unit and month denominator row | warning | yes |

A flag says "review this". It does not say the data is wrong. Each flag has an id such as
`HR005-002`, the source file and line, the event id or unit and month, and a message. A row left
out of the analysis is an event with no denominator (HR001), a device event with no device days
(HR003), a duplicate id (HR004), a repeat inside the window (HR005), an event with no usable date
(HR007) or a date after the as-of date (HR008), a value that could not be read (HR011), and a
denominator row with a negative or non-numeric value (HR009) or a second row for the same unit
and month (HR012).

## Hand-worked examples

These are asserted by `tests/test_readme.py`.

**Rate.** 3 CLABSI over 1,500 central line days is 3 / 1,500 x 1,000 = **2.00** per 1,000
central line days.

**Device utilization.** 400 central line days over 1,000 patient days is a ratio of **0.40**.

**SIR.** 5 observed events against a predicted rate of 2.5 per 1,000 over 1,000 device days
(2.5 predicted events) is an SIR of **2.00**. The exact interval for 5 events is 1.62 to 11.67,
so the SIR interval is **0.65 to 4.67**, which includes 1 and does not signal.

**Zero events.** 0 events in 1,000 device days is a rate of 0, with an exact upper bound of
chi-square(0.975, 2) / 2 = **3.69** events, so 3.69 per 1,000 device days.

**u-chart limit.** 24 events over 12 months of 1,000 device days each give a center rate of
2.00 per 1,000. Sigma for a month with 1,000 device days is the square root of 0.002 / 1,000, so
the upper limit is 2.00 + 3 x 1.414 = **6.24** per 1,000, and a month with 7 events signals.

**g-chart limit.** A mean of 9 event-free days between events gives p = 1 / 10 and an upper
limit of ln(0.00135) / ln(0.9) - 1, about **61.7** days.

**Repeat window.** Two CLABSI for the same patient 13 days apart count once (HR005 flags the
second); 14 days apart both count.

**Demo totals.** The hospital CLABSI rate is **1.38**, the CLABSI SIR **1.93** and the MICU CLABSI
SIR **3.15**. The hospital CLABSI u-chart signals in 2026-08, 2026-09 and 2026-10. 45 flags, with
every rule firing its planted number of times.

## Sample output

`hai-rates report examples/demo` (first lines):

<!-- sample-start -->
```text
hai-rates report: Synthetic Community Hospital (fictional)
As of 2026-12-01. Synthetic data only. Modeled on NHSN-style surveillance definitions, not an official implementation. Predicted values are illustrative, not NHSN baselines. Flags are for review.

Summary
  Period / units                    2024-11 to 2026-10 (24 months), 7 units
  Events read / counted             244 / 200 (19 present on admission, 25 left out)
  Denominator rows used             163 of 170
  Control chart baseline            2024-11 to 2025-10
  Control charts                    17 computed of 68; 2 with a special-cause signal after the baseline
  Flags                             45 (26 error, 19 warning)

Hospital rates (all units)
  Event            Events  Exposure days  Rate        95% CI  Per 10,000 pt days
  CLABSI               43         31,146  1.38  1.00 to 1.86                3.09
  CAUTI                46         40,493  1.14  0.83 to 1.52                3.31
  VAE                  25         12,892  1.94  1.25 to 2.86                1.80
  C. diff              72        139,119  5.18  4.05 to 6.52                5.18
  MRSA bacteremia      14        139,119  1.01  0.55 to 1.69                1.01
```
<!-- sample-end -->

## Development

```sh
python -m pip install -e ".[dev]"
ruff check .
python -m pytest
```

The demo is deterministic (`random.Random(20261251)`); a test regenerates it and compares every
file byte for byte with `examples/` and `docs/example-report.html`. The generator simulates 7
units over 24 months with Poisson event counts, then damages a known number of records on
purpose so every flag rule has something to find. The rest of the data is clean, so the flags a
run reports equal the plan. It also plants one special-cause signal: a CLABSI cluster in the MICU
over the last three months. The seed was chosen so that random noise does not add other signals
after the baseline.

## Honest limits

- **Synthetic data only.** Every unit, event and number here is invented. The generator plants a
  known cluster and known defects, so the demo results show that the pipeline can find them, not
  anything about a real hospital.
- **Modeled on NHSN-style definitions, not NHSN.** It does no case finding: it does not apply
  the surveillance definitions to clinical criteria, device-day eligibility or secondary
  bloodstream infection rules. It counts the events you give it.
- **Predicted values are illustrative.** The demo predicted rates are not NHSN baselines and
  carry no risk adjustment. Bring your own predicted values and check how they were made.
- **Small counts are fragile.** Intervals and control limits on a handful of events are wide.
  Rows with a predicted count under the minimum are marked "do not interpret".
- **Control chart choices are conventions.** The baseline, thresholds and the g-chart limit are
  settings you are expected to review. A signal is a prompt to look, not a finding.
- **Not a reporting or compliance tool.** Nothing here submits data or says a unit meets or
  misses a requirement. Flags are prompts for review.
- **Data you bring is your responsibility.** If you run this on real data, handle it under your
  organization's privacy rules; the tool does not de-identify anything.
- Not affiliated with any health system, the CDC or NHSN.
- Not medical, legal or compliance advice.

## License

MIT. See [LICENSE](LICENSE).
