"""Steps 8 and 9 of the generator: what is in each order, and what comes back.

Step 8, baskets:
    order time    hour of the day from hour_weights, split baskets a few minutes after
                  the first order of that day. Order ids are given in time order.
    items         1-5 lines per order. The category of a line depends on the market mix,
                  the category's season and the campaigns of the day (Valentine's Day
                  pulls bags and accessories). The first line of a first order is the
                  customer's first category from step 6.
    SKU           a SKU of that category already launched, popular SKUs more often
    price         the shelf price in local currency (fixed per year)
    discount      on campaign days, around the campaign depth of the day for that
                  product group. Repeat buyers pick deeper discounts.

Step 9, cancellations and returns:
    cancellations a small share of lines, booked 0-2 days after the order
    returns       chance per line = base x category factor x customer type factor.
                  Full returners send back whole orders. The base is solved so about
                  28% of the sold value comes back. Return dates follow the return lag.
                  Returns after the end of the data are not in the extract yet.
    Cancel and return lines are separate negative lines with their own line numbers.

Quick check:  python -m generator.baskets
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from generator.customers import Customers, build_customers
from generator.demand_calendar import DemandCalendar, build_demand_calendar
from generator.paid_media import build_paid_media
from generator.settings import load_config, make_rng
from generator.world import World, build_world

STEP_BASKETS, STEP_RETURNS = 8, 9


@dataclass
class Baskets:
    orders: pd.DataFrame   # one row per order, with order_ts and currency
    lines: pd.DataFrame    # sale, cancel and return lines


def random_times(cfg: dict, n: int, rng: np.random.Generator) -> np.ndarray:
    """Seconds after midnight, following the hour weights."""
    w = np.array(cfg["baskets"]["hour_weights"], dtype=float)
    hours = rng.choice(24, size=n, p=w / w.sum())
    return hours * 3600 + rng.integers(0, 3600, n)


def add_order_times(cfg: dict, orders: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Order timestamps. Split baskets come a few minutes after the other order that day."""
    o = orders.copy()
    o["order_ts"] = o["order_date"] + pd.to_timedelta(random_times(cfg, len(o), rng), unit="s")

    lo, hi = cfg["customers"]["split_basket_gap_minutes"]
    parent_ts = o[~o["is_split_basket"]].groupby(["customer_id", "order_date"])["order_ts"].min()
    split = o["is_split_basket"]
    key = pd.MultiIndex.from_frame(o.loc[split, ["customer_id", "order_date"]])
    gap = pd.to_timedelta(rng.integers(lo * 60, hi * 60 + 1, split.sum()), unit="s")
    end_of_day = o.loc[split, "order_date"] + pd.Timedelta(seconds=86399)
    o.loc[split, "order_ts"] = np.minimum(parent_ts.reindex(key).to_numpy() + gap.to_numpy(),
                                          end_of_day.to_numpy())

    # order ids in time order, like a real source system
    o = o.sort_values("order_ts", ignore_index=True)
    o["order_id"] = np.arange(5_000_001, 5_000_001 + len(o))
    return o


def category_cdf(cfg: dict, world: World, cal: DemandCalendar, dates: pd.DatetimeIndex) -> tuple:
    """Cumulative category chances for every (market, day): weight x season x mix x campaign."""
    cats = world.categories
    markets = list(world.markets["market_code"])
    groups = list(cal.groups["group"].unique())
    seasons = np.array([cfg["season_profiles"][s] for s in cats["season"]])   # cat x month
    month = dates.month.to_numpy() - 1

    g = cal.groups.pivot_table(index=["market_code", "date"], columns="group",
                               values="campaign_factor").reindex(columns=groups)
    group_pos = cats["group"].map({x: i for i, x in enumerate(groups)}).to_numpy()

    weights = np.zeros((len(markets), len(dates), len(cats)))
    for m_i, m in enumerate(markets):
        tilt = np.array([cfg["market_mix_tilt"].get(m, {}).get(s, 1.0) for s in cats["season"]])
        campaign = g.loc[m].reindex(dates).to_numpy()[:, group_pos]                  # day x cat
        weights[m_i] = cats["demand_weight"].to_numpy() * tilt * seasons[:, month].T * campaign
    cdf = np.cumsum(weights, axis=2)
    return cdf / cdf[:, :, -1:], groups


