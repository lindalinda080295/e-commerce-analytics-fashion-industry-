"""Steps 5, 6 and 7 of the generator: customer accounts and the days they buy.

Step 5, customer accounts:
    new buyers      registered 2024-2025, first purchase in the period. First purchase
                    days follow growth trend x demand index (calendar + paid media).
                    About 70% register on the day of the first purchase, the rest earlier.
    never order     registered 2024-2025, never buy (tier-1 non-buyers)
    older accounts  registered before 2024. Some are still active and buy in the period,
                    the others are legacy dormant.
    Every account also gets a profile (birth date for some, gender) and a subscription
    history (subscribe, unsubscribe, a few re-subscribed).

Step 6, first orders:
    each new buyer's first order: day, channel (web or app) and main category.
    The first channel and category change how often the customer comes back.

Step 7, repeat purchases (a BG/NBD-like process, simulated day by day):
    chance to buy today = own buying rate x demand index of the day x a short boost
    after each purchase. After each repeat purchase the customer stops for good with
    their own chance (beta distributed, lower for older accounts, which have already
    survived earlier purchases). Older accounts buy 1.7x as often.
    Then: split baskets (2 orders on the same day) and guest orders (customer_id 0).

Orders here are days and channels only. Items, prices and returns come in steps 8-9.

Quick check:  python -m generator.customers
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from generator.demand_calendar import build_demand_calendar
from generator.paid_media import PaidMedia, build_paid_media, to_matrix
from generator.settings import load_config, make_rng
from generator.world import World, build_world

STEP_ACCOUNTS, STEP_FIRST, STEP_REPEAT = 5, 6, 7


@dataclass
class Customers:
    accounts: pd.DataFrame
    orders: pd.DataFrame


def app_order_share(cfg: dict) -> float:
    """Share of orders on the app, from the session settings (app converts better)."""
    s = cfg["sessions"]
    app = s["app_share"] * s["app_conversion_factor"]
    return app / (app + 1 - s["app_share"])


def pick_cells(weights: np.ndarray, n: int, rng: np.random.Generator) -> tuple:
    """Draw n (market, day) cells with chance proportional to the weights."""
    flat = weights.ravel() / weights.sum()
    cells = rng.choice(flat.size, size=n, p=flat)
    return np.divmod(cells, weights.shape[1])


def random_dates(low: pd.Series, high: pd.Timestamp, u: np.ndarray) -> pd.Series:
    """Dates between low and high, at position u (0 to 1) of the way."""
    span = (high - low).dt.days.to_numpy()
    return low + pd.to_timedelta((u * span).astype(int), unit="D")


# ---------------------------------------------------------------------------
# Step 5: accounts
# ---------------------------------------------------------------------------
def build_profiles(cfg: dict, accounts: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Birth date (for some), gender and subscription history."""
    pr = cfg["customers"]["profile"]
    sub = cfg["customers"]["subscription"]
    end = pd.Timestamp(cfg["period"]["end"])
    n = len(accounts)
    created = accounts["creation_date"]

    # birth date filled for about 30%, age at registration around 34
    age = np.clip(rng.normal(pr["age_mean"], pr["age_sd"], n), *pr["age_range"])
    birth = created - pd.to_timedelta((age * 365.25).astype(int), unit="D")
    accounts["birth_date"] = birth.where(rng.random(n) < pr["birth_date_filled"])

    genders = list(pr["gender"])
    accounts["gender"] = rng.choice(genders, size=n, p=[pr["gender"][g] for g in genders])

    # subscribe at registration, or later, or never
    u = rng.random(n)
    later = pd.to_timedelta(rng.exponential(sub["subscribe_later_days_mean"], n).astype(int), unit="D")
    sub_date = pd.Series(pd.NaT, index=accounts.index, dtype="datetime64[ns]")
    at_reg = u < sub["subscribe_at_registration"]
    is_later = (u >= sub["subscribe_at_registration"]) & \
               (u < sub["subscribe_at_registration"] + sub["subscribe_later"])
    sub_date[at_reg] = created[at_reg]
    sub_date[is_later] = (created + later)[is_later]
    sub_date[sub_date > end] = pd.NaT

    # unsubscribe after a random time, if it falls inside the data
    years = rng.exponential(1 / sub["unsubscribe_per_year"], n)
    unsub = sub_date + pd.to_timedelta((years * 365.25).astype(int), unit="D")
    unsub[unsub > end] = pd.NaT

    # a few customers unsubscribed and later subscribed again: the extract only keeps
    # the last subscription date, so their unsubscribe date comes before it
    lo, hi = sub["resubscribe_gap_days"]
    first_gap = pd.to_timedelta(rng.integers(lo, hi + 1, n), unit="D")
    second_gap = pd.to_timedelta(rng.integers(lo, hi + 1, n), unit="D")
    resub_unsub = sub_date + first_gap
    resub_date = resub_unsub + second_gap
    chosen = sub_date.notna() & unsub.isna() & (rng.random(n) < sub["resubscribed_share"]) \
        & (resub_date <= end)
    sub_date[chosen] = resub_date[chosen]
    unsub[chosen] = resub_unsub[chosen]

    accounts["subscription_date"] = sub_date
    accounts["unsubscription_date"] = unsub
    return accounts


