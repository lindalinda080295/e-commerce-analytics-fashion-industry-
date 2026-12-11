"""Step 1 of the generator: the world the shop lives in.

Builds everything that does not depend on customers:
    markets        8 markets with currency and launch date
    fx_rates       real monthly exchange rates from the ECB API
    categories     the category settings as a table (used by later steps, not a raw table)
    products       1,200 SKUs with base price, unit cost and launch date
    shelf_prices   price of each SKU in each currency and year (GBP and PLN price points)
    holidays       real public holidays from the "holidays" package
    campaigns      campaign calendar per market, each campaign with its discount depth

The tables are clean here. Raw quirks (text timestamps, inverted campaign windows,
the mixed "Promo" family) are added in step 12, when the raw files are written.

Quick check:  python -m generator.world
"""

import io
import math
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, timedelta

import holidays as holidays_lib
import numpy as np
import pandas as pd

from generator.settings import load_config, make_rng

STEP = 1

FAMILY_LABELS = {
    "winter_sale": "Winter sale",
    "summer_sale": "Summer sale",
    "clearance": "Clearance",
    "black_friday": "Black Friday",
    "free_shipping": "Free shipping weekend",
    "gifting_deadline": "Gifting deadline",
    "valentines": "Valentine's Day",
    "back_to_school": "Back to school",
    "capsule_drop": "Capsule drop",
}


@dataclass
class World:
    markets: pd.DataFrame
    fx_rates: pd.DataFrame
    categories: pd.DataFrame
    products: pd.DataFrame
    shelf_prices: pd.DataFrame
    holidays: pd.DataFrame
    campaigns: pd.DataFrame


# ---------------------------------------------------------------------------
# Markets
# ---------------------------------------------------------------------------
def build_markets(cfg: dict) -> pd.DataFrame:
    rows = [
        {
            "market_code": code,
            "country": m["country"],
            "currency_code": m["currency"],
            "launch_date": pd.Timestamp(m["launch_date"]),
        }
        for code, m in cfg["markets"].items()
    ]
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Exchange rates (real, ECB Data API)
# ---------------------------------------------------------------------------
def fetch_fx_rates(cfg: dict, markets: pd.DataFrame) -> pd.DataFrame:
    """Monthly average rates from the ECB, as currency units per 1 EUR.

    EUR rows with rate 1 are added, so every order finds its rate with one join.
    """
    start, end = cfg["period"]["start"], cfg["period"]["end"]
    foreign = sorted(set(markets["currency_code"]) - {"EUR"})
    url = cfg["fx_source"]["url"].format(
        currencies="+".join(foreign), start=f"{start:%Y-%m}", end=f"{end:%Y-%m}"
    )
    try:
        with urllib.request.urlopen(url, timeout=cfg["fx_source"]["timeout_seconds"]) as resp:
            text = resp.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError) as err:
        raise RuntimeError(
            f"Could not reach the ECB API ({err}). "
            "The generator needs an internet connection for the exchange rates."
        ) from err

    ecb = pd.read_csv(io.StringIO(text), usecols=["TIME_PERIOD", "CURRENCY", "OBS_VALUE"])
    fx = pd.DataFrame({
        "month": pd.to_datetime(ecb["TIME_PERIOD"] + "-01"),
        "currency_code": ecb["CURRENCY"],
        "rate_per_eur": ecb["OBS_VALUE"].round(6),
    })

    # every foreign currency must have every month of the period
    months = pd.date_range(start, end, freq="MS")
    for currency in foreign:
        got = set(fx.loc[fx["currency_code"] == currency, "month"])
        missing = [f"{m:%Y-%m}" for m in months if m not in got]
        if missing:
            raise ValueError(f"ECB API returned no {currency} rate for: {', '.join(missing)}")

    eur = pd.DataFrame({"month": months, "currency_code": "EUR", "rate_per_eur": 1.0})
    fx = pd.concat([eur, fx], ignore_index=True)
    return fx.sort_values(["currency_code", "month"], ignore_index=True)


