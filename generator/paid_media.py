"""Steps 3 and 4 of the generator: paid media.

Step 3, planned spend per market, channel and day:
    The shop plans its net sales: a growth trend x the calendar multiplier, sized so
    the 8 markets have their 2025 shares and 2025 sells the target growth over 2024.
    Spend follows that plan for the next few days (so spend goes up before and during
    peaks), with some daily noise. This is why spend and sales correlate strongly
    without spend causing all of it.

Step 4, real effect of the spend on demand:
    Each channel has a carry-over (adstock with a half-life in days) and diminishing
    returns (effect grows with adstock ^ saturation_power). The size of each channel's
    effect is set so its true incremental return on spend matches config.yaml.
    The result is the demand index: calendar multiplier x paid media effect,
    scaled so it still averages about 1 over a year. Steps 5 and 7 use it.

Quick check:  python -m generator.paid_media
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from generator.demand_calendar import DemandCalendar, build_demand_calendar, fit_season
from generator.settings import load_config, make_rng
from generator.world import World, build_world

STEP_PLAN = 3


@dataclass
class PaidMedia:
    spend: pd.DataFrame    # market x day x channel
    demand: pd.DataFrame   # market x day: planned sales, paid lift, demand index
    growth_rate: float     # yearly growth rate of the plan, as exp(rate) per year


def to_matrix(daily: pd.DataFrame, column: str, markets: list) -> np.ndarray:
    """market x day table -> array with one row per market (in the given order)."""
    wide = daily.pivot(index="market_code", columns="date", values=column)
    return wide.loc[markets].to_numpy(dtype=float)


def plan_sales(cfg: dict, calendar: np.ndarray, dates: pd.DatetimeIndex,
               share: np.ndarray) -> tuple:
    """Planned net sales in EUR per market and day.

    planned sales = market level x exp(rate x years) x calendar multiplier.
    The market levels give the 2025 shares. The rate is searched so 2025 / 2024 equals
    the growth target, Ireland's short 2024 included.
    """
    total = cfg["self_check"]["targets"]["orders"] * cfg["paid_media"]["expected_net_order_eur"]
    growth = cfg["calendar"]["growth_2025_vs_2024"]
    first_year = dates.year == dates.year.min()
    last_year = dates.year == dates.year.max()
    sales_last_year = total * growth / (1 + growth)
    years = np.arange(len(dates)) / 365.25

    def plan(rate):
        base = np.exp(rate * years) * calendar
        level = share * sales_last_year / base[:, last_year].sum(axis=1, keepdims=True)
        return level * base

    low, high = -1.0, 3.0  # bisection: a higher rate gives a higher growth
    for _ in range(60):
        rate = (low + high) / 2
        p = plan(rate)
        if p[:, last_year].sum() / p[:, first_year].sum() < growth:
            low = rate
        else:
            high = rate
    return plan(rate), rate


def adstock(spend: np.ndarray, half_life: float) -> np.ndarray:
    """Carry-over: today's effect = today's spend + a share of yesterday's effect."""
    keep = 0.5 ** (1 / half_life)
    out = np.zeros_like(spend)
    out[..., 0] = spend[..., 0]
    for d in range(1, spend.shape[-1]):
        out[..., d] = spend[..., d] + keep * out[..., d - 1]
    return out