def first_category(cfg: dict, markets: np.ndarray, months: np.ndarray,
                   rng: np.random.Generator) -> np.ndarray:
    """Main category of a first order: demand x first-buyer weight x season x market mix."""
    cats = cfg["categories"]
    names = list(cats)
    tilt = cfg["market_mix_tilt"]
    out = np.empty(len(markets), dtype=object)
    for m in np.unique(markets):
        for month in range(1, 13):
            who = np.flatnonzero((markets == m) & (months == month))
            if len(who) == 0:
                continue
            w = np.array([
                c["demand_weight"] * c["first_buyer"]
                * cfg["season_profiles"][c["season"]][month - 1]
                * tilt.get(m, {}).get(c["season"], 1.0)
                for c in cats.values()
            ])
            out[who] = rng.choice(names, size=len(who), p=w / w.sum())
    return out


def build_accounts(cfg: dict, world: World, pm: PaidMedia) -> tuple:
    sc, cu = cfg["scale"], cfg["customers"]
    rng = make_rng(cfg, STEP_ACCOUNTS)
    markets = np.array(world.markets["market_code"])
    start = pd.Timestamp(cfg["period"]["start"])
    dates = pd.DatetimeIndex(sorted(pm.demand["date"].unique()))
    index = to_matrix(pm.demand, "demand_index", list(markets))
    share = np.array([cfg["markets"][m]["sales_share_2025"] for m in markets])[:, None]

    # where and when new accounts appear: market share x growth trend x demand index.
    # Markets launched in the period have no older accounts, so they get more new buyers.
    trend = cu["new_buyer_growth"] ** (np.arange(len(dates)) / 365.25)
    is_new_market = (world.markets["launch_date"] >= start).to_numpy()[:, None]
    weights = share * np.where(is_new_market, cu["new_market_weight"], 1.0) * trend * index

    # new buyers: first purchase cell
    m_i, d_i = pick_cells(weights, sc["new_buyers"], rng)
    new = pd.DataFrame({"market_code": markets[m_i], "first_order_date": dates[d_i],
                        "population": "new_buyer"})
    at_checkout = rng.random(len(new)) < cu["register_at_first_purchase"]
    lag = pd.to_timedelta(np.ceil(rng.exponential(
        cu["early_registration"]["days_before_first_purchase_mean"], len(new))), unit="D")
    launch = new["market_code"].map(world.markets.set_index("market_code")["launch_date"])
    earliest = launch.clip(lower=start)
    created = (new["first_order_date"] - lag.to_numpy()).where(~at_checkout, new["first_order_date"])
    new["creation_date"] = created.where(created >= earliest, earliest)
    new["registered_at_first_purchase"] = new["creation_date"] == new["first_order_date"]

    # never order: what is left of the non-buyer target after the full returners,
    # who are new buyers that send everything back (step 9)
    full_share = cfg["returns"]["customer_types"]["full"]["share"]
    n_never = sc["new_non_buyers"] - round(sc["new_buyers"] * full_share)
    m_i, d_i = pick_cells(weights, n_never, rng)
    never = pd.DataFrame({"market_code": markets[m_i], "creation_date": dates[d_i],
                          "population": "never_order"})

    # older accounts: the active ones are sized so about older_buyers of them buy in the
    # period (chance of at least one purchase in a gamma-Poisson process)
    years = len(dates) / 365.25
    yearly = cu["buying_rate_per_year"] * cu["older_account_factor"]
    shape = cu["buying_rate_shape"]
    p_buy = 1 - (1 + yearly * years / shape) ** -shape
    n_active = round(sc["older_buyers"] / p_buy)
    n_inactive = max(sc["legacy_dormant"] - (n_active - sc["older_buyers"]), 0)

    old_markets = world.markets[world.markets["launch_date"] < start]
    old_share = old_markets["market_code"].map(lambda m: cfg["markets"][m]["sales_share_2025"])
    old_share = (old_share / old_share.sum()).to_numpy()
    parts = []
    for n, population, skew in [(n_active, "older_active", 0.5), (n_inactive, "legacy_dormant", 1.0)]:
        pick = rng.choice(len(old_markets), size=n, p=old_share)
        launch = old_markets["launch_date"].to_numpy()[pick]
        low = pd.Series(np.maximum(launch, np.datetime64(f"{sc['first_account_year']}-01-01")))
        # active accounts lean towards recent registrations (u ^ 0.5 is closer to 1)
        created = random_dates(low, start - pd.Timedelta(days=1), rng.random(n) ** skew)
        parts.append(pd.DataFrame({"market_code": old_markets["market_code"].to_numpy()[pick],
                                   "creation_date": created, "population": population}))

    accounts = pd.concat([new, never, *parts], ignore_index=True)
    accounts["registered_at_first_purchase"] = accounts["registered_at_first_purchase"].fillna(False)
    accounts["engaged"] = rng.random(len(accounts)) < cu["engagement"]["engaged_share"]
    accounts = build_profiles(cfg, accounts, rng)
    return accounts, index, dates


