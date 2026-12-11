"""Step 12 of the generator: write the raw source tables with their quirks.

The tables of docs/generator_design.md, section 4, as CSV files in data/raw/.
Quirks added here (the steps before keep clean tables):
    customers     creation date missing for some accounts
    orders        one row per order line with the header repeated, order_ts as day-first
                  text, an "origin" column with one value only
    order_lines   cancel and return lines as negative lines, amounts in local currency
    campaigns     a few windows with the end date before the start date, and one raw
                  family ("Promo") that mixes free shipping and capsule drops
    sessions      customer_id empty when the visitor is not logged in
"""

from pathlib import Path

import numpy as np
import pandas as pd

from generator.baskets import Baskets
from generator.customers import Customers
from generator.paid_media import PaidMedia
from generator.settings import ROOT, make_rng
from generator.world import FAMILY_LABELS, World

STEP = 12


def raw_tables(cfg: dict, world: World, pm: PaidMedia, cust: Customers, b: Baskets,
               sessions: pd.DataFrame, emails: pd.DataFrame) -> dict:
    """All raw tables as they are written, by file name."""
    rng = make_rng(cfg, STEP)
    q = cfg["raw_quirks"]

    # customers: profile columns only, some creation dates lost
    c = cust.accounts.rename(columns={"market_code": "country"})[
        ["customer_id", "creation_date", "country", "birth_date", "gender",
         "subscription_date", "unsubscription_date"]].copy()
    lost = rng.choice(len(c), size=cfg["scale"]["missing_creation_date"], replace=False)
    c.loc[lost, "creation_date"] = pd.NaT

    # orders: header repeated on every line of order_lines
    lines = b.lines
    header = b.orders.set_index("order_id")
    orders = pd.DataFrame({
        "order_id": lines["order_id"],
        "line_nr": lines["line_nr"],
        "order_ts": header.loc[lines["order_id"], "order_ts"].dt.strftime(q["order_ts_format"]).to_numpy(),
        "customer_id": header.loc[lines["order_id"], "customer_id"].to_numpy(),
        "market_code": header.loc[lines["order_id"], "market_code"].to_numpy(),
        "currency_code": header.loc[lines["order_id"], "currency_code"].to_numpy(),
        "channel": header.loc[lines["order_id"], "channel"].to_numpy(),
        "origin": q["order_origin"],
    })
    order_lines = lines[["order_id", "line_nr", "sku", "line_type", "qty", "gross", "discount",
                         "movement_date"]]

    # campaigns: readable family names, one mixed family, a few inverted windows
    camp = world.campaigns.copy()
    mixed = camp["family"].isin(q["mixed_family"]["families"])
    camp["family"] = camp["family"].map(FAMILY_LABELS).where(~mixed, q["mixed_family"]["raw_name"])
    flip = rng.choice(len(camp), size=q["inverted_campaign_windows"], replace=False)
    camp.loc[flip, ["start_date", "end_date"]] = camp.loc[flip, ["end_date", "start_date"]].to_numpy()

    paid = pm.spend.rename(columns={"spend_local": "spend"})[["date", "market_code", "channel", "spend"]]

    return {
        "customers": c,
        "orders": orders,
        "order_lines": order_lines,
        "products": world.products,
        "markets": world.markets,
        "fx_rates": world.fx_rates,
        "sessions": sessions,
        "emails": emails,
        "campaigns": camp,
        "paid_media": paid,
        "holidays": world.holidays,
    }


def write_raw(cfg: dict, tables: dict) -> Path:
    out = ROOT / cfg["output"]["dir"]
    out.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_csv(out / f"{name}.csv", index=False)
    return out
