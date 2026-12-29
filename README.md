# Retail Analytics on Synthetic Data

An end-to-end online retail analytics project built on **synthetic data**: a data generator plays the role of the shop's source system, a dbt project builds a star schema in DuckDB, and Python notebooks cover customer segmentation, customer lifetime value, a second-purchase score, campaign lift and sales forecasting. A Plotly Dash app sits on top.

No real company data is used. The shop is a simulated online fashion retailer: apparel-led, selling on its own website and app in 8 European markets. All numbers come from the generator, whose settings are invented values within typical public ranges for online fashion retail, documented in `docs/generator_design.md`.

## Structure


| Folder            | Content                                                 |
| ----------------- | ------------------------------------------------------- |
| `docs/`           | brief, project plan, generator design, decision log     |
| `generator/`      | Python scripts that create the raw source tables        |
| `ingest/`         | loader from the raw files into DuckDB                   |
| `data/raw/`       | generated raw files (not committed)                     |
| `data/warehouse/` | the DuckDB database (not committed)                     |
| `dbt/`            | staging, intermediate and star-schema models with tests |
| `notebooks/`      | EDA and analysis notebooks                              |
| `forecasting/`    | walk-forward forecasting code                           |
| `dashboard/`      | Plotly Dash app                                         |
| `theme/`          | shared colour palette and chart style (notebooks and dashboard) |

## Set-up

Python 3.12. Newer versions (3.13, 3.14) do not work with the pinned packages. If your system Python is newer, install 3.12 with pyenv (`pyenv install 3.12`).

```bash
python3.12 -m venv .venv    # or: ~/.pyenv/versions/3.12.11/bin/python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# dbt runs from the dbt folder, which holds its own profiles.yml
cd dbt
dbt debug    # checks the connection to data/warehouse/retail.duckdb
dbt deps     # installs the dbt_utils package (extra tests) into dbt_packages/
```

The DuckDB file is created on first connection. Set `RETAIL_DUCKDB_PATH` to use another location. Notebooks use the kernel "Python (retail-analytics)" (`python -m ipykernel install --user --name retail-analytics`).

Warehouse schemas: `raw` (loaded by Python, untouched), `staging`, `intermediate` and `gold` (built by dbt). In medallion terms:

| Layer  | Schema                    | Content                                                        |
| ------ | ------------------------- | -------------------------------------------------------------- |
| Bronze | `raw`                     | source tables as delivered, every column as text               |
| Silver | `staging`, `intermediate` | one cleaned model per source, then business rules and grain changes |
| Gold   | `gold`                    | star schema (dimensions and facts) that the analysis reads     |

## Generating the data

```bash
python -m generator.run    # about 30 seconds, writes 11 CSV files (about 320 MB) to data/raw/
```

The generator plays the shop's source system. It simulates customers who buy following a BG/NBD-like process, campaigns with their own discount depth, paid media that follows demand, returns, sessions and emails, all from the settings in `generator/config.yaml` with a fixed seed (same settings, same data). Exchange rates are real monthly ECB rates (fetched on each run, so it needs internet) and holidays are real public holidays (`holidays` package). The raw tables keep typical source quirks, such as text timestamps, negative return lines and a repeated order header. The design is in `docs/generator_design.md`.

## Loading the raw files

```bash
python -m ingest.load_raw    # about 10 seconds, loads the 11 files into the raw schema
```

Every column is loaded as text and every table is replaced on each run. After each table, the row count and the column names are checked against the file.

## Profiling the raw tables

`notebooks/01_profiling.ipynb` checks the raw tables before any cleaning: keys, relationships, empty values, types, category values, dates and sign rules. Its last section lists every finding with the rule the staging models follow, for example that `order_ts` is day-first text and that the campaign family "Promo" mixes two kinds of campaign.

## Building the staging models

```bash
cd dbt
dbt build --select staging    # builds the 11 staging views and runs their 137 tests
```

There is one `stg_*` view per raw table (`dbt/models/staging/`). Each one renames columns, casts the text to real types and fixes the problems found in profiling: `order_ts` is read with a fixed day-first format, the repeated order header becomes one row per order, the family "Promo" is split by campaign name, and reversed campaign dates are swapped back. Order lines and paid media spend are converted to EUR with the monthly rate (the order's month for order lines, also for returns), and the local amount is kept too. These two models are the only joins in staging, because the source has no rate on the row itself.

The tests turn the profiling checks into rules that run on every build: unique keys, no orphan ids, accepted values, signs (sale lines positive, return and cancel lines negative), dates inside the extract and in the right order. The singular tests in `dbt/tests/` cover rules that need more than one table, for example that a return is never booked before its order. If a new load breaks a rule, the build fails instead of giving wrong numbers.

## Exploring the data (EDA)

Four notebooks look at how the shop behaves, on the staging views. They treat the data as unknown: every analysis decision for the later phases comes from a finding here, not from the generator's settings.

| Notebook | Topic |
|---|---|
| `notebooks/02a_eda_sales.ipynb` | sales over time: growth, returns by booking date, weekdays, months, holidays, campaigns, a new market, how thin the forecast series are |
| `notebooks/02b_eda_products.ipynb` | products, category mix and seasons, shelf prices, discounts, margin, returns |
| `notebooks/02c_eda_customers.ipynb` | customers: who buys, how often, when they come back, returners, value concentration, the observation window |
| `notebooks/02d_eda_traffic_marketing.ipynb` | sessions and the funnel, paid media spend, last-click ROAS, emails |

Each section ends with a takeaway (the finding and what we do with it), and each notebook ends with a table of rules for the next phases. Every effect a takeaway relies on has a 95% confidence interval, and outliers are checked with a robust z-score before anything is removed (nothing was). Shared helpers are in `notebooks/eda_utils.py`, and the colour palette shared with the dashboard is in `theme/`. Each chart is saved as an interactive Plotly chart and as a picture, so GitHub can show it.

## Status

Phase 0 (set-up), phase 1 (business understanding, `docs/brief.md`), phase 2 (data generator, `generator/`), phase 3 (raw load, `ingest/`), phase 4 (profiling, `notebooks/01_profiling.ipynb`), phase 5 (dbt staging, `dbt/models/staging/`) and phase 6 (EDA, `notebooks/02a` to `02d`) are done. Next: phase 7, the dbt intermediate models. See `docs/project_plan.md`.