# ---------------------------------------------------------------------------
# Step 6: first orders and buyer attributes
# ---------------------------------------------------------------------------
def add_buyer_attributes(cfg: dict, accounts: pd.DataFrame) -> pd.DataFrame:
    """First channel, first category, return type and buying rate of every buyer."""
    cu = cfg["customers"]
    rng = make_rng(cfg, STEP_FIRST)
    n = len(accounts)
    is_new = (accounts["population"] == "new_buyer").to_numpy()
    is_old = (accounts["population"] == "older_active").to_numpy()
    buyer = is_new | is_old

    accounts["first_channel"] = np.where(rng.random(n) < app_order_share(cfg), "app", "web")
    accounts["first_category"] = None
    new_idx = np.flatnonzero(is_new)
    accounts.loc[new_idx, "first_category"] = first_category(
        cfg, accounts["market_code"].to_numpy()[new_idx],
        accounts["first_order_date"].dt.month.to_numpy()[new_idx], rng)

    types = cfg["returns"]["customer_types"]
    names = list(types)
    accounts["return_type"] = rng.choice(names, size=n, p=[types[t]["share"] for t in names])

    # buying rate = base rate x customer differences (gamma) x known factors.
    # The factors are scaled so new buyers average the base rate and older buyers
    # average older_account_factor x the base rate.
    factor = (
        np.where(is_new & ~accounts["registered_at_first_purchase"].to_numpy(dtype=bool),
                 cu["early_registration"]["repeat_factor"], 1.0)
        * np.where(accounts["first_channel"] == "app", cu["app_first_buyer_repeat_factor"], 1.0)
        * accounts["first_category"].map(lambda c: cfg["categories"][c]["repeat"] if c else 1.0)
        * np.where(accounts["engaged"], cu["engagement"]["repeat_factor"], 1.0)
        * accounts["return_type"].map(lambda t: types[t]["repeat_factor"])
    ).to_numpy()
    factor[is_new] /= factor[is_new].mean()
    factor[is_old] *= cu["older_account_factor"] / factor[is_old].mean()
    shape = cu["buying_rate_shape"]
    rate = cu["buying_rate_per_year"] * rng.gamma(shape, 1 / shape, n) * factor
    accounts["buying_rate"] = np.where(buyer, rate, 0.0).round(4)
    for col in ["first_channel", "return_type"]:
        accounts[col] = accounts[col].where(buyer)
    return accounts