def pick_skus(cfg: dict, products: pd.DataFrame, cat_of_line: np.ndarray, day_of_line: np.ndarray,
              start: pd.Timestamp, rng: np.random.Generator) -> np.ndarray:
    """A launched SKU of the line's category, popular SKUs more often. Returns product rows."""
    popularity = rng.lognormal(0, cfg["baskets"]["sku_popularity_sd"], len(products))
    out = np.zeros(len(cat_of_line), dtype=int)
    for c_i, cat in enumerate(cfg["categories"]):
        rows = products.index[products["category"] == cat]
        rows = rows[np.argsort(products.loc[rows, "launch_date"].to_numpy(), kind="stable")]
        launch_day = (products.loc[rows, "launch_date"] - start).dt.days.to_numpy()
        cum = np.cumsum(popularity[rows])
        lines = np.flatnonzero(cat_of_line == c_i)
        # SKUs launched on or before the order day are a prefix of the sorted list
        n_avail = np.maximum(np.searchsorted(launch_day, day_of_line[lines], side="right"), 1)
        pick = np.searchsorted(cum, rng.random(len(lines)) * cum[n_avail - 1], side="right")
        out[lines] = rows[np.minimum(pick, n_avail - 1)]
    return out


def build_sale_lines(cfg: dict, world: World, cal: DemandCalendar, orders: pd.DataFrame,
                     rng: np.random.Generator) -> pd.DataFrame:
    start = pd.Timestamp(cfg["period"]["start"])
    dates = pd.date_range(start, cfg["period"]["end"], freq="D")
    markets = list(world.markets["market_code"])
    cat_names = list(cfg["categories"])

    # items per order
    sizes = cfg["baskets"]["items_per_order"]
    n_items = rng.choice(list(sizes), size=len(orders), p=list(sizes.values()))
    order_row = np.repeat(np.arange(len(orders)), n_items)
    line_nr = np.concatenate([np.arange(1, k + 1) for k in n_items])
    m_i = orders["market_code"].map({m: i for i, m in enumerate(markets)}).to_numpy()[order_row]
    d_i = (orders["order_date"] - start).dt.days.to_numpy()[order_row]

    # category: inverse of the cumulative chances of that market and day
    cdf, groups = category_cdf(cfg, world, cal, dates)
    cat = (cdf[m_i, d_i] < rng.random(len(order_row))[:, None]).sum(axis=1)
    cat = np.minimum(cat, len(cat_names) - 1)
    first_cat = orders["first_category"].to_numpy()[order_row]
    first_line = (line_nr == 1) & pd.notna(first_cat)
    cat[first_line] = pd.Series(first_cat[first_line]).map(
        {c: i for i, c in enumerate(cat_names)}).to_numpy()

    product_row = pick_skus(cfg, world.products, cat, d_i, start, rng)
    qty = np.where(rng.random(len(order_row)) < cfg["baskets"]["qty_2_share"], 2, 1)

    # shelf price in the order's currency and year
    currency = orders["market_code"].map(world.markets.set_index("market_code")["currency_code"])
    shelf = world.shelf_prices.set_index(["sku", "currency_code", "year"])["shelf_price"]
    key = pd.MultiIndex.from_arrays([world.products["sku"].to_numpy()[product_row],
                                     currency.to_numpy()[order_row],
                                     orders["order_date"].dt.year.to_numpy()[order_row]])
    gross = (shelf.reindex(key).to_numpy() * qty).round(2)

    # discount: the campaign depth of the day for this product group, varied per item
    depth_table = cal.groups.pivot_table(index=["market_code", "date"], columns="group",
                                         values="discount_depth").reindex(columns=groups)
    depth_arr = depth_table.to_numpy().reshape(len(markets), len(dates), len(groups))
    group_of_cat = world.categories["group"].map({g: i for i, g in enumerate(groups)}).to_numpy()
    depth = depth_arr[m_i, d_i, group_of_cat[cat]]
    repeat_buyer = (orders["customer_id"].to_numpy()[order_row] > 0) & \
                   ~orders["is_first_order"].to_numpy()[order_row]
    cp = cfg["campaigns"]
    item_depth = rng.normal(depth + np.where(repeat_buyer, cp["repeat_buyer_extra_depth"], 0),
                            cp["item_depth_sd"])
    item_depth = np.where(depth > 0, np.clip(item_depth, 0.05, 0.80), 0.0)
    discount = (gross * item_depth).round(2)

    return pd.DataFrame({
        "order_id": orders["order_id"].to_numpy()[order_row],
        "line_nr": line_nr,
        "sku": world.products["sku"].to_numpy()[product_row],
        "category": np.array(cat_names)[cat],
        "line_type": "SALE",
        "qty": qty,
        "gross": gross,
        "discount": discount,
        "movement_date": orders["order_date"].to_numpy()[order_row],
        "customer_id": orders["customer_id"].to_numpy()[order_row],
    })