def build_paid_media(cfg: dict, world: World, cal: DemandCalendar) -> PaidMedia:
    pm = cfg["paid_media"]
    markets = list(world.markets["market_code"])
    share = np.array([cfg["markets"][m]["sales_share_2025"] for m in markets])[:, None]
    dates = pd.DatetimeIndex(sorted(cal.daily["date"].unique()))
    n_days = len(dates)

    calendar = to_matrix(cal.daily, "multiplier", markets)  # 0 before a market opens
    is_open = calendar > 0
    planned, rate = plan_sales(cfg, calendar, dates, share)

    # ---- step 3: spend follows the plan of today and the next lead_days days ----
    lead = pm["lead_days"]
    padded = np.pad(planned, ((0, 0), (0, lead)), mode="edge")
    ahead = np.mean([padded[:, k:k + n_days] for k in range(lead + 1)], axis=0)

    rng = make_rng(cfg, STEP_PLAN)
    channels = list(pm["channels"])
    sd = pm["daily_noise_sd"]
    spend = np.zeros((len(channels), len(markets), n_days))
    for c_i, c in enumerate(channels):
        noise = np.exp(rng.normal(-sd ** 2 / 2, sd, (len(markets), n_days)))  # averages 1
        spend[c_i] = pm["spend_share_of_net_sales"] * pm["channels"][c]["spend_share"] * ahead * noise
    spend *= is_open

    # ---- step 4: true effect, sized to each channel's incremental return on spend ----
    power = pm["saturation_power"]
    response = np.zeros_like(spend)
    for c_i, c in enumerate(channels):
        stock = adstock(spend[c_i], pm["channels"][c]["half_life_days"])
        typical = np.array([s[o].mean() for s, o in zip(stock, is_open)])[:, None]
        response[c_i] = (stock / typical) ** power

    # lift_c = size_c x response_c. Extra sales of channel c = planned x lift_c / (1 + total lift),
    # which has to equal incremental_roas x spend. Solved by correcting the size a few times.
    target = np.array([pm["channels"][c]["incremental_roas"] for c in channels])[:, None] \
        * spend.sum(axis=2)
    size = np.full((len(channels), len(markets), 1), 0.05)
    for _ in range(50):
        lift = size * response
        extra = (planned * lift / (1 + lift.sum(axis=0))).sum(axis=2)
        size *= (target / extra)[:, :, None]
    lift = (size * response).sum(axis=0)

    # demand index: weekday x season x holiday x campaign x paid effect.
    # Spend is highest at the peaks, so the paid effect makes peak months even bigger.
    # The season is fitted again with the paid effect included (as in step 2), so the
    # months stay on their targets, then each year is scaled to average 1.
    target = np.array(cfg["calendar"]["month"], dtype=float)
    other = np.ones_like(calendar)
    for col in ["weekday_factor", "holiday_factor", "campaign_factor"]:
        other *= to_matrix(cal.daily, col, markets)
    other *= 1 + lift
    # The shop grows during the year too, which makes December look bigger than January.
    # So the season is fitted on demand x growth trend, and the trend is left out again.
    trend = np.exp(rate * np.arange(n_days) / 365.25)
    index = np.zeros_like(other)
    for m_i in range(len(markets)):
        index[m_i] = fit_season(target, other[m_i] * trend, dates) * other[m_i]
        for year in np.unique(dates.year):
            in_year = dates.year == year
            index[m_i, in_year] /= index[m_i, in_year].mean()
    index *= is_open

    # ---- tables ----
    fx = world.fx_rates.set_index(["currency_code", "month"])["rate_per_eur"]
    currency = world.markets.set_index("market_code")["currency_code"]
    rows = []
    for c_i, c in enumerate(channels):
        for m_i, m in enumerate(markets):
            keep = is_open[m_i]
            months = dates[keep].to_period("M").to_timestamp()
            rate_fx = fx.loc[[(currency[m], mo) for mo in months]].to_numpy()
            rows.append(pd.DataFrame({
                "date": dates[keep],
                "market_code": m,
                "channel": c,
                "spend_eur": spend[c_i, m_i, keep].round(2),
                "spend_local": (spend[c_i, m_i, keep] * rate_fx).round(2),
            }))
    spend_table = pd.concat(rows, ignore_index=True).sort_values(
        ["date", "market_code", "channel"], ignore_index=True)

    demand = pd.DataFrame({
        "market_code": np.repeat(markets, n_days),
        "date": np.tile(dates, len(markets)),
        "planned_sales_eur": planned.ravel().round(2),
        "paid_lift": lift.ravel().round(6),
        "demand_index": index.ravel().round(6),
    })
    return PaidMedia(spend=spend_table, demand=demand, growth_rate=rate)


def print_summary(pm: PaidMedia, cfg: dict) -> None:
    s, d = pm.spend, pm.demand
    planned = d["planned_sales_eur"].sum()
    print(f"plan: growth rate {np.exp(pm.growth_rate):.3f}x a year, "
          f"planned net sales EUR {planned / 1e6:.2f}M over the period")
    print(f"spend: EUR {s['spend_eur'].sum() / 1e6:.2f}M = "
          f"{s['spend_eur'].sum() / planned:.1%} of planned net sales")
    print("spend share by channel:",
          (s.groupby("channel")["spend_eur"].sum() / s["spend_eur"].sum()).round(3).to_dict())

    # share of planned sales that only exists because of paid media
    incremental = (d["planned_sales_eur"] * d["paid_lift"] / (1 + d["paid_lift"])).sum()
    print(f"sales caused by paid media: {incremental / planned:.1%} of planned net sales")

    es = s[(s["market_code"] == "ES") & s["date"].between("2025-11-20", "2025-12-06")]
    daily = es.groupby("date")["spend_eur"].sum().round(0)
    dd = d[(d["market_code"] == "ES") & d["date"].between("2025-11-20", "2025-12-06")]
    print("\nSpain around Black Friday 2025 (spend goes up before the peak):")
    print(pd.DataFrame({"spend_eur": daily.values,
                        "demand_index": dd["demand_index"].round(2).values},
                       index=daily.index.strftime("%a %d %b")).T.to_string())

    print("\nyearly average demand index:")
    print(d[d["demand_index"] > 0].pivot_table(index="market_code", columns=d["date"].dt.year,
                                               values="demand_index").round(3).T.to_string())
    print(f"\nrows: spend {len(s)}, demand {len(d)}")


if __name__ == "__main__":
    cfg = load_config()
    world = build_world(cfg)
    print_summary(build_paid_media(cfg, world, build_demand_calendar(cfg, world)), cfg)