# ---------------------------------------------------------------------------
# Step 7: repeat purchases, split baskets, guest orders
# ---------------------------------------------------------------------------
def simulate_purchases(cfg: dict, accounts: pd.DataFrame, index: np.ndarray,
                       dates: pd.DatetimeIndex, rng: np.random.Generator) -> pd.DataFrame:
    """Day-by-day buying process for all buyers at once. Returns (row, day) per purchase."""
    cu = cfg["customers"]
    buyers = accounts.index[accounts["buying_rate"] > 0].to_numpy()
    market_pos = {m: i for i, m in enumerate(cfg["markets"])}
    m_i = accounts.loc[buyers, "market_code"].map(market_pos).to_numpy()
    is_old = (accounts.loc[buyers, "population"] == "older_active").to_numpy()
    first_day = np.where(is_old, -1, (accounts.loc[buyers, "first_order_date"] - dates[0]).dt.days
                         .fillna(-1).to_numpy().astype(int))
    daily_rate = accounts.loc[buyers, "buying_rate"].to_numpy() / 365.25

    boost = cu["post_purchase_boost"]
    # chance to stop after a repeat purchase, different per customer (beta distribution).
    # Older accounts have already survived earlier purchases, which lowers theirs.
    a = cu["stop_after_purchase"] * cu["stop_concentration"]
    b = (1 - cu["stop_after_purchase"]) * cu["stop_concentration"]
    stop = rng.beta(a, b + np.where(is_old, cu["older_past_purchases"], 0))
    last = np.where(is_old, -10 ** 6, first_day)   # last purchase day
    active = np.ones(len(buyers), dtype=bool)

    days_out, who_out = [], []
    for d in range(len(dates)):
        can = active & (first_day < d)
        since = d - last
        lift = 1 + (boost["start"] - 1) * 0.5 ** (since / boost["half_life_days"])
        p = daily_rate * index[m_i, d] * lift
        buy = can & (rng.random(len(buyers)) < p)
        if not buy.any():
            continue
        who = np.flatnonzero(buy)
        who_out.append(who)
        days_out.append(np.full(len(who), d))
        last[who] = d
        # chance to stop after a repeat purchase (older accounts: every purchase is a repeat)
        active[who[rng.random(len(who)) < stop[who]]] = False

    who = np.concatenate(who_out)
    return pd.DataFrame({"row": buyers[who], "day": np.concatenate(days_out)})