def solve_return_base(value: np.ndarray, factor: np.ndarray, full_value: float,
                      total: float, target: float) -> float:
    """Base return chance so the expected returned value share equals the target.

    value and factor: the lines returned one by one. full_value: value of the whole
    orders that full returners send back. total: value of all kept lines.
    """
    low, high = 0.0, 2.0
    for _ in range(60):
        base = (low + high) / 2
        share = ((value * np.minimum(base * factor, 0.9)).sum() + full_value) / total
        low, high = (base, high) if share < target else (low, base)
    return base


def build_returns(cfg: dict, world: World, cust: Customers, sales: pd.DataFrame,
                  rng: np.random.Generator) -> tuple:
    """Cancel lines and return lines (negative copies of sale lines)."""
    end = pd.Timestamp(cfg["period"]["end"])
    n = len(sales)

    # cancellations
    cancelled = rng.random(n) < cfg["cancellations"]["line_share"]
    lo, hi = cfg["cancellations"]["lag_days"]
    cancel_date = sales["movement_date"] + pd.to_timedelta(rng.integers(lo, hi + 1, n), unit="D")
    cancelled &= (cancel_date <= end).to_numpy()   # not in the extract yet

    # return chance per line. Guests count as the average customer.
    types = cfg["returns"]["customer_types"]
    rtype = sales["customer_id"].map(cust.accounts.set_index("customer_id")["return_type"]) \
        .fillna("guest").to_numpy()
    type_factor = pd.Series(rtype).map({**{t: v["return_factor"] for t, v in types.items()},
                                        "guest": 1.0}).to_numpy()
    cat_factor = sales["category"].map(world.categories.set_index("category")["return_factor"]) \
        .to_numpy()
    value = (sales["gross"] - sales["discount"]).to_numpy()
    kept_value = np.where(cancelled, 0.0, value)

    # full returners send back the whole order (all lines) most of the time
    is_full = rtype == "full"
    full_orders = sales.loc[is_full, "order_id"].unique()
    sent_back = full_orders[rng.random(len(full_orders)) < cfg["returns"]["full_return_order_share"]]
    full_return = is_full & sales["order_id"].isin(sent_back).to_numpy()

    single = ~is_full
    base = solve_return_base(kept_value[single], cat_factor[single] * type_factor[single],
                             kept_value[full_return].sum(), kept_value.sum(),
                             cfg["returns"]["value_share"])
    p = np.where(single, np.minimum(base * cat_factor * type_factor, 0.9), 0.0)
    returned = ~cancelled & (full_return | (rng.random(n) < p))

    # return lag: lognormal with the median and 95th percentile from config.yaml
    r = cfg["returns"]
    sigma = np.log(r["lag_p95_days"] / r["lag_median_days"]) / 1.645
    lag = np.maximum(np.round(rng.lognormal(np.log(r["lag_median_days"]), sigma, n)), 1)
    return_date = sales["movement_date"] + pd.to_timedelta(lag, unit="D")
    returned &= (return_date <= end).to_numpy()   # not in the extract yet

    def negative_copy(mask, line_type, dates):
        part = sales.loc[mask].copy()
        part["line_type"] = line_type
        part["qty"] = -part["qty"]
        part["gross"] = 0 - part["gross"]          # 0 - x, so a zero stays 0.0 and not -0.0
        part["discount"] = 0 - part["discount"]
        part["movement_date"] = dates[mask].to_numpy()
        return part

    lines = pd.concat([sales, negative_copy(cancelled, "CANCEL", cancel_date),
                       negative_copy(returned, "RETURN", return_date)], ignore_index=True)

    # cancel and return lines get new line numbers after the order's sale lines
    lines = lines.sort_values(["order_id", "movement_date", "line_type", "line_nr"],
                              key=lambda s: s.map({"SALE": 0, "CANCEL": 1, "RETURN": 2})
                              if s.name == "line_type" else s, ignore_index=True)
    lines["line_nr"] = lines.groupby("order_id").cumcount() + 1
    return lines, base


