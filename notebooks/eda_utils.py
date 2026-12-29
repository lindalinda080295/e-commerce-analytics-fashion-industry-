"""Shared set-up for the EDA notebooks (phase 6): database connection, query helper and chart pictures.

The notebooks import it with `from eda_utils import ...`, so it sits next to them in notebooks/.
The colours and the chart style come from the project's shared palette in theme/ (also used by the dashboard).
"""
import os
import sys
from pathlib import Path
from statistics import NormalDist

import duckdb
import numpy as np
import pandas as pd
import plotly
import plotly.io as pio

# the notebooks run from notebooks/, the database sits in data/warehouse/ (same rule as the loader)
ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
DB_PATH = Path(os.environ.get("RETAIL_DUCKDB_PATH", ROOT / "data" / "warehouse" / "retail.duckdb"))

# the project root on the import path, so `theme` (a folder at the root) can be imported from notebooks/
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from theme import (COLORS, DIVERGING, MARKET_COLORS, MARKETS, MUTED, SEQUENTIAL,  # noqa: E402, F401
                   SERIES, YEAR_COLORS)

PERIOD_START, PERIOD_END = "2024-01-01", "2025-12-31"   # period of the extract, docs/brief.md section 1

# each chart is saved twice in the notebook: interactive (VS Code, Jupyter) and as a PNG picture,
# because GitHub shows only the picture. The PNG needs the kaleido package (requirements.txt)
pio.renderers.default = "plotly_mimetype+png"


def _start_kaleido_from_a_path_without_spaces() -> None:
    """kaleido 0.2.1 starts through a shell script that runs `cd $DIR` without quotes, so it breaks
    when its folder has a space, like this project's folder ("e-commerce-analytics(fashion industry)").
    A shortcut (symlink) in ~/.cache, a path without spaces, points to kaleido's folder,
    and kaleido is started through the shortcut."""
    from kaleido.scopes.base import BaseScope

    real_dir = Path(BaseScope.executable_path()).parent
    if " " not in str(real_dir):
        return
    link = Path.home() / ".cache" / "kaleido-executable"
    if link.is_symlink() and link.resolve() != real_dir.resolve():   # points to another environment
        link.unlink()
    if not link.is_symlink():
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(real_dir, target_is_directory=True)
    BaseScope.executable_path = classmethod(lambda cls: str(link / "kaleido"))


if pio.kaleido.scope is not None:          # None when kaleido is not installed: then the charts show an error
    _start_kaleido_from_a_path_without_spaces()
    pio.kaleido.scope.default_width = 1000  # picture size, unless a chart sets its own height
    pio.kaleido.scope.default_height = 450
    # kaleido refuses a plain path with spaces or brackets, like this project folder's name,
    # so it gets plotly's own copy of plotly.js as a file:// address, where those characters are encoded
    pio.kaleido.scope.plotlyjs = (Path(plotly.__file__).parent / "package_data" / "plotly.min.js").as_uri()

pd.set_option("display.max_rows", 200)
pd.set_option("display.max_columns", 30)
pd.set_option("display.width", 200)

_con = None


def connect() -> duckdb.DuckDBPyConnection:
    """Open the warehouse read-only. Read-only can still create TEMP views, they live in memory only."""
    global _con
    _con = duckdb.connect(str(DB_PATH), read_only=True)
    return _con


def q(sql: str) -> pd.DataFrame:
    """Run a query on the warehouse and return the result as a table."""
    return _con.execute(sql).df()


def run(sql: str) -> None:
    """Run a statement that returns nothing, such as CREATE TEMP VIEW."""
    _con.execute(sql)


def close() -> None:
    """Close the connection, so the loader and dbt can write to the database again."""
    _con.close()


def pct(part, whole, digits: int = 1):
    """Share in percent, rounded. Works for single numbers and for whole columns."""
    return np.round(100 * part / whole, digits)


BOOTSTRAP_MAX_N = 5000   # above this, the normal formula replaces the bootstrap (same interval, much faster)


