"""Phase 3: load every CSV in data/raw/ into the `raw` schema of the DuckDB warehouse.

    .venv/bin/python -m ingest.load_raw

Bronze rules:
    - every column is loaded as text, so nothing is changed or guessed
      (types are cast in dbt staging, where they are tested)
    - every table is replaced on each run (full reload), so running twice gives the same result
    - two columns are added: _loaded_at and _source_file
After each table the row count and the column names are checked against the file.
"""

import csv
import os
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
DB_PATH = Path(os.environ.get("RETAIL_DUCKDB_PATH", ROOT / "data" / "warehouse" / "retail.duckdb"))

# the 11 source tables of docs/generator_design.md, section 4
TABLES = [
    "markets", "fx_rates", "holidays", "products", "campaigns", "customers",
    "orders", "order_lines", "sessions", "emails", "paid_media",
]


def file_rows_and_header(path: Path) -> tuple[int, list[str]]:
    """Data rows (lines minus the header) and column names, read without DuckDB.

    Counted outside DuckDB on purpose, so the check does not trust the loader it checks.
    """
    with open(path, encoding="utf-8", newline="") as f:
        header = next(csv.reader(f))
    lines = 0
    with open(path, "rb") as f:
        while chunk := f.read(1 << 24):
            lines += chunk.count(b"\n")
    return lines - 1, header


def load_table(con: duckdb.DuckDBPyConnection, name: str) -> tuple[int, int]:
    """Replace raw.<name> with the file's content, check it, return (rows, columns)."""
    path = RAW_DIR / f"{name}.csv"
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing, run the generator first: python -m generator.run")

    con.execute(f"""
        CREATE OR REPLACE TABLE raw.{name} AS
        SELECT *, current_timestamp AS _loaded_at, '{path.name}' AS _source_file
        FROM read_csv(?, header = true, all_varchar = true)
    """, [str(path)])

    expected_rows, expected_cols = file_rows_and_header(path)
    rows = con.execute(f"SELECT count(*) FROM raw.{name}").fetchone()[0]
    cols = [c for c in con.table(f"raw.{name}").columns if not c.startswith("_")]
    if rows != expected_rows:
        raise ValueError(f"raw.{name}: {rows:,} rows loaded, the file has {expected_rows:,}")
    if cols != expected_cols:
        raise ValueError(f"raw.{name}: columns {cols} do not match the file header {expected_cols}")
    return rows, len(cols)


def main() -> None:
    started = time.time()
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(DB_PATH)) as con:
        con.execute("CREATE SCHEMA IF NOT EXISTS raw")
        print(f"loading {RAW_DIR} into raw schema of {DB_PATH}\n")
        print(f"  {'table':12s} {'rows':>12s} {'columns':>8s}")
        for name in TABLES:
            rows, n_cols = load_table(con, name)
            print(f"  {name:12s} {rows:>12,d} {n_cols:>8d}")
    print(f"\nall {len(TABLES)} tables loaded and checked in {time.time() - started:.1f}s")


if __name__ == "__main__":
    main()
