"""Run the whole generator: steps 1-13, raw files to data/raw/, self-check printed.

    .venv/bin/python -m generator.run

Needs an internet connection (exchange rates from the ECB API).
Same seed and settings in generator/config.yaml = same data.
"""

import time
import warnings

from generator.baskets import build_baskets
from generator.customers import build_customers
from generator.demand_calendar import build_demand_calendar
from generator.paid_media import build_paid_media
from generator.self_check import net_sales_months, print_self_check, self_check
from generator.settings import load_config
from generator.traffic import build_emails, build_sessions
from generator.world import build_world
from generator.write_raw import raw_tables, write_raw


def main() -> None:
    warnings.filterwarnings("ignore", category=FutureWarning)
    started = time.time()

    def done(what: str) -> None:
        print(f"[{time.time() - started:5.1f}s] {what}")

    cfg = load_config()
    world = build_world(cfg)
    done("step 1   world: markets, exchange rates (ECB), products, holidays, campaigns")
    cal = build_demand_calendar(cfg, world)
    done("step 2   calendar multiplier")
    pm = build_paid_media(cfg, world, cal)
    done("step 3-4 paid media spend and effect")
    cust = build_customers(cfg, world, pm)
    done("step 5-7 accounts, first orders, repeat purchases")
    b = build_baskets(cfg, world, cal, cust)
    done("step 8-9 baskets, cancellations, returns")
    sessions = build_sessions(cfg, world, pm, cust, b)
    emails = build_emails(cfg, world, cust)
    done("step 10-11 sessions and emails")

    tables = raw_tables(cfg, world, pm, cust, b, sessions, emails)
    out = write_raw(cfg, tables)
    done(f"step 12  raw files written to {out}")
    for name, df in tables.items():
        print(f"           {name:12s} {len(df):>10,d} rows")

    print("\nstep 13  self-check (printed only, not saved)\n")
    print_self_check(self_check(cfg, world, pm, cust, b, sessions, emails))
    print("\nmonth index of net sales by booking date (information, Jan to Dec):")
    print("  ", net_sales_months(cfg, world, b).tolist())


if __name__ == "__main__":
    main()
