# Retail Analytics on Synthetic Data

An end-to-end online retail analytics project built on **synthetic data**: a data generator plays the role of the shop's source system, a dbt project builds a star schema in DuckDB, and Python notebooks cover customer segmentation, customer lifetime value, a second-purchase score, campaign lift and sales forecasting. A Plotly Dash app sits on top.

No real company data is used. The shop is a simulated online fashion retailer: apparel-led, selling on its own website and app in 8 European markets. All numbers come from the generator, whose settings are invented values within typical public ranges for online fashion retail, documented in `docs/generator_design.md`.

## Structure


| Folder            | Content                                                 |
| ----------------- | ------------------------------------------------------- |
| `docs/`           | brief, project plan, generator design, decision log     |
| `generator/`      | Python scripts that create the raw source tables        |
| `data/raw/`       | generated raw files (not committed)                     |
| `data/warehouse/` | the DuckDB database (not committed)                     |
| `dbt/`            | staging, intermediate and star-schema models with tests |
| `notebooks/`      | EDA and analysis notebooks                              |
| `forecasting/`    | walk-forward forecasting code                           |
| `dashboard/`      | Plotly Dash app                                         |

## Set-up

Python 3.12. Newer versions (3.13, 3.14) do not work with the pinned packages. If your system Python is newer, install 3.12 with pyenv (`pyenv install 3.12`).

```bash
python3.12 -m venv .venv    # or: ~/.pyenv/versions/3.12.11/bin/python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# dbt runs from the dbt folder, which holds its own profiles.yml
cd dbt
dbt debug    # checks the connection to data/warehouse/retail.duckdb
```

The DuckDB file is created on first connection. Set `RETAIL_DUCKDB_PATH` to use another location. Notebooks use the kernel "Python (retail-analytics)" (`python -m ipykernel install --user --name retail-analytics`).

Warehouse schemas: `raw` (loaded by Python, untouched), `staging`, `intermediate` and `gold` (built by dbt).

## Generating the data

```bash
python -m generator.run    # about 30 seconds, writes 11 CSV files (about 320 MB) to data/raw/
```

The generator plays the shop's source system. It simulates customers who buy following a BG/NBD-like process, campaigns with their own discount depth, paid media that follows demand, returns, sessions and emails, all from the settings in `generator/config.yaml` with a fixed seed (same settings, same data). Exchange rates are real monthly ECB rates (fetched on each run, so it needs internet) and holidays are real public holidays (`holidays` package). The raw tables keep typical source quirks, such as text timestamps, negative return lines and a repeated order header. The design is in `docs/generator_design.md`.

## Status

Phase 0 (set-up), phase 1 (business understanding, `docs/brief.md`) and phase 2 (data generator, `generator/`) are done. Next: phase 3, loading the raw files into DuckDB. See `docs/project_plan.md`.