# ---------------------------------------------------------------------------
# Categories and products
# ---------------------------------------------------------------------------
def build_categories(cfg: dict) -> pd.DataFrame:
    """The category settings from config.yaml as one table, for the later steps."""
    rows = []
    for name, c in cfg["categories"].items():
        rows.append({
            "category": name,
            "group": c["group"],
            "skus": c["skus"],
            "price_low": c["price"][0],
            "price_high": c["price"][1],
            "cost_share": c["cost_share"],
            "demand_weight": c["demand_weight"],
            "season": c["season"],
            "return_factor": c["return_factor"],
            "first_buyer": c["first_buyer"],
            "repeat": c["repeat"],
        })
    return pd.DataFrame(rows)


def build_products(cfg: dict, rng: np.random.Generator) -> pd.DataFrame:
    first = cfg["launch_dates"]["first"]
    span_days = (cfg["launch_dates"]["last"] - first).days

    parts = []
    for category, c in cfg["categories"].items():
        n = c["skus"]
        low, high = c["price"]

        # whole euros between the two ends of the range, every price ends in .99
        base_price = rng.integers(int(low), int(high) + 1, size=n) + 0.99

        # cost share around the category value, kept inside the design range of 35-55%
        cost_share = np.clip(rng.normal(c["cost_share"], cfg["cost_share_sd"], n), 0.35, 0.55)

        # SKUs split evenly over the subcategories, in random order
        subcategory = rng.permutation(np.resize(cfg["subcategories"][category], n))

        # launch dates spread evenly over the window, plus a little randomness
        offsets = ((np.arange(n) + rng.random(n)) / n * span_days).astype(int)
        launch_date = pd.Timestamp(first) + pd.to_timedelta(rng.permutation(offsets), unit="D")

        parts.append(pd.DataFrame({
            "category": category,
            "subcategory": subcategory,
            "base_price": base_price.round(2),
            "unit_cost": (base_price * cost_share).round(2),
            "launch_date": launch_date,
        }))

    products = pd.concat(parts, ignore_index=True)

    # SKU codes in random order, so the code does not give away the category
    products = products.iloc[rng.permutation(len(products))].reset_index(drop=True)
    products.insert(0, "sku", [f"SK{100001 + i}" for i in range(len(products))])
    return products


def to_price_point(value: float, steps: list) -> float:
    """Round up to the price step, minus 0.01 (for example 42.49 -> 44.99 with step 5)."""
    for s in steps:
        if s["below"] is None or value < s["below"]:
            return round(math.ceil(value / s["step"]) * s["step"] - 0.01, 2)
    raise ValueError("price_point_steps needs a last step with below: null")


def build_shelf_prices(cfg: dict, products: pd.DataFrame, fx_rates: pd.DataFrame) -> pd.DataFrame:
    """Price of every SKU in every currency, fixed per year.

    EUR prices are the base price. GBP and PLN prices are the base price times the
    yearly average rate, rounded to local price points.
    """
    fx = fx_rates.assign(year=fx_rates["month"].dt.year)
    yearly_rate = fx.groupby(["currency_code", "year"])["rate_per_eur"].mean()

    parts = []
    for (currency, year), rate in yearly_rate.items():
        if currency == "EUR":
            price = products["base_price"]
        else:
            steps = cfg["currencies"][currency]["price_point_steps"]
            price = (products["base_price"] * rate).map(lambda v: to_price_point(v, steps))
        parts.append(pd.DataFrame({
            "sku": products["sku"],
            "currency_code": currency,
            "year": year,
            "shelf_price": price,
        }))
    return pd.concat(parts, ignore_index=True)


# ---------------------------------------------------------------------------
# Holidays (real, "holidays" package)
# ---------------------------------------------------------------------------
def build_holidays(cfg: dict) -> pd.DataFrame:
    start, end = cfg["period"]["start"], cfg["period"]["end"]
    source = cfg["calendar"]["holiday_source"]
    years = list(range(start.year, end.year + 1))

    rows = []
    for code in cfg["markets"]:
        found = holidays_lib.country_holidays(
            code,
            subdiv=source["subdivisions"].get(code),
            years=years,
            language=source["language"],
        )
        rows += [{"country": code, "date": d, "name": name} for d, name in found.items()]

    hol = pd.DataFrame(rows)
    hol["date"] = pd.to_datetime(hol["date"])
    hol = hol[(hol["date"] >= pd.Timestamp(start)) & (hol["date"] <= pd.Timestamp(end))]
    return hol.sort_values(["country", "date"], ignore_index=True)


