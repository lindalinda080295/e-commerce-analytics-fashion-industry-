"""Steps 10 and 11 of the generator: sessions and emails (kept simple on purpose).

Step 10, sessions:
    About 70% of orders get the session they came from: started a few minutes before
    the order, same platform, added to cart. Sessions without an order are added until
    about 6% of all sessions convert. Where and how they arrive: paid channels follow
    that day's spend in the market, the other channels follow the market's planned sales.
    The add-to-cart flag and the app share of the other sessions are set so the totals
    hit config.yaml. Some visitors without an order are logged in.

Step 11, emails:
    Every subscriber gets the market's newsletter (every 2-3 weeks), a campaign email
    the day before some campaigns, and a welcome email when subscribing. Engaged
    customers open and click more. Some opens are automatic (no real reader).

Quick check:  python -m generator.traffic
"""

import numpy as np
import pandas as pd

from generator.baskets import Baskets, build_baskets, random_times
from generator.customers import Customers, build_customers
from generator.demand_calendar import build_demand_calendar
from generator.paid_media import PaidMedia, build_paid_media
from generator.settings import load_config, make_rng
from generator.world import World, build_world

STEP_SESSIONS, STEP_EMAILS = 10, 11


# ---------------------------------------------------------------------------
# Step 10: sessions
# ---------------------------------------------------------------------------
def channel_weights(cfg: dict, pm: PaidMedia, markets: list, dates: pd.DatetimeIndex) -> np.ndarray:
    """Expected sessions per (market, day, traffic channel), scaled to the channel shares."""
    channels = list(cfg["sessions"]["traffic_channels"])
    planned = pm.demand.pivot(index="market_code", columns="date", values="planned_sales_eur") \
        .loc[markets].to_numpy()
    spend = pm.spend.pivot_table(index=["market_code", "date"], columns="channel",
                                 values="spend_eur", fill_value=0.0)
    full = pd.MultiIndex.from_product([markets, dates], names=["market_code", "date"])
    spend = spend.reindex(full, fill_value=0.0)

    w = np.zeros((len(markets), len(dates), len(channels)))
    for c_i, c in enumerate(channels):
        if c in spend.columns:   # paid channel: follows its own spend
            base = spend[c].to_numpy().reshape(len(markets), len(dates))
        else:                    # other channels: follow the planned sales
            base = planned
        w[:, :, c_i] = base / base.sum() * cfg["sessions"]["traffic_channels"][c]
    return w


