# Project brief

This brief fixes the business questions, the KPI definitions and the decision behind each forecast. Every later phase follows it. When a model or a notebook has to choose how to count something, the rule is here.

## 1. The shop

- **Who:** a simulated, apparel-led online fashion retailer that sells on its own website and app only. Marketplaces and partner accounts are not part of the business.
- **What:** about 1,200 products in 18 categories, from dresses and outerwear to basics, bags and accessories.
- **Where:** 8 country markets. Spain is the home market, followed by France, Germany, Italy, the United Kingdom, Portugal, Poland and Ireland. Ireland launched on 1 Sep 2024, so it has a short history. The UK pays in GBP, Poland in PLN, the other markets in EUR.
- **When:** the analysis covers 1 Jan 2024 to 31 Dec 2025.
- **Data:** the data is **synthetic**. A generator plays the role of the shop's source system and writes customers, orders, order lines, products, sessions, emails, campaigns, paid media, exchange rates and holidays. Its settings are invented (see `docs/generator_design.md`). No real company data is used.

## 2. Business questions

The project answers 5 questions. Each one belongs to a team and supports a decision. They follow the order of the analysis: first the customers, then what moves sales, then the campaigns, the actions and finally the forecast.


| # | Goal                          | Business question                                                                                                                                          | Team                                  | Decision it supports                                                                 |
| - | ----------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------- | ------------------------------------------------------------------------------------ |
| 1 | Know our customers            | Which groups of customers do we have, how do they buy, and how much is each group worth over time?                                                         | CRM                                   | which customers to treat differently, and how much it is worth spending to keep them |
| 2 | Find what moves sales         | When sales go up or down, what caused it: more visitors, better conversion, bigger baskets, paid media, discounts or emails?                               | Marketing                             | where to put the next euro                                                           |
| 3 | Measure seasons and campaigns | How does demand change through the year in each category, and which campaigns still pay off after their discount cost and the quiet days that follow them? | Marketing                             | which campaigns to repeat, change or drop, and when to run them                      |
| 4 | Turn segments into actions    | What should each customer group receive, and how do we test that it works before rolling it out?                                                           | CRM                                   | which actions to launch first                                                        |
| 5 | Forecast demand for planning  | How much will we sell per market and category in the coming days, weeks and months, and how sure are we?                                                   | Operations, buying and stock, finance | staff, stock and budget                                                              |

**Why the forecast uses what the shop already knows:** a forecast built on past sales alone can only repeat the past. The shop already knows a lot about the coming weeks: the campaign calendar, the planned discounts, holidays and the planned paid media spend. Goal 5 uses this information. It also has to work with only 2 years of history and with a market that opened in the middle of the period (Ireland).

## 3. Stakeholders


| Team                  | Goals   | What they need                                                                                                           |
| --------------------- | ------- | ------------------------------------------------------------------------------------------------------------------------ |
| Marketing             | 2, 3, 5 | what really drives sales, the true effect of each campaign and channel, and a sales forecast to set the marketing budget |
| CRM                   | 1, 4    | customer groups with their value, and an action with a test design for each group                                        |
| Buying and stock      | 5       | expected units per category and market, to order the right stock                                                         |
| Operations (dispatch) | 5       | how busy each day will be, to plan staff and the warehouse workflow                                                      |
| Finance               | 5       | expected sales for the next months, to decide how much budget each department gets                                       |

## 4. KPI definitions

### Counting rules


| Rule                | Decision                                                                                                                                                                                                                                                |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Week                | ISO week, Monday to Sunday. 2024 starts on a Monday, so its first week is complete. 29-31 Dec 2025 belong to ISO week 1 of 2026, a partial week, so they are left out of weekly series                                                                  |
| Currency            | all amounts are reported in EUR. Local amounts are divided by the monthly rate in `fx_rates` (currency units per 1 EUR) of the order's month                                                                                                             |
| Mature order        | an order older than 30 days. By then about 95% of its returns are booked, so its net revenue is final. Customer analysis uses mature orders only                                                                                                        |
| Guest orders        | orders with `customer_id = 0` count in sales, orders and forecasts, but are left out of customer KPIs (repeat rate, segments, CLV), because they cannot be linked to a person                                                                            |
| New buyer (for CAC) | a customer registered in 2024-2025 whose first order (not fully cancelled) falls in 2024-2025. Accounts registered before 2024 are not counted, because orders before 2024 are not in the data, so we cannot tell if their purchase is their first ever |
| ROAS attribution    | last click: an order is credited to the `traffic_channel` of the session that contains it. Orders without a tracked session stay "unattributed". ROAS is reported for the paid channels only                                                             |

### KPIs

All amounts in EUR, converted with the rule above.


