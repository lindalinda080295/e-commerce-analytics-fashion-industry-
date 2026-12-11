# Generator design 

The generator plays the role of the shop's source system. It writes raw tables that look like a real e-commerce extract, including its quirks, and it follows a small set of behaviour settings (seasonality, campaign lifts, buying process and so on), described below.

All values marked *target* are **invented**. They were chosen to sit within typical public ranges for online fashion retail and are not taken from any company's data. The shop is a simulated, apparel-led online fashion retailer.

## 1. Scope

- **Own channels only:** the shop's website and app in 8 country markets. Marketplaces (Amazon-type platforms) and partner accounts are left out.
- **Period:** orders, sessions, emails and paid media all cover 1 Jan 2024 to 31 Dec 2025.

## 2. Scale


| Population                                                        | Customers    | Note                                                                 |
| ----------------------------------------------------------------- | ------------ | -------------------------------------------------------------------- |
| Buyers in 2024-2025, registered 2024-2025                         | about 60,000 | *target*                                                             |
| Buyers in 2024-2025, registered before 2024                       | about 40,000 | older accounts, repeat more                                          |
| Registered 2024-2025, no kept purchase                            | about 40,000 | never ordered, returned everything, cancelled only, still onboarding |
| Legacy dormant (registered before 2024, no purchase in 2024-2025) | about 25,000 | kept small on purpose                                                |
| No creation date                                                  | about 1,000  | data quality case                                                    |


| Table                                       | Rows (*target*) |
| ------------------------------------------- | --------------- |
| orders                                      | about 200,000   |
| order lines (sale, return and cancel lines) | about 500,000   |
| sessions                                    | about 2,300,000 |
| email rows                                  | about 3,000,000 |

## 3. Markets


| Market         | Currency | Share of 2025 sales (*target*) | Note                               |
| -------------- | -------- | ------------------------------ | ---------------------------------- |
| Spain          | EUR      | about 35%                      | home market                        |
| France         | EUR      | about 15%                      |                                    |
| Germany        | EUR      | about 13%                      |                                    |
| Italy          | EUR      | about 12%                      |                                    |
| United Kingdom | GBP      | about 9%                       |                                    |
| Portugal       | EUR      | about 8%                       |                                    |
| Poland         | PLN      | about 5%                       |                                    |
| Ireland        | EUR      | about 3%                       | launched 1 Sep 2024, short history |

- **Anonymous orders:** about 2% of orders in each market have `customer_id = 0` (guest checkout).
- **Currency:** order amounts are stored in the market's local currency. Base prices and unit costs are in EUR. GBP and PLN shelf prices are the EUR base price converted and rounded to price points (for example €49.99 becomes £44.99), fixed per year. A monthly exchange-rate table converts everything back to EUR.
- **Real exchange rates:** the rates are not invented. On every run the generator calls the European Central Bank (ECB) Data API for the monthly average GBP and PLN rates of the period and writes them to `fx_rates`. Past ECB rates do not change, so every run gets the same numbers. The generator needs an internet connection for this.

## 4. Raw tables (source system)