# ---------------------------------------------------------------------------
# Campaign calendar
# ---------------------------------------------------------------------------
def black_friday(year: int) -> date:
    """The Friday after the 4th Thursday of November."""
    nov_1 = date(year, 11, 1)
    first_thursday = nov_1 + timedelta(days=(3 - nov_1.weekday()) % 7)
    return first_thursday + timedelta(weeks=3, days=1)


def month_day(year: int, text: str) -> date:
    """'01-02' -> 2 January of that year."""
    month, day = (int(x) for x in text.split("-"))
    return date(year, month, day)


def fixed_windows(family: str, f: dict, year: int, rng: np.random.Generator) -> list:
    """Start and end dates of a family with planned dates (the same in every market)."""
    if family == "black_friday":
        start = black_friday(year)
        return [(start, start + timedelta(days=f["length_days"] - 1))]
    if "starts" in f:  # clearance: several starts a year, random length
        lo, hi = f["length_days"]
        windows = []
        for s in f["starts"]:
            start = month_day(year, s)
            windows.append((start, start + timedelta(days=int(rng.integers(lo, hi + 1)) - 1)))
        return windows
    if "start" in f and "end" in f:
        return [(month_day(year, f["start"]), month_day(year, f["end"]))]
    if "start" in f:
        start = month_day(year, f["start"])
        return [(start, start + timedelta(days=f["length_days"] - 1))]
    if "end" in f:
        end = month_day(year, f["end"])
        return [(end - timedelta(days=f["length_days"] - 1), end)]
    raise ValueError(f"campaign family {family} has no dates in config.yaml")


def is_random_family(f: dict) -> bool:
    """Free shipping and capsule drops get random dates per market."""
    return "weekends_per_year" in f or "per_year" in f


def days_between(start: date, end: date) -> set:
    return {start + timedelta(days=i) for i in range((end - start).days + 1)}


def random_windows(f: dict, first_day: date, last_day: date, taken: set,
                   gap: int, rng: np.random.Generator) -> list:
    """Random campaign dates between first_day and last_day, away from other campaigns.

    The number of campaigns is scaled to the part of the year the market is open
    (Ireland opened in September 2024, so it gets fewer in 2024).
    """
    year_days = (date(first_day.year, 12, 31) - date(first_day.year, 1, 1)).days + 1
    open_share = ((last_day - first_day).days + 1) / year_days

    if "weekends_per_year" in f:
        wanted = round(f["weekends_per_year"] * open_share)
        candidates = sorted(d for d in days_between(first_day, last_day) if d.weekday() == 5)
        lengths = None  # Saturday + Sunday
    else:
        wanted = round(f["per_year"] * open_share)
        candidates = sorted(days_between(first_day, last_day))
        lengths = f["length_days"]

    windows = []
    for i in rng.permutation(len(candidates)):
        if len(windows) == wanted:
            break
        start = candidates[i]
        length = 2 if lengths is None else int(rng.integers(lengths[0], lengths[1] + 1))
        end = start + timedelta(days=length - 1)
        if end > last_day:
            continue
        # keep the gap to every other campaign
        if days_between(start - timedelta(days=gap), end + timedelta(days=gap)) & taken:
            continue
        windows.append((start, end))
        taken |= days_between(start, end)
    return windows


