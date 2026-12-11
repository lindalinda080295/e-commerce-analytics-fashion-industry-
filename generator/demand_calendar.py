"""Step 2 of the generator: the calendar multiplier.

One number per market and day that says how busy the day is compared with an
average day of that year:

    multiplier = weekday x season x holiday x campaign

It averages 1 over each year, so the customer steps can use it directly:
chance to buy on a day = own buying rate x multiplier of that day.

How the parts are made:
    weekday   the 7 values from config.yaml
    holiday   1 + the market's holiday effect on its public holidays
    campaign  1 + price part + attention part on campaign days, plus the effects
              around campaigns: the day before a sale, the dip after Black Friday,
              and the days after a free shipping weekend (sales borrowed from them)
    season    a smooth yearly curve. The month targets in config.yaml already include
              the campaigns, so the curve is adjusted until weekday x season x holiday
              x campaign lands on the targets. That way campaigns are not counted twice.

Valentine's Day and back to school only lift some product groups. The `groups`
table keeps the campaign effect and discount per group and day for step 8, and the
shop-wide campaign factor is the average over the groups, weighted by their demand.

There is no randomness in this step. Quick check:  python -m generator.demand_calendar
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from generator.settings import load_config
from generator.world import World, build_world

STEP = 2


@dataclass
class DemandCalendar:
    daily: pd.DataFrame   # market x day
    groups: pd.DataFrame  # market x day x product group


def price_lift(depth: np.ndarray, pe: dict) -> np.ndarray:
    """Price part of a campaign: grows with the discount depth, flattens after the knee."""
    knee = pe["knee_depth"]
    return (pe["slope_before_knee"] * np.minimum(depth, knee)
            + pe["slope_after_knee"] * np.maximum(depth - knee, 0))


def daily_depth(f: dict, avg: float, n_days: int) -> np.ndarray:
    """Discount depth for each day of a campaign.

    Sales that get deeper over time go up in a straight line around the campaign's
    average depth, staying inside the family's range. Other campaigns keep one depth.
    """
    if not f.get("deepens"):
        return np.full(n_days, avg)
    lo, hi = f["depth"]
    half_width = min(avg - lo, hi - avg)
    return np.linspace(avg - half_width, avg + half_width, n_days)


def season_curve(anchors: np.ndarray, dates: pd.DatetimeIndex) -> np.ndarray:
    """Smooth yearly curve through 12 monthly values placed in the middle of each month."""
    days_in_year = np.where(dates.is_leap_year, 366, 365)
    position = (dates.dayofyear.values - 0.5) / days_in_year * 12
    return np.interp(position, np.arange(12) + 0.5, anchors, period=12)


def month_index(values: np.ndarray, dates: pd.DatetimeIndex) -> np.ndarray:
    """Average day of each month divided by the average of the 12 months."""
    month = dates.month.values - 1
    means = np.bincount(month, weights=values, minlength=12) / np.bincount(month, minlength=12)
    return means / means.mean()


def fit_season(target: np.ndarray, other: np.ndarray, dates: pd.DatetimeIndex,
               rounds: int = 50) -> np.ndarray:
    """Season curve so that season x other lands on the month targets.

    Starts with the targets themselves and corrects each month by
    target / result until they match.
    """
    anchors = target.copy()
    for _ in range(rounds):
        result = month_index(season_curve(anchors, dates) * other, dates)
        anchors *= target / result
    return season_curve(anchors, dates)


def campaign_effects(cfg: dict, campaigns: pd.DataFrame, dates: pd.DatetimeIndex,
                     groups: list) -> dict:
    """Campaign effects of one market, as arrays over the days of the period."""
    n = len(dates)
    families = cfg["campaigns"]["families"]
    pe = cfg["campaigns"]["price_effect"]
    before_sale = families["day_before_sale"]

    lift = np.zeros((len(groups), n))       # price part + attention part, per group
    depth = np.zeros((len(groups), n))      # discount depth, per group
    around = np.ones(n)                     # effects around campaigns, all groups
    campaign_id = np.full(n, "", dtype=object)
    family = np.full(n, "", dtype=object)
    around_event = np.full(n, "", dtype=object)

    def mark_around(i: int, factor: float, event: str) -> None:
        if 0 <= i < n and family[i] == "":
            around[i] *= factor
            around_event[i] = event

    for c in campaigns.itertuples():
        f = families[c.family]
        first = (c.start_date - dates[0]).days
        days = (c.end_date - c.start_date).days + 1
        idx = np.arange(first, first + days)

        d = daily_depth(f, c.discount_depth, days)
        if "attention_week_1" in f:
            attention = np.where(np.arange(days) < 7, f["attention_week_1"], f["attention_later"])
        else:
            attention = np.full(days, f["attention"])

        for g_i, g in enumerate(groups):
            if g in f.get("groups", groups):
                lift[g_i, idx] = price_lift(d, pe) + attention
                depth[g_i, idx] = d.round(2)
        campaign_id[idx] = c.campaign_id
        family[idx] = c.family

    # effects around campaigns, only on days without a campaign of their own
    for c in campaigns.itertuples():
        f = families[c.family]
        first = (c.start_date - dates[0]).days
        last = (c.end_date - dates[0]).days

        if c.family in before_sale["before"]:
            mark_around(first - 1, 1 + before_sale["attention"], "day_before_sale")

        if "dip_after" in f:
            for k in range(f["dip_days"][0], f["dip_days"][1] + 1):
                mark_around(first + k, 1 + f["dip_after"], f"{c.family}_dip")

        if "borrowed_share" in f:
            # the extra sales borrowed from the next days, spread evenly over them
            days = last - first + 1
            payback = f["borrowed_share"] * f["attention"] * days / f["borrowed_days"]
            for k in range(1, f["borrowed_days"] + 1):
                mark_around(last + k, 1 - payback, f"{c.family}_payback")

    return {"lift": lift, "depth": depth, "around": around, "campaign_id": campaign_id,
            "family": family, "around_event": around_event}


def build_demand_calendar(cfg: dict, world: World) -> DemandCalendar:
    dates = pd.date_range(cfg["period"]["start"], cfg["period"]["end"], freq="D")
    cal = cfg["calendar"]
    weekday = np.array(cal["weekday"])[dates.dayofweek]
    target = np.array(cal["month"], dtype=float)

    # demand share of each product group, from the category weights
    group_share = world.categories.groupby("group", sort=False)["demand_weight"].sum()
    groups = list(group_share.index)
    share = group_share.values[:, None]

    daily_parts, group_parts = [], []
    for market in world.markets.itertuples():
        code = market.market_code

        hol_dates = world.holidays.loc[world.holidays["country"] == code, "date"]
        is_holiday = dates.isin(hol_dates)
        holiday = np.where(is_holiday, 1 + cal["holiday_effect"][code], 1.0)

        effects = campaign_effects(cfg, world.campaigns[world.campaigns["market_code"] == code],
                                   dates, groups)
        group_factor = (1 + effects["lift"]) * effects["around"]
        campaign = (share * group_factor).sum(axis=0) / share.sum()

        # season fitted per market, then scaled so each year averages 1.
        # The whole year counts, even before Ireland's launch, so Ireland's
        # first months keep their normal season level.
        other = weekday * holiday * campaign
        season = fit_season(target, other, dates)
        for year in np.unique(dates.year):
            in_year = dates.year == year
            season[in_year] /= (season * other)[in_year].mean()

        is_open = dates >= market.launch_date
        daily_parts.append(pd.DataFrame({
            "market_code": code,
            "date": dates,
            "is_open": is_open,
            "weekday_factor": weekday,
            "season_factor": season.round(6),
            "holiday_factor": holiday,
            "campaign_factor": campaign.round(6),
            "multiplier": np.where(is_open, season * other, 0.0).round(6),
            "is_holiday": is_holiday,
            "campaign_id": effects["campaign_id"],
            "family": effects["family"],
            "discount_depth": effects["depth"].max(axis=0),
            "around_event": effects["around_event"],
        }))

        for g_i, g in enumerate(groups):
            group_parts.append(pd.DataFrame({
                "market_code": code,
                "date": dates,
                "group": g,
                "campaign_factor": group_factor[g_i].round(6),
                "discount_depth": effects["depth"][g_i],
            }))

    return DemandCalendar(
        daily=pd.concat(daily_parts, ignore_index=True),
        groups=pd.concat(group_parts, ignore_index=True),
    )


def print_summary(cal: DemandCalendar, cfg: dict) -> None:
    """Short check of step 2, printed only."""
    d = cal.daily
    full_year = d.assign(value=d["season_factor"] * d["weekday_factor"]
                         * d["holiday_factor"] * d["campaign_factor"])

    print("average multiplier per year (whole year, so Ireland too):")
    print(full_year.pivot_table(index="market_code", columns=d["date"].dt.year,
                                values="value", aggfunc="mean").round(3).to_string())

    print("\nmonth index (Spain) against the target:")
    es = full_year[full_year["market_code"] == "ES"]
    result = month_index(es["value"].values, pd.DatetimeIndex(es["date"]))
    months = pd.DataFrame({"target": cfg["calendar"]["month"], "result": result.round(3)},
                          index=pd.date_range("2025-01-01", periods=12, freq="MS").strftime("%b"))
    print(months.T.to_string())

    worst = 0.0
    for code, m in full_year.groupby("market_code"):
        res = month_index(m["value"].values, pd.DatetimeIndex(m["date"]))
        worst = max(worst, np.abs(res - cfg["calendar"]["month"]).max())
    print(f"largest month gap in any market: {worst:.4f}")

    open_days = d[d["is_open"]]
    wd = open_days.groupby(open_days["date"].dt.dayofweek)["multiplier"].mean()
    print("\nweekday index after campaigns and holidays (Mon to Sun):",
          (wd / wd.mean()).round(3).tolist(), "\n  config:", cfg["calendar"]["weekday"])

    def show(code, start, end):
        rows = d[(d["market_code"] == code) & d["date"].between(start, end)]
        print(rows[["date", "multiplier", "campaign_factor", "family", "discount_depth",
                    "around_event"]].to_string(index=False))

    print("\nSpain around Black Friday 2025:")
    show("ES", "2025-11-25", "2025-12-05")
    print("\nSpain at the start of the winter sale 2025 (deeper over time):")
    show("ES", "2024-12-30", "2025-01-10")

    g = cal.groups
    val = g[(g["market_code"] == "ES") & (g["date"] == "2025-02-11")]
    print("\nValentine's Day campaign by group, Spain 11 Feb 2025:")
    print(val[["group", "campaign_factor", "discount_depth"]].to_string(index=False))

    print(f"\nrows: daily {len(d)}, groups {len(g)}")


if __name__ == "__main__":
    cfg = load_config()
    print_summary(build_demand_calendar(cfg, build_world(cfg)), cfg)