def build_orders(cfg: dict, accounts: pd.DataFrame, index: np.ndarray,
                 dates: pd.DatetimeIndex, world: World) -> tuple:
    cu = cfg["customers"]
    rng = make_rng(cfg, STEP_REPEAT)

    repeats = simulate_purchases(cfg, accounts, index, dates, rng)
    firsts = accounts.index[accounts["population"] == "new_buyer"]
    first_days = (accounts.loc[firsts, "first_order_date"] - dates[0]).dt.days.to_numpy()
    orders = pd.concat([
        pd.DataFrame({"row": firsts, "day": first_days, "is_first_order": True}),
        repeats.assign(is_first_order=False),
    ], ignore_index=True)

    # older active accounts that never bought become legacy dormant
    bought = accounts.index.isin(orders["row"])
    idle = (accounts["population"] == "older_active") & ~bought
    accounts.loc[idle, ["population", "buying_rate", "first_channel", "return_type"]] = \
        ["legacy_dormant", 0.0, None, None]
    accounts.loc[accounts["population"] == "older_active", "population"] = "older_buyer"

    # channel: repeat orders mostly on the first order's channel
    first_channel = accounts.loc[orders["row"], "first_channel"].to_numpy()
    other = np.where(first_channel == "app", "web", "app")
    keep = orders["is_first_order"].to_numpy() | (rng.random(len(orders)) < cu["same_channel_share"])
    orders["channel"] = np.where(keep, first_channel, other)
    orders["is_split_basket"] = False

    # split baskets: about 5% of buyers place a second order on one of their order days
    buyer_rows = orders["row"].unique()
    split_rows = rng.choice(buyer_rows, size=round(len(buyer_rows) * cu["split_basket_share"]),
                            replace=False)
    parents = orders[orders["row"].isin(split_rows)].groupby("row").sample(1, random_state=rng)
    orders = pd.concat([orders, parents.assign(is_first_order=False, is_split_basket=True)],
                       ignore_index=True)

    orders["customer_id"] = accounts.loc[orders["row"], "customer_id"].to_numpy()
    orders["market_code"] = accounts.loc[orders["row"], "market_code"].to_numpy()

    # guest orders: about 2% of all orders in every market, on busy days more
    markets = list(cfg["markets"])
    per_market = orders.groupby("market_code").size().reindex(markets).to_numpy()
    guest_share = cfg["guest_order_share"]
    guests = []
    for m_pos, (m, n_customer) in enumerate(zip(markets, per_market)):
        n = round(n_customer * guest_share / (1 - guest_share))
        w = index[m_pos] / index[m_pos].sum()
        guests.append(pd.DataFrame({"day": rng.choice(len(dates), size=n, p=w),
                                    "market_code": m}))
    guests = pd.concat(guests, ignore_index=True)
    guests["channel"] = np.where(rng.random(len(guests)) < app_order_share(cfg), "app", "web")
    orders = pd.concat([orders, guests.assign(customer_id=0, is_first_order=False,
                                              is_split_basket=False)], ignore_index=True)

    orders["order_date"] = dates[orders["day"].to_numpy()]
    orders["first_category"] = orders["row"].map(accounts["first_category"])
    orders.loc[~orders["is_first_order"], "first_category"] = None
    orders["sort"] = rng.random(len(orders))
    orders = orders.sort_values(["order_date", "sort"], ignore_index=True)
    orders.insert(0, "order_id", np.arange(5_000_001, 5_000_001 + len(orders)))
    orders = orders[["order_id", "customer_id", "market_code", "order_date", "channel",
                     "is_first_order", "is_split_basket", "first_category"]]

    # more older accounts stayed idle than expected: remove the surplus legacy dormant
    # accounts, like accounts deleted on request (so customer ids have small gaps)
    dormant = accounts.index[accounts["population"] == "legacy_dormant"]
    surplus = len(dormant) - cfg["scale"]["legacy_dormant"]
    if surplus > 0:
        accounts = accounts.drop(rng.choice(dormant, size=surplus, replace=False)) \
            .reset_index(drop=True)
    return accounts, orders


def build_customers(cfg: dict, world: World, pm: PaidMedia) -> Customers:
    accounts, index, dates = build_accounts(cfg, world, pm)

    # customer ids follow the registration order, like a real source system
    accounts["sort"] = make_rng(cfg, STEP_ACCOUNTS, part=1).random(len(accounts))
    accounts = accounts.sort_values(["creation_date", "sort"], ignore_index=True).drop(columns="sort")
    accounts.insert(0, "customer_id", np.arange(100_001, 100_001 + len(accounts)))

    accounts = add_buyer_attributes(cfg, accounts)
    accounts, orders = build_orders(cfg, accounts, index, dates, world)
    return Customers(accounts=accounts, orders=orders)


