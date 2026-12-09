# Project plan

## Goals

| # | Goal | Phase | Output |
|---|---|---|---|
| 1 | Identify what drives sales | 10 | ranked driver list with estimated lift and margin cost for each |
| 2 | Assess impact and seasonality | 11 | seasonality index per category and week, campaign scorecard |
| 3 | Segment customers | 9 | named segments with size, revenue share and profile |
| 4 | Recommend targeted actions | 12 | action and test proposal per segment |
| 5 | Improve forecast accuracy | 13 | benchmark, walk-forward errors, improvement over the benchmark |
| 6 | Forecasting model for planning | 13, 14 | P10/P50/P90 forecasts, scenarios, forecast monitor |

## Phases

| Phase | What | Output |
|---|---|---|
| 0. Set-up | repo, Python environment, DuckDB, dbt project | project that runs |
| 1. Business understanding | goals, KPI definitions, the decision behind each forecast | `docs/brief.md` |
| 2. Data generator | raw source tables from a settings file with a fixed seed | `generator/`, `data/raw/` |
| 3. Load raw | raw files into DuckDB, untouched (bronze) | `raw` schema |
| 4. Quick profiling | keys, nulls, dates, sign rules | `notebooks/01_profiling` |
| 5. dbt staging | one model per source: rename, cast, clean, convert to EUR, tests | `stg_*` |
| 6. EDA | behaviour on staging data, each finding becomes a modelling rule | `notebooks/02_eda_*` |
| 7. dbt intermediate | business rules and grain changes | `int_*` |
| 8. dbt gold | star schema: dimensions with surrogate keys (customer with type-2 history of subscription status), atomic facts, tests | `dim_*`, `fact_*` |
| 9. Customer segmentation (Goal 3) | RFM, K-means + tree, BG/NBD + Gamma-Gamma, second-purchase score, segment profiles | notebooks, segments back in the warehouse |
| 10. Sales drivers (Goal 1) | funnel decomposition, driver regression, gradient boosting with SHAP, paid media response | notebooks |
| 11. Seasonality and campaign impact (Goal 2) | decomposition per category, campaign lift with a bootstrap, pull-forward, incremental margin | notebooks |
| 12. Targeted actions (Goal 4) | action, owner, metric and test design per segment, power analysis, impact vs. effort | `docs/action_proposal.md` |
| 13. Forecasting (Goals 5-6) | walk-forward evaluation, a small model set, a simple ensemble, intervals, scenarios | `forecasting/`, `fact_forecast` |
| 14. Dashboard | Plotly Dash on the star schema, forecast monitor and scenarios | `dashboard/` |
| 15. Portfolio | README, architecture diagram, decision log, lessons | public repo |

## KPI definitions (phase 1)

Fixed once in `docs/brief.md` and used everywhere. All amounts in EUR, converted with the monthly rate.

| KPI | Definition |
|---|---|
| Gross sales | sale lines before discount, minus cancellations |
| Net sales (booking date) | sales minus discounts minus cancellations booked on the order date, minus returns booked on the return date. Every past day is complete, so this is the forecast target |
| Net revenue (order view) | per order: value paid minus that order's returns. Complete only for orders older than about 30 days (return lag), used for customer analysis |
| Margin | net revenue minus unit cost of kept items |
| Margin rate | margin / original-price value of the kept items (list price before discount). The base stays the same with or without a discount, so the rate shows directly how much margin a discount gives away |
| Orders | distinct orders with at least one kept or returned sale line |
| AOV | net revenue / orders |
| Conversion rate | sessions with an order / sessions |
| Add-to-cart rate | sessions with `added_to_cart` / sessions |
| Repeat rate | share of buyers with a purchase on a second day |
| CAC | paid media spend / new buyers |
| ROAS | revenue attributed to a channel / channel spend |

## Sales drivers (phase 10)

- **Funnel decomposition:** net revenue = sessions × add-to-cart rate × cart conversion × AOV, per market and month. When revenue moves, show which part moved.
- **Driver regression:** daily sales per market on paid media by channel (with carry-over), discount depth, campaign flags, email sends, with trend, weekday and yearly controls. Coefficients with confidence intervals, not only a model score.
- **Gradient boosting with SHAP:** finds non-linear effects, such as discounts that stop working beyond about 30%.
- **Causality warning:** spend follows demand, so the spend effect from observational data is biased upward. The spend effect is reported as an upper bound, with this bias stated.
- **Output:** a ranked driver list, for example "a 10% deeper discount in category X lifts units by Y% but costs Z in margin".

## Seasonality and campaign impact (phase 11)