| KPI                      | Definition                                                                                                                                                                                         |
| ------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Gross sales              | sale lines before discount, minus cancellations                                                                                                                                                    |
| Net sales (booking date) | sales minus discounts minus cancellations booked on the order date, minus returns booked on the return date. Every past day is complete, so this is the forecast target                            |
| Net revenue (order view) | per order: value paid minus that order's returns. Complete only for mature orders, used for customer analysis                                                                                      |
| Margin                   | net revenue minus unit cost of kept items                                                                                                                                                          |
| Margin rate              | margin / original-price value of the kept items (list price before discount). The base stays the same with or without a discount, so the rate shows directly how much margin a discount gives away |
| Orders                   | distinct orders with at least one kept or returned sale line                                                                                                                                       |
| AOV                      | net revenue / orders                                                                                                                                                                               |
| Conversion rate          | sessions with an order / sessions                                                                                                                                                                  |
| Add-to-cart rate         | sessions with `added_to_cart` / sessions                                                                                                                                                            |
| Repeat rate              | share of buyers with a purchase on a second day                                                                                                                                                    |
| CAC                      | paid media spend / new buyers                                                                                                                                                                      |
| ROAS                     | net revenue of the orders attributed to a paid channel / that channel's spend                                                                                                                      |

## 5. The decision behind each forecast


| Target                              | Level                            | Horizon  | Used by             | Decision                            | Which mistake costs more                                                                                              | Number to plan with                                                                      |
| ----------------------------------- | -------------------------------- | -------- | ------------------- | ----------------------------------- | --------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| Orders and net sales (booking date) | per market, per day              | 7 days   | operations, finance | staff and dispatch, short-term cash | **too low:** not enough staff, late parcels and unhappy customers. Too high only costs idle hours                     | plan staff for P50, keep extra staff on call up to P90                                   |
| Units                               | per category × market, per week | 4 weeks  | buying and stock    | stock replenishment                 | **both:** too low means empty shelves and lost sales. Too high means unsold stock and later discounts that cut margin | order for P50, add safety stock towards P90 where a lost sale costs more than a markdown |
| Net sales                           | per market, per month            | 3 months | finance, marketing  | budget                              | **too high:** a budget is promised that sales cannot pay for                                                          | P10 as the safe budget, P50 as the plan                                                  |

### Why P10, P50 and P90

A single number hides how uncertain the future is. Each forecast is therefore given as 3 numbers:

- **P50:** a normal week. The actual value is below it half of the time and above it half of the time.
- **P10:** a weak week. Only 1 time in 10 is the actual value lower.
- **P90:** a strong week. Only 1 time in 10 is the actual value higher.

For example, "P10 = 300, P50 = 400, P90 = 550 dresses in France next week" means we expect about 400, and in 8 weeks out of 10 sales land between 300 and 550. Each team then picks the number that fits its own risk, as shown in the last column of the table above.

## 6. What success looks like

Written before seeing any result.


| Goal | Success means                                                                                                                                                                                                                                                 |
| ---- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1    | segments that differ clearly in behaviour, can be described in one sentence each, and are large enough to test an action on. Each segment has a value estimate (CLV)                                                                                          |
| 2    | a ranked driver list. Each driver has an effect size with a confidence interval and its margin cost. The paid media effect is marked as an upper bound                                                                                                        |
| 3    | a seasonality index per category and week, and a campaign scorecard with incremental revenue and incremental margin, measured net of pull-forward and with a bootstrap interval                                                                               |
| 4    | each segment has an action that someone can actually run, with an owner, a success metric and a test design with group sizes                                                                                                                                  |
| 5    | the forecast beats seasonal naive: MASE below 1, overall and in campaign weeks. Bias close to zero (the P50 is above the actual about half of the time). P10-P90 coverage close to 80%: the actual value falls between P10 and P90 in about 8 weeks out of 10 |

## 7. Assumptions and limits

- **Synthetic data:** the behaviours are built in by the generator. The results show that the methods work, not facts about a real shop.
- **Short history:** 2 years of data give only one full yearly cycle before the 2025 test period. Black Friday appears only once in the training data. Ireland has about 16 months of history.
- **Spend follows demand:** the shop raises paid media spend before expected peaks, so spend and sales move together even where spend does not cause the sales. The spend effect from this data is an upper bound.
- **Last click is not the real effect:** ROAS by last click gives the credit to the last channel and can differ a lot from what a channel really adds.
- **Tracking gaps:** about 30% of orders have no tracked session, and email opens are unreliable (automatic opens). Clicks are used instead of opens.
- **History before 2024 is missing:** older accounts may have bought before 2024, but those orders are not in the data. Their returns are missing too, so net sales in the first weeks of January 2024 are a little too high (returns of December 2023 orders are not there). The EDA checks this before the forecast learns from it.
- **Proposals, not experiments:** targeted actions (goal 4) are designed as tests. They are not run.
- **Out of scope:** marketplaces and partner accounts, stock and stock-outs, shipping fees, site speed, product reviews, running experiments, SKU-level forecasting, Prophet.
