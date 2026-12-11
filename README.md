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

Python 3.12.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# dbt runs from the dbt folder, which holds its own profiles.yml
cd dbt
dbt debug    # checks the connection to data/warehouse/retail.duckdb
```

The DuckDB file is created on first connection. Set `RETAIL_DUCKDB_PATH` to use another location. Notebooks use the kernel "Python (retail-analytics)" (`python -m ipykernel install --user --name retail-analytics`).

Warehouse schemas: `raw` (loaded by Python, untouched), `staging`, `intermediate` and `gold` (built by dbt).

## Status

Phase 0 (set-up) and phase 1 (business understanding, `docs/brief.md`) are done. Next: phase 2, the data generator. See `docs/project_plan.md`.
