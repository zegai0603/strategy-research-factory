# Existing-data ML pilot — 2 October 2026

Root trading-edge research: **IN PROGRESS — no qualified strategy found**.
The authorized existing-data pilot ran and was reproduced. Neither selected
family shows useful predictive or economic value in this development sample.
This result stops expansion of this configuration; it does not disprove candle
ML, all stock universes, other horizons or long-term intraday opportunities.

The [pre-result registration](protocols/cross-asset-march-pilot-20261002.md)
changes the order of work: test the available data before acquiring the whole
year. It preserves the original model grid, amended five-minute features,
historical universe, execution rules and reserved holdout. It does not turn
March selection data into the original April test.

## Actual experiment

- Train on **2,847 January–February 2025 decisions / 39 sessions**; evaluate on
  **1,533 March decisions / 21 sessions**. All scheduled observations qualify;
  all delayed SPY labels are observed. March is validation/development only.
- **474 fixed historical stock inputs plus SPY's own lagged return**. The 29
  excluded first-cohort inputs remain excluded by availability, not profitability.
  The separate second cohort's different list was not substituted.
- Four fixed settings: elastic net alpha 0.01/0.1, forest depth 3/6. Five actual
  fits include the own-SPY regression. Preprocessing and target standardization
  use training data only. No refitting, feature selection, new threshold or RL.
- Trade **SPY only**, with the existing $100,000 account / 20% target engine,
  modeled round-trip no-trade hurdle and all four execution scenarios. This
  experiment tests a cross-stock predictor of SPY, not every stock's own strategy.

## Predictive result

Zero-forecast MSE is **1.3208429031749201e-6** in squared return units. Every
learner, including own-SPY, is worse. Small differences are descriptive, not
statistically confirmed underperformance from one validation month.

| Setting | March RMSE (bps) | MSE worse than zero forecast | Selected by March MSE |
|---|---:|---:|---|
| Elastic net alpha 0.01 | 11.8519 | 6.3465% | No |
| Elastic net alpha 0.1 | 11.5006 | 0.1357% | Yes |
| Forest depth 3 | 11.4966 | 0.0669% | Yes |
| Forest depth 6 | 11.4978 | 0.0871% | No |
| Own-SPY regression | 11.4944 | 0.0286% | Control |
| Zero forecast | 11.4928 | 0% | Benchmark |

The selected elastic net and depth-3 forest also fail to beat own-SPY MSE.
Their forecasts cross the original modeled round-trip hurdle at **zero** March
decisions. Elastic net alpha 0.01 crosses at 199 decisions; depth 6 crosses once.
The hurdle is 3.7353–11.1605 bps (median 3.7545). This is not just a fees problem:
the additional stock inputs do not improve prediction against the simple controls.

## Modeled trading result

Each account starts independently at $100,000. “Orders” counts fills, not complete
round trips. Identical directions feed every scenario; the delay does not select
or retrain forecasts. Missing data is not being silently converted into cash.

| Setting | Base net P&L | Double costs/borrow | Three-minute delay | Half liquidity | Base fills |
|---|---:|---:|---:|---:|---:|
| Elastic net alpha 0.01 | −$2,022.36 | −$3,557.88 | −$1,720.51 | −$2,022.36 | 360 |
| Elastic net alpha 0.1 | $0.00 | $0.00 | $0.00 | $0.00 | 0 |
| Forest depth 3 | $0.00 | $0.00 | $0.00 | $0.00 | 0 |
| Forest depth 6 | +$14.64 | +$3.33 | +$36.51 | +$14.64 | 2 |
| Own-SPY regression | $0.00 | $0.00 | $0.00 | $0.00 | 0 |
| Cash | $0.00 | $0.00 | $0.00 | $0.00 | 0 |

Alpha 0.01 trades on all 21 days, with four positive days, 2.1071% maximum
drawdown and 70.1539x turnover. Its base costs are $915.42 impact and $478.13 fees;
same-fill reference-price cashflows are already **−$628.82** before those costs.
That attribution is not a separate frictionless resimulation.

Depth 6's $14.64 comes from **one round trip on one day**, not a repeatable pattern.
Selecting it for its profit would override the frozen MSE rule. It does not beat
either predictive control; its positive-day concentration is 100%. The 21-day
five-session block-bootstrap diagnostic has raw p=0.2692 and corrected p=1.0.
Both selected families remain cash and fail the predeclared pilot triage conditions.
No April download or economic advancement follows from this result.