def build_baskets(cfg: dict, world: World, cal: DemandCalendar, cust: Customers) -> Baskets:
    rng = make_rng(cfg, STEP_BASKETS)
    orders = add_order_times(cfg, cust.orders, rng)
    orders["currency_code"] = orders["market_code"].map(
        world.markets.set_index("market_code")["currency_code"])
    sales = build_sale_lines(cfg, world, cal, orders, rng)
    lines, _ = build_returns(cfg, world, cust, sales, make_rng(cfg, STEP_RETURNS))
    return Baskets(orders=orders, lines=lines)


def to_eur(cfg: dict, world: World, b: Baskets) -> pd.DataFrame:
    """Lines with net value in EUR (local net value / monthly rate of the movement month)."""
    l = b.lines.merge(b.orders[["order_id", "market_code", "currency_code", "order_date"]],
                      on="order_id")
    fx = world.fx_rates.set_index(["currency_code", "month"])["rate_per_eur"]
    key = pd.MultiIndex.from_arrays([l["currency_code"],
                                     l["movement_date"].dt.to_period("M").dt.to_timestamp()])
    l["net_eur"] = (l["gross"] - l["discount"]).to_numpy() / fx.reindex(key).to_numpy()
    l["gross_eur"] = l["gross"].to_numpy() / fx.reindex(key).to_numpy()
    return l


def print_summary(cfg: dict, world: World, b: Baskets) -> None:
    l = to_eur(cfg, world, b)
    sale = l[l["line_type"] == "SALE"]
    basket = sale.groupby("order_id")["net_eur"].sum()
    print(f"orders {len(b.orders):,d}, lines {len(l):,d} "
          f"({l['line_type'].value_counts().to_dict()})")
    print(f"basket median EUR {basket.median():.2f} (target {cfg['self_check']['targets']['basket_median_eur']}), "
          f"mean EUR {basket.mean():.2f}")
    ret = l[l["line_type"] == "RETURN"]
    print(f"returned value share {-ret['net_eur'].sum() / sale['net_eur'].sum():.1%} "
          f"(target {cfg['returns']['value_share']:.0%})")
    lag = (ret["movement_date"] - ret["order_date"]).dt.days
    print(f"return lag median {lag.median():.0f} days, 95% within {lag.quantile(0.95):.0f} days")
    disc = sale[sale["discount"] > 0]
    print(f"discounted lines {len(disc) / len(sale):.0%}, "
          f"average depth {(disc['discount'] / disc['gross']).mean():.0%}")
    print("return rate by category (value):")
    by_cat = -ret.groupby("category")["net_eur"].sum() / sale.groupby("category")["net_eur"].sum()
    print(by_cat.sort_values(ascending=False).round(2).to_string())


if __name__ == "__main__":
    cfg = load_config()
    world = build_world(cfg)
    cal = build_demand_calendar(cfg, world)
    cust = build_customers(cfg, world, build_paid_media(cfg, world, cal))
    print_summary(cfg, world, build_baskets(cfg, world, cal, cust))