def build_campaigns(cfg: dict, markets: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Campaign calendar per market (grain: market x campaign).

    Families with planned dates run on the same dates in every market. Free shipping
    and capsule drops get random dates per market. Each campaign draws its own
    discount depth from its family's range, so depth varies by market and year.
    The day before a sale is not a campaign, step 2 handles it.
    """
    start, end = cfg["period"]["start"], cfg["period"]["end"]
    families = {k: v for k, v in cfg["campaigns"]["families"].items() if k in FAMILY_LABELS}
    gap = cfg["campaigns"]["min_gap_days"]

    # planned dates, decided once for all markets
    planned = {
        (family, year): fixed_windows(family, f, year, rng)
        for year in range(start.year, end.year + 1)
        for family, f in families.items()
        if not is_random_family(f)
    }

    rows = []
    for market in markets.itertuples():
        launch = market.launch_date.date()
        for year in range(start.year, end.year + 1):
            first_day = max(date(year, 1, 1), start, launch)
            last_day = min(date(year, 12, 31), end)
            if first_day > last_day:
                continue

            windows = []
            for family, f in families.items():
                if not is_random_family(f):
                    windows += [(family, s, e) for s, e in planned[(family, year)] if s >= first_day]

            taken = set()
            for _, s, e in windows:
                taken |= days_between(s, e)
            for family, f in families.items():
                if is_random_family(f):
                    found = random_windows(f, first_day, last_day, taken, gap, rng)
                    windows += [(family, s, e) for s, e in found]

            for family, s, e in windows:
                lo, hi = families[family]["depth"]
                rows.append({
                    "market_code": market.market_code,
                    "family": family,
                    "start_date": pd.Timestamp(s),
                    "end_date": pd.Timestamp(e),
                    "discount_depth": round(float(rng.uniform(lo, hi)), 2),
                })

    camp = pd.DataFrame(rows).sort_values(["start_date", "market_code", "family"], ignore_index=True)
    camp.insert(0, "campaign_id", [f"CMP{i + 1:04d}" for i in range(len(camp))])
    camp.insert(3, "name", campaign_names(camp))
    return camp


def campaign_names(camp: pd.DataFrame) -> list:
    """For example 'Winter sale 2024', 'Clearance August 2025', 'Capsule drop 2025 #3'."""
    year = camp["start_date"].dt.year
    number = camp.groupby(["market_code", "family", year]).cumcount() + 1
    names = []
    for row, y, n in zip(camp.itertuples(), year, number):
        label = FAMILY_LABELS[row.family]
        if row.family == "clearance":
            names.append(f"{label} {row.start_date:%B} {y}")
        elif row.family in ("free_shipping", "capsule_drop"):
            names.append(f"{label} {y} #{n}")
        else:
            names.append(f"{label} {y}")
    return names


# ---------------------------------------------------------------------------
# Step 1
# ---------------------------------------------------------------------------
def build_world(cfg: dict) -> World:
    markets = build_markets(cfg)
    fx_rates = fetch_fx_rates(cfg, markets)
    products = build_products(cfg, make_rng(cfg, STEP, part=1))
    return World(
        markets=markets,
        fx_rates=fx_rates,
        categories=build_categories(cfg),
        products=products,
        shelf_prices=build_shelf_prices(cfg, products, fx_rates),
        holidays=build_holidays(cfg),
        campaigns=build_campaigns(cfg, markets, make_rng(cfg, STEP, part=2)),
    )


def print_summary(world: World) -> None:
    """Short check of step 1, printed only."""
    w = world
    print(f"markets: {len(w.markets)}")
    print(f"fx_rates: {len(w.fx_rates)} rows")
    print(w.fx_rates.groupby("currency_code")["rate_per_eur"].agg(["min", "mean", "max"]).round(4))

    p = w.products
    margin = 1 - p["unit_cost"] / p["base_price"]
    print(f"\nproducts: {len(p)} SKUs in {p['category'].nunique()} categories, "
          f"base price median EUR {p['base_price'].median():.2f}, "
          f"margin at full price {margin.min():.0%} to {margin.max():.0%}")
    print(f"on sale on 1 Jan 2024: {(p['launch_date'] <= '2024-01-01').sum()} SKUs, "
          f"smallest category then: "
          f"{(p[p['launch_date'] <= '2024-01-01'].groupby('category').size().min())} SKUs")

    sku = p.iloc[0]["sku"]
    example = w.shelf_prices[w.shelf_prices["sku"] == sku].pivot(
        index="year", columns="currency_code", values="shelf_price")
    print(f"\nshelf prices of {sku}:\n{example}")

    print(f"\nholidays: {len(w.holidays)} rows")
    print(w.holidays.groupby("country").size().to_string())

    c = w.campaigns
    print(f"\ncampaigns: {len(c)} rows")
    print(c.groupby("family").agg(
        campaigns=("campaign_id", "size"),
        depth_min=("discount_depth", "min"),
        depth_max=("discount_depth", "max"),
    ).to_string())

    # no market should have two campaigns on the same day
    clashes = 0
    for _, m in c.groupby("market_code"):
        days = [d for s, e in zip(m["start_date"], m["end_date"]) for d in pd.date_range(s, e)]
        clashes += len(days) - len(set(days))
    print(f"days with two campaigns in one market: {clashes}")
    print(f"\n{c[c['market_code'] == 'IE'].head(6).to_string(index=False)}")


if __name__ == "__main__":
    print_summary(build_world(load_config()))