## Verification

Ponytail kept this as a local research adapter reusing existing parsers, raw-chain
replay, calendars, liquidity routing, fees, simulator and bootstrap. No production
ML platform, new package, order connection or duplicate price cache was built.
The data-validation workflow independently checked calculations and kept
selection-data diagnostics separate from economic qualification.

- Bound **2,409 input/code hashes**, replayed completed raw page chains and
  all **503** original training masks; no incomplete annual chain was credited.
- Independently recomputed six MSEs, all 4,380 own-SPY features, all 1,533 March
  labels and all five training-only preprocessing fits from saved inputs.
- Fixed raw-price samples checked 8,760 AAPL/BRK.B feature values plus all four
  AAPL/AIZ/AZO/BRK.B training masks. AIZ/AZO remain coverage exclusions; this is a
  sample-level value check, not an independent audit of every constituent value.
- Independently reconciled **1,448 fills and 196,560 account-minutes** across all
  24 scenario accounts, including fees, borrow, capacity and flat-at-close checks.
- Fresh replay reproduced **2,080,500 feature values**, all five fits / 7,665
  forecasts and every direction, order, daily result and scenario metric exactly.
  The replay references the one feature cache rather than storing another copy.
- **82 repository tests plus five new offline checks** passed; repository/pilot
  lint, formatting, Python compilation and Git whitespace checks passed.
- Earlier files and all 24 prior history entries are preserved. Eight conservative
  comparison slots raise the floor from 223 to **231**; replay is not new discovery.

Artifacts are local, git-ignored under `data/ml-pilot-20261002/`: `pilot.py`,
`test_pilot.py`, `registration.json`, `checks.py`, `reproduce.py`, `run/` and
`reproduction/`. About **18.5 MiB** was added, below the 32-MiB pilot ceiling.
No new market-data GET, purchase, credential read, account access or 2026 price
read occurred. Existing pandas/NumPy deprecation warnings were non-fatal; no
dependency upgrade or warning suppression was used to make the result pass.

From the project root, reproduce into a fresh result directory:

```sh
.venv/bin/python -m unittest discover -s data/ml-pilot-20261002 -p 'test_pilot.py' -v
.venv/bin/python data/ml-pilot-20261002/pilot.py run --out data/ml-pilot-replay-new
.venv/bin/python data/ml-pilot-20261002/checks.py --directory data/ml-pilot-replay-new
```

The source binding rejects modified inputs or training code; a new hypothesis
needs a separate registration, not edits to this result. Normal replay writes its
one feature cache in the fresh directory; the already-completed verification
replay avoided that extra duplicate.

| Artifact | SHA-256 |
|---|---|
| registration.json | `984f3fca87fc4c7901b41eacb27ff7ac631b4bbc821187b44b10ae5ac97907f4` |
| run/result.json | `b77d329f046970246c8c619ca611168cc1adf74516951b912df15e422007631e` |
| run/checks.json | `6418ca30ae0d375e71c6ffaf56ed712237ea1737e6ddbe938a861049227675f6` |

## Limitations and decision

**Share with caveats:** the bounded computations are reproducible, but March is
hyperparameter-selection data. Neither chronological separation from training nor
an exact replay makes it independent confirmation. One month cannot establish
long-term profitability, regime robustness, nine test months or three quarters.
The bootstrap is descriptive here, not valid post-selection confirmation.

Historical quotes at actual fills, original feed arrival/revisions, source-condition
cleaning, impact and borrow remain unverified. Asynchronous/stale native stock
endpoints and mixed retrieval vintages can create artificial lead–lag relationships.
The old stock-VWAP discrepancy remains unresolved and unused; SPY's exception-free
VWAP and raw basis are preserved. Modeled fees are not verified broker tariffs.

The method is the previously researched adaptation, not a new paper replication.
Learner settings were checked against the official
[elastic-net documentation](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.ElasticNet.html)
and [forest documentation](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.RandomForestRegressor.html).

**Decision:** preserve and park this exact pilot configuration. Do not add
parameters or download the remaining year to rescue it. A future price-only idea
should identify a different economic mechanism and a bounded existing-data test;
this task did not register or test such a replacement. The larger edge search
remains **IN PROGRESS**.
