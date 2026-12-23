# Project plan

This is the overall plan to complete the project: the goals, the phases, the candidate methods and how results are evaluated. It does **not** fix decisions that depend on how the data behaves. Those are taken during the project, from the findings of the data understanding phases, and written down in the "Findings" section of the notebook where they were made.

## Goals

| # | Goal | Phase | Output |
|---|---|---|---|
| 1 | Know our customers | 9 | named segments with size, revenue share, profile and CLV |
| 2 | Find what moves sales | 10 | ranked driver list with estimated lift and margin cost for each |
| 3 | Measure seasons and campaigns | 11 | seasonality index per category and week, campaign scorecard |
| 4 | Turn segments into actions | 12 | action and test proposal per segment |
| 5 | Forecast demand for planning | 13, 14 | benchmark, walk-forward errors, P10/P50/P90 forecasts, scenarios, forecast monitor |

The business question, team and decision behind each goal are in `docs/brief.md`, section 2.

## How we work: CRISP-DM

The project follows CRISP-DM (Cross-Industry Standard Process for Data Mining). Its six stages map to the phases below.

| CRISP-DM stage | Phases | Question |
|---|---|---|
| 1. Business understanding | 1 | What does the business need to decide, and how do we measure success? |
| 2. Data understanding | 2, 3, 4, 6 | What data do we have, is it correct (profiling), and how does the shop behave (EDA)? |
| 3. Data preparation | 5, 7, 8 | How do we turn the raw tables into clean, tested tables for the analysis? |
| 4. Modelling | 9 to 13 | Which method answers each business question best? |
| 5. Evaluation | in 9 to 13 | Do the results meet the success criteria of `docs/brief.md`, section 6? |
| 6. Deployment | 14, 15 | How do the teams use the results (dashboard), and how is the work shared (portfolio)? |

CRISP-DM is not a straight line. A finding in EDA can send us back to data preparation (a new rule for the intermediate layer), and a weak model can send us back to EDA (a pattern we missed).

### We treat the data as unknown

In a real project we do not know how the data behaves before we look at it. Here the data comes from a generator, and `docs/generator_design.md` describes its settings. To keep the analysis honest:

- `docs/generator_design.md` plays the role of the **source system documentation**. We use only what such a document would give: the tables, their grain, their columns and their known quirks (sections 1 to 4).
- Its behaviour settings (section 5) and simulation order (section 6) are treated as **unknown**. They are never used to choose a method, a feature or a series, and never used to judge a result.
- Every analysis decision must come from a finding in our own notebooks: profiling (phase 4), EDA (phase 6) or a later analysis.

## Phases

| Phase | What | Output |
|---|---|---|
| 0. Set-up | repo, Python environment, DuckDB, dbt project | project that runs |
| 1. Business understanding | goals, KPI definitions, the decision behind each forecast | `docs/brief.md` |
| 2. Data generator | raw source tables from a settings file with a fixed seed (stands in for the source system) | `generator/`, `data/raw/` |
| 3. Load raw | raw files into DuckDB, untouched (bronze) | `raw` schema |
| 4. Profiling | keys, nulls, types, dates, sign rules: is the data correct? | `notebooks/01_profiling` |
| 5. dbt staging | one model per source: rename, cast, clean, convert to EUR, tests | `stg_*` |
| 6. EDA | how the shop behaves. Each section ends with a takeaway: the finding and what we do with it | `notebooks/02a` to `02d` |
| 7. dbt intermediate | business rules and grain changes decided in phases 4 and 6 | `int_*` |
| 8. dbt gold | star schema: dimensions with surrogate keys (customer with type-2 history of subscription status), atomic facts, tests | `dim_*`, `fact_*` |
| 9. Customer segmentation (Goal 1) | segments, customer value and repeat purchase | notebooks, segments back in the warehouse |
| 10. Sales drivers (Goal 2) | what moves sales, and at what margin cost | notebooks |
| 11. Seasonality and campaign impact (Goal 3) | seasonal patterns and the true effect of each campaign | notebooks |
| 12. Targeted actions (Goal 4) | action, owner, metric and test design per segment | `docs/action_proposal.md` |
| 13. Forecasting (Goal 5) | walk-forward evaluation of a small model set, intervals, scenarios | `forecasting/`, `fact_forecast` |
| 14. Dashboard | Plotly Dash on the star schema, forecast monitor and scenarios | `dashboard/` |
| 15. Portfolio | README, architecture diagram, decision log, lessons | public repo |

## Data understanding (phases 4 and 6)

| Notebook | Questions |
|---|---|
| `01_profiling` | Are keys unique, ids linked, values convertible, dates in order and signs right? |
| `02a_eda_sales` | How do sales move over time: growth, returns, weekdays, seasons, holidays, campaigns, new markets? How much volume does each possible forecast series have? |
| `02b_eda_products` | How do categories, prices, discounts, margin and returns behave? |
| `02c_eda_customers` | How do customers buy and come back? Who returns? |
| `02d_eda_traffic_marketing` | How do sessions turn into orders? How do paid media and emails relate to sales? |

Every EDA section ends with a takeaway (the finding in plain words and what we do with it). The last section of each notebook collects the rules for the next phases.