# ---------------------------------------------------------------------------
# Check
# ---------------------------------------------------------------------------
def buyer_stats(orders: pd.DataFrame) -> dict:
    """One-time buyer share and second purchase in week 1 (on separate days)."""
    o = orders[orders["customer_id"] > 0]
    days = o.drop_duplicates(["customer_id", "order_date"]).sort_values(["customer_id", "order_date"])
    n_days = days.groupby("customer_id").size()
    first = days[days["is_first_order"]].set_index("customer_id")["order_date"]
    second = days[~days["is_first_order"] & days["customer_id"].isin(first.index)] \
        .groupby("customer_id")["order_date"].min()
    gap = (second - first.reindex(second.index)).dt.days
    return {
        "one_time_buyer_share": (n_days == 1).mean(),
        "second_purchase_week_1": (gap <= 7).sum() / len(first),
        "orders_per_buyer": len(o) / o["customer_id"].nunique(),
    }


def print_summary(c: Customers, cfg: dict) -> None:
    a, o = c.accounts, c.orders
    t = cfg["self_check"]["targets"]
    sc = cfg["scale"]
    print("accounts by population (target):")
    counts = a["population"].value_counts()
    for pop, target in [("new_buyer", sc["new_buyers"]), ("older_buyer", sc["older_buyers"]),
                        ("never_order", sc["new_non_buyers"]), ("legacy_dormant", sc["legacy_dormant"])]:
        print(f"  {pop:15s} {counts.get(pop, 0):7,d}  ({target:,d})")

    by_year = o.groupby(o["order_date"].dt.year).size()
    stats = buyer_stats(o)
    print(f"\norders: {len(o):,d} ({t['orders']:,d}), by year {by_year.to_dict()}, "
          f"growth {by_year.iloc[-1] / by_year.iloc[0]:.2f} ({t['growth_2025_vs_2024']})")
    print(f"one-time buyers: {stats['one_time_buyer_share']:.1%} ({t['one_time_buyer_share']:.0%})")
    print(f"second purchase in week 1: {stats['second_purchase_week_1']:.1%} "
          f"({t['second_purchase_week_1']:.0%})")
    print(f"orders per buyer: {stats['orders_per_buyer']:.2f}")
    print(f"guest orders: {(o['customer_id'] == 0).mean():.1%}, "
          f"split basket orders: {o['is_split_basket'].sum():,d}, "
          f"app orders: {(o['channel'] == 'app').mean():.0%}")

    share_2025 = o[o["order_date"].dt.year == 2025].groupby("market_code").size()
    target = pd.Series({m: v["sales_share_2025"] for m, v in cfg["markets"].items()})
    print("\n2025 order share by market (target):")
    print(pd.DataFrame({"result": (share_2025 / share_2025.sum()).round(3), "target": target}).T
          .to_string())

    months = o.groupby(o["order_date"].dt.month).size()
    print("\nmonth index of orders (target):")
    print(pd.DataFrame({"result": (months / months.mean()).round(2).values,
                        "target": cfg["calendar"]["month"]}, index=range(1, 13)).T.to_string())

    subs = a["subscription_date"].notna()
    print(f"\nsubscribed: {subs.mean():.0%}, unsubscribed in the data: "
          f"{a['unsubscription_date'].notna().mean():.0%}, "
          f"unsubscribe before subscribe: {(a['unsubscription_date'] < a['subscription_date']).sum():,d}")
    print(f"birth date filled: {a['birth_date'].notna().mean():.0%}")


if __name__ == "__main__":
    cfg = load_config()
    world = build_world(cfg)
    pm = build_paid_media(cfg, world, build_demand_calendar(cfg, world))
    print_summary(build_customers(cfg, world, pm), cfg)
