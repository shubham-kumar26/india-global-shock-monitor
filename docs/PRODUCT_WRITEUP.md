# India Global Shock Monitor: Product Write-up

*Role focus: Product Manager. A personal research product, not a product with users.*

## The problem
When a war, sanction, tariff or oil supply cut hits the news, analysts say it will "hit India". There is no quick way to see which sectors and stocks actually moved, how long they took to recover, or how exposed India's imports are to one supplier.

## Who it is for
A student or analyst doing macro and sector research. I am the first and only user: I built it to answer my own questions.

## What I decided to build (scope)
Six dashboard pages, each answering one question:
1. **Shock monitor:** Was today unusual in Brent, gold, USD/INR or the Nifty?
2. **Sector turbulence:** Which sectors are at higher risk of turbulence?
3. **Stress test:** How might a sector or stock react if Brent moves?
4. **Event explorer:** How did sectors move and recover around each of 26 known shocks?
5. **Trade dependency:** Which countries does India buy crude oil from, and how concentrated is it?
6. **Method and results:** How was each result produced, and how good is it?

## What I chose not to build
- A prediction of which direction a stock will move. Testing showed direction was no better than random, so I reported that instead of shipping a misleading feature.
- Intraday data and alerts. They would add cost and complexity before the daily version was proven.

## Key decisions and trade-offs
| Decision | Why |
|---|---|
| A simple volatility-scaled rule instead of an Isolation Forest | It performed better and is easy to explain |
| Weekly regressions instead of daily | Daily data is too noisy for stable estimates |
| Scheduled refreshes with logging and failure emails | A dashboard that goes stale is worse than none |
| Report the negative result (direction is not predictable) | Honest limits make the other results more credible |

## Findings
- Oil producers (ONGC, Oil India) gain when Brent rises, and Asian Paints and HPCL lose (624 weeks of data).
- Turbulence is predictable (test AUC 0.70, against a persistence-rule baseline). Direction is not.
- Russia's share of India's crude imports rose from 2% to 31%, and the concentration index (HHI) climbed sharply from 2023.

## How I would judge success
This product has no users, so I judge it on correctness and reliability:
- Scheduled runs succeed (logged in an update table).
- 10 automated tests pass on every push.
- Every number in the dashboard can be traced to a source table.

## Limits
- TradeStat has no public API, so trade data comes from the site's search form and can break if the site changes.
- Recent trade months are provisional and get revised.
- Not investment advice.

## What I would do next
- Add screenshots and an architecture diagram to the README.
- Extend to more commodities.
- If real users existed: interview 5 to 10 analysts first, then decide which page to improve.