def bootstrap_ci(values, weights=None, stat=np.mean, n_boot: int = 2000, level: float = 0.95, seed: int = 42):
    """Confidence interval with the bootstrap: draw the values again at random (repeats allowed),
    compute the statistic, do it n_boot times, and keep the middle 95% of the results.

    With weights, the statistic is the weighted mean sum(w * x) / sum(w), for example a return rate
    = returned value / shipped value, where each item counts with its shipped value.
    Groups with more than BOOTSTRAP_MAX_N values use the normal formula, mean +- 1.96 standard errors:
    for big groups it gives the same interval as the bootstrap, without drawing millions of values."""
    x = np.asarray(values, dtype=float)
    w = np.ones_like(x) if weights is None else np.asarray(weights, dtype=float)
    keep = ~(np.isnan(x) | np.isnan(w))
    x, w = x[keep], w[keep]
    n = len(x)
    if n < 2 or w.sum() == 0:
        return np.nan, np.nan
    tail = (1 - level) / 2
    if n > BOOTSTRAP_MAX_N:
        mean = (w * x).sum() / w.sum()
        se = np.sqrt(((w * (x - mean)) ** 2).sum()) / w.sum()
        z = NormalDist().inv_cdf(1 - tail)
        return mean - z * se, mean + z * se
    rng = np.random.default_rng(seed)
    if weights is None:
        results = stat(rng.choice(x, size=(n_boot, n), replace=True), axis=1)
    else:
        idx = rng.integers(0, n, size=(n_boot, n))
        results = (w[idx] * x[idx]).sum(axis=1) / w[idx].sum(axis=1)
    return tuple(np.quantile(results, [tail, 1 - tail]))


def ci_table(df: pd.DataFrame, by: list, value: str, reference: float | None = 1.0,
             weight: str | None = None, digits: int = 2) -> pd.DataFrame:
    """Mean of `value` per group (weighted by `weight` if given) with a 95% confidence interval.
    With a reference, `verdict` says "above" or "below" when the whole interval is on one side of it,
    else "not clear". Two groups differ clearly when their intervals do not overlap."""
    rows = []
    for key, group in df.groupby(by, observed=True):
        key = key if isinstance(key, tuple) else (key,)
        w = None if weight is None else group[weight]
        low, high = bootstrap_ci(group[value], weights=w)
        if weight is None:
            mean = group[value].mean()
        else:
            ok = group[value].notna() & group[weight].notna()
            mean = (group.loc[ok, value] * group.loc[ok, weight]).sum() / group.loc[ok, weight].sum()
        rows.append({**dict(zip(by, key)), "n": len(group), "mean": mean, "ci_low": low, "ci_high": high})
    out = pd.DataFrame(rows)
    if reference is not None:
        out["verdict"] = np.select([out["ci_low"] > reference, out["ci_high"] < reference],
                                   [f"above {reference:g}", f"below {reference:g}"], "not clear")
    out["ci_text"] = [f"{m:.{digits}f} ({lo:.{digits}f}-{hi:.{digits}f})"
                      for m, lo, hi in zip(out["mean"], out["ci_low"], out["ci_high"])]
    return out.round(4)


def robust_z(x) -> pd.Series:
    """Modified z-score (Iglewicz and Hoaglin): how far each value is from the median, in units of
    the median absolute deviation (MAD). Outliers do not move the median or the MAD, so they cannot hide themselves."""
    x = pd.Series(x, dtype=float)
    median = x.median()
    mad = (x - median).abs().median()
    if mad == 0:   # more than half of the values are equal: use the mean absolute deviation instead
        return (x - median) / (1.253314 * (x - median).abs().mean())
    return 0.6745 * (x - median) / mad


def proportion_ci(successes, n, level: float = 0.95):
    """95% confidence interval of a rate from counts (Wilson interval), for rates computed in SQL
    where the single rows are too many to bring into pandas (sessions, emails). Works on numbers or columns.
    Returns the rate, the lower and the upper bound, all in percent."""
    k = np.asarray(successes, dtype=float)
    n = np.asarray(n, dtype=float)
    z = NormalDist().inv_cdf(1 - (1 - level) / 2)
    p = k / n
    centre = (p + z ** 2 / (2 * n)) / (1 + z ** 2 / n)
    half = z * np.sqrt(p * (1 - p) / n + z ** 2 / (4 * n ** 2)) / (1 + z ** 2 / n)
    return 100 * p, 100 * (centre - half), 100 * (centre + half)