def build_sessions(cfg: dict, world: World, pm: PaidMedia, cust: Customers,
                   b: Baskets) -> pd.DataFrame:
    s = cfg["sessions"]
    rng = make_rng(cfg, STEP_SESSIONS)
    start = pd.Timestamp(cfg["period"]["start"])
    dates = pd.date_range(start, cfg["period"]["end"], freq="D")
    markets = list(world.markets["market_code"])
    channels = np.array(list(s["traffic_channels"]))
    w = channel_weights(cfg, pm, markets, dates)

    # sessions that led to an order
    o = b.orders[rng.random(len(b.orders)) >= s["orders_without_session"]]
    m_i = o["market_code"].map({m: i for i, m in enumerate(markets)}).to_numpy()
    d_i = (o["order_date"] - start).dt.days.to_numpy()
    cell = w[m_i, d_i]
    cdf = np.cumsum(cell, axis=1) / cell.sum(axis=1, keepdims=True)
    ch = (cdf < rng.random(len(o))[:, None]).sum(axis=1)
    lo, hi = s["minutes_before_order"]
    with_order = pd.DataFrame({
        "customer_id": o["customer_id"].replace(0, np.nan).to_numpy(),
        "session_ts": o["order_ts"] - pd.to_timedelta(rng.integers(lo * 60, hi * 60 + 1, len(o)), unit="s"),
        "market_code": o["market_code"].to_numpy(),
        "platform": o["channel"].to_numpy(),
        "traffic_channel": channels[np.minimum(ch, len(channels) - 1)],
        "added_to_cart": True,
        "order_id": o["order_id"].to_numpy(),
    })

    # sessions without an order, so that about 6% of all sessions convert
    n_total = round(len(o) / (s["add_to_cart_rate"] * s["cart_to_order_rate"]))
    n_other = n_total - len(o)
    flat = w.ravel() / w.sum()
    pick = rng.choice(flat.size, size=n_other, p=flat)
    m_i, rest = np.divmod(pick, len(dates) * len(channels))
    d_i, ch = np.divmod(rest, len(channels))

    app_orders = (with_order["platform"] == "app").sum()
    app_share = (s["app_share"] * n_total - app_orders) / n_other
    cart_share = (s["add_to_cart_rate"] * n_total - len(o)) / n_other

    # logged-in visitors: a random account of that market created before the day
    customer = np.full(n_other, np.nan)
    logged_in = rng.random(n_other) < s["logged_in_share"]
    acc = cust.accounts.sort_values("creation_date")
    for m_pos, m in enumerate(markets):
        ids = acc.loc[acc["market_code"] == m, "customer_id"].to_numpy()
        created = acc.loc[acc["market_code"] == m, "creation_date"].to_numpy()
        who = np.flatnonzero(logged_in & (m_i == m_pos))
        n_known = np.searchsorted(created, dates.to_numpy()[d_i[who]], side="right")
        ok = n_known > 0
        customer[who[ok]] = ids[(rng.random(ok.sum()) * n_known[ok]).astype(int)]

    other = pd.DataFrame({
        "customer_id": customer,
        "session_ts": dates[d_i] + pd.to_timedelta(random_times(cfg, n_other, rng), unit="s"),
        "market_code": np.array(markets)[m_i],
        "platform": np.where(rng.random(n_other) < app_share, "app", "web"),
        "traffic_channel": channels[ch],
        "added_to_cart": rng.random(n_other) < cart_share,
        "order_id": np.nan,
    })

    sessions = pd.concat([with_order, other], ignore_index=True).sort_values("session_ts",
                                                                            ignore_index=True)
    sessions.insert(0, "session_id", np.arange(10_000_001, 10_000_001 + len(sessions)))
    sessions["customer_id"] = sessions["customer_id"].astype("Int64")
    sessions["order_id"] = sessions["order_id"].astype("Int64")
    return sessions


# ---------------------------------------------------------------------------
# Step 11: emails
# ---------------------------------------------------------------------------
def send_calendar(cfg: dict, world: World, market: str, rng: np.random.Generator) -> pd.DataFrame:
    """Newsletter and campaign send dates of one market."""
    e = cfg["emails"]
    start, end = pd.Timestamp(cfg["period"]["start"]), pd.Timestamp(cfg["period"]["end"])
    lo, hi = e["newsletter_every_days"]
    days, d = [], start + pd.Timedelta(days=int(rng.integers(0, lo)))
    while d <= end:
        days.append(d)
        d += pd.Timedelta(days=int(rng.integers(lo, hi + 1)))
    news = pd.DataFrame({"send_date": days, "email_type": "newsletter"})

    c = world.campaigns
    c = c[(c["market_code"] == market) & c["family"].isin(e["campaign_send_families"])]
    camp = pd.DataFrame({"send_date": c["start_date"] - pd.Timedelta(days=e["campaign_send_days_before"]),
                         "email_type": "campaign"})
    sends = pd.concat([news, camp], ignore_index=True)
    return sends[sends["send_date"].between(start, end)].sort_values("send_date", ignore_index=True)


