"""Step 13 of the generator: compare the generated data with the targets.

Only a check of the generator. The summary is printed, never saved, and never used
to judge the models later (they are judged with walk-forward validation).
Results more than the tolerance away from their target are marked "check".
"""

import numpy as np
import pandas as pd

from generator.baskets import Baskets, to_eur
from generator.customers import Customers, buyer_stats
from generator.paid_media import PaidMedia
from generator.world import World


def self_check(cfg: dict, world: World, pm: PaidMedia, cust: Customers, b: Baskets,
               sessions: pd.DataFrame, emails: pd.DataFrame) -> pd.DataFrame:
    t = cfg["self_check"]["targets"]
    start = pd.Timestamp(cfg["period"]["start"])
    l = to_eur(cfg, world, b)
    sale = l[l["line_type"] == "SALE"]
    ret = l[l["line_type"] == "RETURN"]
    year = l["movement_date"].dt.year
    net_by_year = l.groupby(year)["net_eur"].sum()        # booking date: returns on return date
    stats = buyer_stats(b.orders)

    rows = [
        ("orders", len(b.orders), t["orders"]),
        ("order lines", len(l), t["order_lines"]),
        ("sessions", len(sessions), t["sessions"]),
        ("email rows", len(emails), t["email_rows"]),
        ("one-time buyer share", stats["one_time_buyer_share"], t["one_time_buyer_share"]),
        ("second purchase in week 1", stats["second_purchase_week_1"], t["second_purchase_week_1"]),
        ("basket median (EUR)", sale.groupby("order_id")["net_eur"].sum().median(), t["basket_median_eur"]),
        ("net sales growth 2025 / 2024", net_by_year.iloc[-1] / net_by_year.iloc[0], t["growth_2025_vs_2024"]),
        ("returned value share", -ret["net_eur"].sum() / sale["net_eur"].sum(), cfg["returns"]["value_share"]),
    ]
    lag = (ret["movement_date"] - ret["order_date"]).dt.days
    rows += [
        ("return lag median (days)", lag.median(), cfg["returns"]["lag_median_days"]),
        ("return lag 95% (days)", lag.quantile(0.95), cfg["returns"]["lag_p95_days"]),
        ("session conversion", sessions["order_id"].notna().mean(),
         cfg["sessions"]["add_to_cart_rate"] * cfg["sessions"]["cart_to_order_rate"]),
        ("add to cart rate", sessions["added_to_cart"].mean(), cfg["sessions"]["add_to_cart_rate"]),
        ("paid spend / net sales", pm.spend["spend_eur"].sum() / l["net_eur"].sum(),
         cfg["paid_media"]["spend_share_of_net_sales"]),
    ]

    # customer populations
    a = cust.accounts
    kept = l[l["customer_id"] > 0].groupby("customer_id")["net_eur"].sum()
    kept_buyers = kept.index[kept > 0.01]
    new_accounts = a[a["creation_date"] >= start]
    ordered = b.orders.loc[b.orders["customer_id"] > 0, "customer_id"].unique()
    rows += [
        ("buyers registered 2024-2025 (placed an order)", new_accounts["customer_id"].isin(ordered).sum(),
         cfg["scale"]["new_buyers"]),
        ("buyers registered before 2024", (a["population"] == "older_buyer").sum(),
         cfg["scale"]["older_buyers"]),
        ("registered 2024-2025, no kept purchase", (~new_accounts["customer_id"].isin(kept_buyers)).sum(),
         cfg["scale"]["new_non_buyers"]),
        ("legacy dormant", (a["population"] == "legacy_dormant").sum(), cfg["scale"]["legacy_dormant"]),
    ]

    # market shares of 2025 net sales and month shape of net sales
    l25 = l[year == l["movement_date"].dt.year.max()]
    share = l25.groupby("market_code")["net_eur"].sum() / l25["net_eur"].sum()
    for m, v in cfg["markets"].items():
        rows.append((f"2025 net sales share {m}", share.get(m, 0.0), v["sales_share_2025"]))
    # the season settings shape the number of orders. Net sales differ from it on purpose:
    # sale months have cheaper items, and returns are booked a few weeks later.
    months = b.orders.groupby(b.orders["order_date"].dt.month).size()
    months = months / months.mean()
    for i, target in enumerate(cfg["calendar"]["month"]):
        rows.append((f"month index of orders {pd.Timestamp(2025, i + 1, 1):%b}", months[i + 1], target))

    out = pd.DataFrame(rows, columns=["metric", "result", "target"])
    gap = (out["result"] / out["target"] - 1).abs()
    out["status"] = np.where(gap > cfg["self_check"]["tolerance"], "check", "ok")
    return out


def net_sales_months(cfg: dict, world: World, b: Baskets) -> pd.Series:
    """Month index of net sales by booking date (information only, no target)."""
    l = to_eur(cfg, world, b)
    months = l.groupby(l["movement_date"].dt.month)["net_eur"].sum()
    return (months / months.mean()).round(2)


def print_self_check(check: pd.DataFrame) -> None:
    def fmt(v):
        return f"{v:,.0f}" if abs(v) >= 100 else f"{v:.3f}"
    print(f"{'metric':42s} {'result':>12s} {'target':>12s}  status")
    for r in check.itertuples():
        print(f"{r.metric:42s} {fmt(r.result):>12s} {fmt(r.target):>12s}  {r.status}")
    n = (check["status"] == "check").sum()
    print(f"\n{n} of {len(check)} results more than the tolerance away from their target")