Two checks in every EDA notebook:
- **Outliers:** values far from what is usual for their group (a day, an order, a customer, a spend day), found with a robust z-score. Each outlier is either explained (a campaign, a holiday) or followed up as a possible data problem. Outliers are not removed unless they are errors.
- **Confidence intervals:** every effect a takeaway relies on (a weekday, a holiday, a campaign family) gets a 95% bootstrap confidence interval. An effect whose interval includes "no effect" is reported as "not clear", not as a finding.

## Modelling phases: candidate methods

The methods below are candidates. Which ones we use, and with which inputs, follows from the EDA findings.

### Customer segmentation (phase 9)

- **Candidates:** RFM scores, K-means with a decision tree to explain the clusters, BG/NBD and Gamma-Gamma for customer lifetime value (CLV), a score for the chance of a second purchase.
- **Decided from EDA (02c):** which customers enter the analysis, the observation window, and which features describe a customer.
- **Output:** named segments with size, revenue share, profile and CLV.

### Sales drivers (phase 10)

- **Funnel decomposition:** net revenue = sessions × add-to-cart rate × cart conversion × AOV, per market and month. When revenue moves, show which part moved.
- **Driver regression:** daily sales per market on the candidate drivers (paid media by channel, discount depth, campaigns, emails), with trend, weekday and yearly controls. Coefficients with confidence intervals, not only a model score.
- **Gradient boosting with SHAP:** to find effects that are not straight lines, for example a discount that stops working beyond some depth.
- **Causality warning:** a shop often plans paid media around the demand it expects. If spend follows demand, spend and sales move together even where spend does not cause the sales, and a regression overstates its effect. EDA (02d) checks this before we trust any spend effect.
- **Output:** a ranked driver list, for example "a 10% deeper discount in category X lifts units by Y% but costs Z in margin".

### Seasonality and campaign impact (phase 11)

- **Decomposition:** trend, weekly and yearly patterns per category (STL). Holidays and campaigns are handled separately.
- **Campaign types:** long promotions (running for one week or more) and peak promotions (a few days) are compared as two groups, then each campaign family on its own. The split comes from the campaign calendar (02a, section 8).
- **Campaign lift:** against a baseline of comparable normal days, with a bootstrap interval. Price effect (discount depth) and campaign effect are separated where the data allows it.
- **Pull-forward:** lift is measured net of any dip before or after the campaign.
- **Scorecard:** incremental revenue and incremental margin per campaign type and family, not gross sales.
- **Limitation:** two years of data give only one yearly cycle to learn from before the 2025 test period, so yearly patterns are less certain than weekly ones.

### Targeted actions (phase 12)

A proposal, not a run experiment. For each segment from phase 9:

| Column | Content |
|---|---|
| Segment | name, size, revenue share |
| Action | for example a win-back flow timed to the usual purchase gap, a second-order incentive, early access without discount |
| Owner | team that runs it |
| Success metric | for example 90-day repeat rate, reactivation rate, margin per order |
| Test design | randomised holdout, group sizes from a power analysis for the smallest lift worth detecting, duration |
| Priority | expected impact (using the driver results from phase 10) vs. effort |

### Forecasting (phase 13)

**Fixed by the business (`docs/brief.md`, section 5):**

| Target | Level | Horizon | Decision |
|---|---|---|---|
| Orders and net sales (booking date) | per market, per day | 7 days | staff and dispatch, short-term cash |
| Units | per category × market, per week | 4 weeks | stock replenishment |
| Net sales | per market, per month | 3 months | budget |

- **Net sales target:** booked by date. Sales and cancellations count on the order day, returns on the day they are booked, so a past day never changes.
- **Units target:** sold units minus cancellations (demand at order time), not net of returns.

**Fixed before modelling (so the test stays fair):**

- **Evaluation:** walk-forward. At every weekly forecast date from April to December 2025: refit on all data up to that date, forecast the horizon, record the errors, move one week on.
- **Tuning:** time-series cross-validation on the early period only (2024 to March 2025), then settings frozen, re-tuned at most once a quarter.
- **Metrics:** MASE against seasonal naive, WAPE, bias, P10-P90 coverage (target 80%). Reported overall, by month, by market and for campaign weeks.
- **Features known at forecast time only:** for example the planned campaign calendar and holidays. Anything observed during the horizon (sessions, add-to-cart rates) may enter only as a lag.
- **Intervals:** P10, P50 and P90.

**Candidate models:** seasonal naive (the benchmark), SARIMAX with calendar features (per series), LightGBM (one global model for all series, with market and category as features), and a simple average of the two. Tree models cannot predict a level above anything seen in training, so a growing target is modelled relative to a recent level.

**Decided from EDA (02a, 02b, 02d):**

- which category × market series get their own forecast and which are pooled (for example the top categories per market plus one "other categories" series, so totals still add up)
- which calendar, campaign and holiday features each target needs
- which part of the history each model may learn from (for example the start of the data, a new market's first months)
- whether paid media spend can be used as a planned input

### Scenarios

Run on the forecast model by changing the planned inputs. The scenarios are chosen from the drivers found in phases 10 and 11. Examples:

| Scenario | Change | Question |
|---|---|---|
| More paid media | spend per channel × 1.2 | how many extra orders and how much margin? |
| No promotion | remove a planned campaign | what does the campaign really add after pull-forward? |
| Deeper discount | campaign discount depth +10 points | volume gained vs. margin lost |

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