| Table         | Grain                       | Main columns                                                                                                                  | Quirks built in                                                                                            |
| ------------- | --------------------------- | ----------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| `customers`   | account                     | customer_id, creation_date, country, birth_date, gender, subscription_date, unsubscription_date                               | birth date filled for about 30%, some missing creation dates, unsubscribe before subscribe (re-subscribed) |
| `orders`      | order line, header repeated | order_id, order_ts (text), customer_id (0 = anonymous), market_code, currency_code, channel (web, app), origin                | header repeated on every line                                                                              |
| `order_lines` | line                        | order_id, line_nr, sku, line_type (SALE, RETURN, CANCEL), qty, gross, discount, movement_date                                 | amounts in local currency, returns and cancellations stored as negative lines, returns booked days later   |
| `products`    | SKU                         | sku, category, subcategory, base_price (EUR), unit_cost (EUR), launch_date                                                    | about 1,200 SKUs in 18 categories                                                                          |
| `markets`     | market                      | market_code, country, currency_code, launch_date                                                                              | Ireland launched late (short history)                                                                      |
| `fx_rates`    | currency × month           | month, currency_code, rate_per_eur                                                                                            | real ECB monthly averages, quoted as currency units per 1 EUR, so local amounts are divided by it          |
| `sessions`    | session                     | session_id, customer_id (empty if not logged in), session_ts, market_code, platform, traffic_channel, added_to_cart, order_id | about 30% of orders without a tracked session                                                              |
| `emails`      | customer × send            | customer_id, send_date, email_type, delivered, opened, clicked                                                                | only to subscribers, opens unreliable (automatic opens)                                                    |
| `campaigns`   | market × campaign          | campaign_id, market_code, family, name, start_date, end_date, discount_depth                                                  | a few inverted windows, one family mixing two kinds of campaign                                            |
| `paid_media`  | market × day × channel    | date, market_code, channel, spend (local currency)                                                                            | spend raised before peaks (follows demand)                                                                 |
| `holidays`    | country × day              | country, date, name                                                                                                           | real public holidays from the Python package `holidays` (national lists, England for the UK)                |

## 5. Behaviours built in

### Calendar and sales

- **Growth:** 2025 sells about 40% more than 2024 (*target*). Part of the growth comes from Ireland (from September 2024) and part from more customers in existing markets.
- **Weekly pattern:** Monday about +8%, Saturday about -12% (*target*).
- **Yearly pattern:** November about 1.6× an average month, December about 1.5×, February about 0.7× (*target*).
- **Category seasonality:** each category has its own yearly profile on top of the shop-wide pattern. For example, outerwear peaks October to January, swimwear May to July, and bags and accessories peak before gifting dates. The category mix also differs by market: the UK and Ireland buy more outerwear, the south more summer categories.
- **Holidays:** sales go up on holidays in the UK, Ireland and Germany, and down in France and Italy. Holidays in Spain, Portugal and Poland have no effect on sales (they are still in the `holidays` table).

### Campaigns and discounts