def build_emails(cfg: dict, world: World, cust: Customers) -> pd.DataFrame:
    e = cfg["emails"]
    rng = make_rng(cfg, STEP_EMAILS)
    start, end = pd.Timestamp(cfg["period"]["start"]), pd.Timestamp(cfg["period"]["end"])
    a = cust.accounts[cust.accounts["subscription_date"].notna()]

    # subscribed from the subscription date until the day before unsubscribing.
    # Re-subscribed customers (unsubscribe date before subscribe date) are subscribed now.
    sub = a["subscription_date"]
    unsub = a["unsubscription_date"]
    stop = (unsub - pd.Timedelta(days=1)).where(unsub > sub, end).fillna(end)

    parts = []
    for m in world.markets["market_code"]:
        sends = send_calendar(cfg, world, m, rng)
        who = a["market_code"].to_numpy() == m
        first = np.searchsorted(sends["send_date"].to_numpy(), sub[who].to_numpy(), side="left")
        last = np.searchsorted(sends["send_date"].to_numpy(), stop[who].to_numpy(), side="right")
        count = np.maximum(last - first, 0)
        cust_rows = np.repeat(np.flatnonzero(who), count)
        offsets = np.arange(count.sum()) - np.repeat(np.cumsum(count) - count, count)
        send_rows = np.repeat(first, count) + offsets
        parts.append(pd.DataFrame({
            "row": cust_rows,
            "send_date": sends["send_date"].to_numpy()[send_rows],
            "email_type": sends["email_type"].to_numpy()[send_rows],
        }))

    welcome = pd.DataFrame({"row": np.arange(len(a)), "send_date": sub.to_numpy(),
                            "email_type": "welcome"})
    welcome = welcome[welcome["send_date"].between(start, end)]
    emails = pd.concat(parts + [welcome], ignore_index=True)

    engaged = a["engaged"].to_numpy()[emails["row"].to_numpy()]
    n = len(emails)
    delivered = rng.random(n) < e["delivered_rate"]
    real_open = delivered & (rng.random(n) < np.where(engaged, e["open_rate"]["engaged"],
                                                      e["open_rate"]["normal"]))
    auto_open = delivered & ~real_open & (rng.random(n) < e["automatic_open_rate"])
    clicked = real_open & (rng.random(n) < np.where(engaged, e["click_rate_after_open"]["engaged"],
                                                    e["click_rate_after_open"]["normal"]))
    emails["customer_id"] = a["customer_id"].to_numpy()[emails["row"].to_numpy()]
    emails["delivered"] = delivered
    emails["opened"] = real_open | auto_open
    emails["clicked"] = clicked
    return emails.drop(columns="row").sort_values(["send_date", "customer_id"], ignore_index=True)[
        ["customer_id", "send_date", "email_type", "delivered", "opened", "clicked"]]


def print_summary(cfg: dict, sessions: pd.DataFrame, emails: pd.DataFrame) -> None:
    t = cfg["self_check"]["targets"]
    s = sessions
    print(f"sessions {len(s):,d} (target {t['sessions']:,d}), "
          f"converting {s['order_id'].notna().mean():.1%}, add to cart {s['added_to_cart'].mean():.1%}, "
          f"cart to order {s['order_id'].notna().sum() / s['added_to_cart'].sum():.0%}")
    conv = s.groupby("platform")["order_id"].apply(lambda x: x.notna().mean())
    print(f"app share {(s['platform'] == 'app').mean():.0%}, conversion app {conv['app']:.1%} "
          f"web {conv['web']:.1%}, logged in {s['customer_id'].notna().mean():.0%}")
    print("traffic channels:", s["traffic_channel"].value_counts(normalize=True).round(3).to_dict())
    print(f"\nemails {len(emails):,d} (target {t['email_rows']:,d}): "
          f"{emails['email_type'].value_counts().to_dict()}")
    print(f"delivered {emails['delivered'].mean():.0%}, opened {emails['opened'].mean():.0%}, "
          f"clicked {emails['clicked'].mean():.1%}")


if __name__ == "__main__":
    cfg = load_config()
    world = build_world(cfg)
    cal = build_demand_calendar(cfg, world)
    pm = build_paid_media(cfg, world, cal)
    cust = build_customers(cfg, world, pm)
    b = build_baskets(cfg, world, cal, cust)
    print_summary(cfg, build_sessions(cfg, world, pm, cust, b), build_emails(cfg, world, cust))