- **Decomposition:** STL per category into trend, weekly and yearly patterns. Holidays and campaigns are handled separately.
- **Campaign lift:** against a baseline of comparable normal days, per campaign family, with a bootstrap interval. Families include winter sale, summer sale, clearance, Black Friday, free shipping, gifting deadline, Valentine's Day and back to school. Each campaign has its own discount depth, so the price effect and the campaign (attention) effect are estimated separately.
- **Pull-forward:** lift is measured net of the dip in the days after the campaign.
- **Scorecard:** incremental revenue and incremental margin per family, not gross sales.
- **Limitation:** two years of data give one yearly cycle to learn from before 2025, so yearly patterns are less certain than weekly ones.

## Targeted actions (phase 12)

A proposal, not a run experiment. For each segment from phase 9:

| Column | Content |
|---|---|
| Segment | name, size, revenue share |
| Action | for example a win-back flow timed to the usual purchase gap, a second-order incentive, early access without discount |
| Owner | team that runs it |
| Success metric | for example 90-day repeat rate, reactivation rate, margin per order |
| Test design | randomised holdout, group sizes from a power analysis for the smallest lift worth detecting, duration |
| Priority | expected impact (using the driver results from phase 10) vs. effort |

## Forecasting design (phase 13)

The forecast follows the decision it supports:

| Target | Level | Horizon | Decision |
|---|---|---|---|
| Orders and net sales (booking date) | per market, per day | 7 days | staff and dispatch, short-term cash |
| Units | per category × market, per week | 4 weeks | stock replenishment |
| Net sales (optional) | per market, per month | 3 months | budget |

- **Net sales target:** booked by date, so returns count on the day they are booked. Recent days are complete at forecast time. Returns follow sales by about 2-6 weeks, so lagged sales are a feature for the returns part.
- **Units target:** sold units minus cancellations (demand at order time), not net of returns.
- **Sparse markets:** Poland and Ireland are too small for a stable per-category weekly series, so they are pooled as "other markets" at the category level. The category forecasts are reconciled so they add up to the market totals.
- **Models:** seasonal naive (benchmark), SARIMAX with campaign and holiday flags (per series), LightGBM (global, tuned), and a simple average of SARIMAX and LightGBM.
- **Global models:** one model for all markets (and all category × market series for units), with market and category as features. Ireland's short history benefits most from this.
- **Tree models cannot extrapolate:** targets are modelled relative to a recent level (for example a ratio to the last 4 weeks), with lag and rolling features.
- **Features known at forecast time only:** the planned campaign calendar, holidays, and planned paid media spend. Spend is treated as planned in advance, so actual spend in the horizon stands in for the plan (documented in the decision log). Sessions and add-to-cart rates enter only as lags.
- **Intervals:** P10, P50 and P90. SARIMAX gives them directly, LightGBM through quantile models, and the ensemble from the empirical errors of the 8 weeks before each forecast date.
- **Tuning:** time-series cross-validation on the early period only (2024 to March 2025), then settings frozen, re-tuned at most once a quarter.
- **Evaluation:** walk-forward. At every weekly forecast date from April to December 2025: refit on all data up to that date, forecast the horizon, record the errors, move one week on. Ensemble weights, if any, are chosen on the 8 weeks before each date.
- **Metrics:** MASE against seasonal naive, WAPE, bias, P10-P90 coverage (target 80%). Reported overall, by month, by market and for campaign weeks.
- **Events:** Black Friday, seen only once in training, is also tested with an uplift factor from the previous year.

### Scenarios

Run on the LightGBM model by changing the planned inputs:

| Scenario | Change | Question |
|---|---|---|
| +20% paid media | spend per channel × 1.2 | how many extra orders and how much margin? |
| No promotion | remove a planned campaign | what does the campaign really add after pull-forward? |
| Deeper discount | campaign discount depth +10 points | volume gained vs. margin lost |

The "+20% paid media" result is an upper bound, because a model trained on demand-following spend will overstate it.

## Dashboard (phase 14)

| Page | Content |
|---|---|
| Sales overview | KPIs by market, category and month, funnel |
| Customers | segments, RFM, CLV |
| Campaigns | scorecard with incremental revenue and margin |
| Forecast monitor | forecast vs. actuals replayed week by week from the walk-forward run, error alerts when WAPE crosses a threshold |
| Scenarios | the scenario table with P10/P50/P90 |

## Out of scope

Marketplaces and partner accounts, stock and stock-outs, shipping fees, site speed, product reviews, running experiments, SKU-level forecasting, Prophet.