Every campaign has its own planned **discount depth** (average discount on the campaign's items), which varies between campaigns and years. The lift of a campaign is the sum of two parts:

- a **price part** that grows with the discount depth and flattens beyond about 30% (deeper discounts add little extra volume)
- an **attention part** per family (communication, urgency), independent of the price

So the analysis can separate "the discount sold more" from "the campaign sold more".


| Family            | Discount depth (*target*) | Lift against a comparable normal day (*target*) | Shape                                              |
| ----------------- | ------------------------- | ----------------------------------------------- | -------------------------------------------------- |
| Winter sale       | 30-50%                    | about +60% in week 1, then about +10%           | January, about 4 weeks, deeper over time           |
| Summer sale       | 30-50%                    | about +60% in week 1, then about +10%           | late June to July, about 4 weeks, deeper over time |
| Clearance         | 50-70%                    | about +25%                                      | end of season (February, August), 1-2 weeks        |
| Black Friday      | 25-35%                    | about +350%                                     | 4 days, followed by about -15% on days +4 to +6    |
| Free shipping     | 0%                        | about +18%                                      | weekend, partly borrowed from the next days        |
| Gifting deadline  | 0-10%                     | about +12%                                      | a few days before Christmas                        |
| Valentine's Day   | 0-10%                     | about +8%, bags and accessories only            | about 5 days before 14 Feb                         |
| Back to school    | 0-15%                     | about +6%, apparel and bags only                | late August to mid September                       |
| Capsule drop      | 0%                        | about 0% (not different from zero)              | 1-3 days                                           |
| Day before a sale | 0%                        | about -40%                                      | customers wait                                     |

### Paid media

- **Channels:** paid search, paid social, display, affiliate. Spend share about 45%, 30%, 15% and 10% (*target*). Total spend is about 8% of net sales (*target*).
- **Spend follows demand:** spend is raised before expected peaks, so spend and sales correlate strongly without spend causing all of it. A plain regression of sales on spend overstates the effect, on purpose.
- **Response per channel:** each channel has a carry-over effect (half-life about 1 day for search, 3 for social, 5 for display, 2 for affiliate) and diminishing returns at higher spend. True incremental return on spend at average spend levels: search about 4, affiliate about 3, social about 2, display about 0.8 (*target*).
- **Attribution is not the same:** the ROAS KPI in the plan uses last-click attribution from `traffic_channel` in sessions. It will differ from the true incremental return above, which is a lesson in itself.
- **Sessions follow spend:** paid sessions in `sessions` scale with the channel's spend in that market. Organic, direct, email and referral sessions do not.

### Funnel

- **Add to cart:** about 12% of sessions add something to the cart, and about 50% of those end in an order (*target*). Every session linked to an order has `added_to_cart = true`.
- **Conversion:** about 6% of sessions convert. That is higher than real fashion retail (2-3%) because the session table is kept at about 2.3M rows.
- **Platform:** app sessions convert better than web sessions.

### Margin

- **Unit cost:** about 35-55% of the base price depending on category (*target*). Apparel and bags carry the highest margin, basics the lowest.
- **Discounts cut margin directly:** margin rates are measured on the original price. An item with a cost of 45% of its original price, sold at 30% off, keeps 70 - 45 = 25% of the original price as margin (instead of 55% at full price). Discount response flattens beyond about 30%: deeper discounts add little volume but keep costing margin.
- **Returns:** returned items are restocked at cost, so a return cancels both the revenue and the cost of the line.

### Customers

- **Buying process:** each customer has a buying rate while active and a chance to stop after each repeat purchase (BG/NBD-like, *target* about 0.9 purchases a year while active, about 30% chance to stop after a purchase). Campaign days raise everyone's chance to buy, so the steady-rate assumption is broken on purpose.
- **After tuning (step 13):** to make the one-time buyer share, the week-1 chance, the order count and the 2025 growth land together, the base buying rate in `config.yaml` is 0.58 instead of 0.9 (a short boost after each purchase adds the rest). The chance to stop differs by customer (beta distribution, average 30%, like the real BG/NBD model), and older accounts have a lower chance because they have already survived earlier purchases. Without this, older accounts would halve their orders from 2024 to 2025 and the shop could not grow 40%.
- **Simulation:** a customer's chance to buy on a given day = their own buying rate × the market's calendar and campaign multiplier for that day, where the multiplier averages 1 over the year. That way the shop-level seasonality targets and the customer-level buying process stay consistent.
- **One-time buyers:** about 65% of buyers buy on one day only (*target*).
- **Second purchase timing:** highest chance in week 1 after the first order (about 3% that week), fading after about 2 months.
- **Registration timing:** about 70% register on the day of the first purchase and repeat least. Customers who registered earlier repeat more. Older accounts (before 2024) repeat about 1.7 times as often.
- **Channel and category:** app first buyers repeat more than web first buyers. Basics first buyers (t-shirts, underwear) repeat most, dresses bring the most first buyers but repeat less.
- **Email:** clickers repeat much more (partly selection: engaged customers click). Emails are sent across the whole period, Jan 2024 to Dec 2025.
- **Same-day orders:** about 5% of buyers place 2 orders on the same day, almost always within minutes, same channel (split baskets).

### Baskets and returns

- **Basket:** mostly 1-3 items, median about €45 per order.
- **Discounts:** the depth comes from the campaign (see above). Repeat buyers buy deeper discounts.
- **Returns:** about 28% of gross value returned over all orders. Dresses and apparel highest. Most customers return nothing, partial returners keep most and repeat most, full returners are mostly one-order customers. A small group of repeated returners.
- **Return lag:** half of the returned value booked within about 9 days, 95% within about 30 days.

## 6. Simulation order

The generator builds the data in this order. Each step only uses what the steps before it produced, so every behaviour in section 5 has one clear place in the code.


| Step                         | What is created                                                                                                                                                                                                                                                                                                                                           | Uses          |
| ---------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------- |
| 1. World                     | markets with launch dates, currencies, monthly exchange rates, products (category, base price, unit cost), holidays, campaign calendar per market with discount depth                                                                                                                                                                                     | settings, ECB API |
| 2. Calendar multiplier       | one number per market and day: weekday × yearly season × holiday × campaign (price part + attention part, including the dip after Black Friday and the day before a sale). Scaled so it averages 1 over a year                                                                                                                                         | step 1        |
| 3. Planned paid media        | spend per market, channel and day. It follows the expected demand (the calendar multiplier a few days ahead), plus noise                                                                                                                                                                                                                                  | step 2        |
| 4. Paid media effect         | extra demand per day from each channel: carry-over (half-life per channel) and diminishing returns at high spend                                                                                                                                                                                                                                          | step 3        |
| 5. Customer accounts         | older accounts (registered before 2024, some buy in 2024-2025, the rest legacy dormant). New registrations per market and day = base level × growth trend × calendar multiplier + paid media effect. About 70% register on the day of their first purchase                                                                                              | steps 2, 4    |
| 6. First orders              | the first purchase of each new buyer. Registered accounts that never buy become the tier-1 non-buyers (never ordered, returned everything, cancelled only, still onboarding)                                                                                                                                                                              | step 5        |
| 7. Repeat purchases          | each buyer's chance to buy on a day = own buying rate × calendar multiplier × a short boost after each purchase (fading over about 3-4 weeks). After each repeat purchase a chance to stop. Older accounts have a higher buying rate                                                                                                                    | steps 2, 6    |
| 8. Baskets                   | per order: number of items, category (by market and season), SKU, price in local currency (price points), discount from the campaign's depth (deeper for repeat buyers). About 5% split baskets, about 2% guest checkout                                                                                                                                  | steps 1, 6, 7 |
| 9. Cancellations and returns | per line, by category and customer type. Return dates from the return-lag distribution. Stored as separate negative lines, so order lines include sale, return and cancel lines                                                                                                                                                                           | step 8        |
| 10. Sessions                 | one session for about 70% of orders, plus non-buying sessions by traffic channel (paid sessions scale with that day's spend), with`added_to_cart` set so about 12% of sessions add to cart and about 50% of those order. App and web                                                                                                                      | steps 3, 8    |
| 11. Emails                   | subscribers get a send about every 2-3 weeks, plus extra sends before campaigns. Engaged customers open and click more, and some opens are automatic                                                                                                                                                                                                      | steps 1, 5    |
| 12. Write raw tables         | the tables of section 4 with their quirks: repeated order header, text timestamps, negative return lines, local currency, missing birth dates, a few inverted campaign windows                                                                                                                                                                            | all steps     |
| 13. Self-check               | the generator prints a short summary (one-time buyer share, orders, week-1 chance, return rate, 2025 growth, conversion) next to the*target* values. If one is far off, the base rates in `config.yaml` are adjusted and the generator is run again. This is only a check of the generator, the summary is not saved and is never used to evaluate models | all steps     |

**Why step 13 is needed:** the behaviours pull against each other. The boost after a purchase (for the week-1 peak) and the higher buying rate of older accounts both lower the share of one-time buyers and raise the number of orders. A quick test of the buying process with these settings gave 66% one-time buyers and 2.1% week-1 chance without the boost, and 65% and 3.8% with a strong boost, so the boost and the base rate have to be tuned until all targets land together.

## 7. Generator settings

All *target* values above, plus the random seed, are kept in one settings file, `generator/config.yaml`. The same seed and settings always produce the same data. The settings are only used to generate the data. Models are evaluated with standard time-series train/test validation (see `docs/project_plan.md`), not against these settings.

## 8. Forecast targets supported

- Orders and net sales (booking date: sales on the order date, returns on the return date) per market per day.
- Units per category × market per week (category mix differs by market and season).

## 9. Left out on purpose

- Marketplaces and partner accounts (not own channels).
- Stock and stock-outs, shipping fees, site speed, product reviews.
- Randomised experiments: targeted actions are proposed as tests, not simulated.
- SKU-level forecasting.
