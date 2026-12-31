# India Global Shock Monitor

**Live dashboard:** https://india-shock-monitor.streamlit.app/

**Docs:** [Product write-up](docs/PRODUCT_WRITEUP.md), [Metrics and evaluation](docs/METRICS_AND_EVALUATION.md), [Business memo](docs/BUSINESS_MEMO.md)

How global shocks (wars, sanctions, tariffs, oil supply cuts) reach India through trade, the rupee
and the stock market. A personal research project covering 8 commodities, 10 sectors and 26 NSE
stocks from 2015, with a Streamlit dashboard that refreshes automatically.

**Stack:** Python, PostgreSQL (Neon), pandas, scikit-learn, statsmodels, Streamlit, GitHub Actions.
**Data:** Yahoo Finance (daily prices), World Bank Pink Sheet (monthly commodity prices),
Ministry of Commerce TradeStat (monthly trade by country).

## What it does

- **Shock detection:** flags unusual days in Brent, gold, USD/INR and the Nifty and matches them to
  26 known global shocks. A simple volatility-scaled rule beat an Isolation Forest.
- **Event studies:** how each sector and stock moved and recovered after each shock.
- **Sensitivity regressions:** 624 weeks of data show oil producers (ONGC, Oil India) gain and
  Asian Paints and HPCL lose when Brent rises.
- **Risk models:** predicting *which sector will fall* was no better than random (reported honestly);
  predicting sector *turbulence* worked (test AUC 0.70) with a simple persistence rule.
- **Trade dependency:** import bills, top suppliers and concentration risk (HHI) per commodity.
- **Automation:** GitHub Actions refreshes prices and models on a schedule; every run is logged.

## Screenshots
<img width="827" height="529" alt="shock-monitor" src="https://github.com/user-attachments/assets/c07584a2-9a6e-498a-a55e-188b23fc3d18" />

<img width="827" height="529" alt="trade-dependency" src="https://github.com/user-attachments/assets/f888f43b-f39f-47c6-ad2f-19fe9cdbbe81" />
<img width="827" height="529" alt="event-explorer" src="https://github.com/user-attachments/assets/3b38f3d1-1d54-48ed-ac37-70bd53f28542" />



## What I found

- **Oil winners and losers:** across 624 weeks of data, ONGC and Oil India gain when Brent rises, while Asian Paints and HPCL lose.
- **A simple rule beat machine learning for shock detection:** a volatility-scaled rule did better than an Isolation Forest at flagging unusual market days.
- **Direction is not predictable, turbulence is:** predicting which sector will fall was no better than random, and I report that openly. Predicting which sectors will be turbulent worked, with a test AUC of 0.70 and a simple persistence rule as the baseline.
- **India's crude imports are concentrated:** in 2025 Russia was the largest supplier at about 31% of crude import value, followed by Iraq, Saudi Arabia, the UAE and the USA. The concentration index (HHI) rose sharply from 2023.

## How it works

`Data sources (Yahoo Finance, World Bank Pink Sheet, Ministry of Commerce TradeStat)` -> `Python loaders and cleaning` -> `PostgreSQL on Neon` -> `shock detector, event study, regressions, risk classifier` -> `Streamlit dashboard`

```mermaid
flowchart LR
  A["Yahoo Finance<br/>daily prices"] --> D
  B["World Bank Pink Sheet<br/>monthly commodities"] --> D
  C["TradeStat<br/>monthly trade by country"] --> D
  D["Python loaders<br/>and cleaning"] --> E[("PostgreSQL<br/>on Neon")]
  E --> F["Shock detector<br/>Event study<br/>Regressions<br/>Risk classifier"]
  F --> G["Streamlit<br/>dashboard"]
  H["GitHub Actions<br/>schedule"] -.-> D
  H -.-> F
```

GitHub Actions refreshes the data on a schedule: weekdays 18:30 IST for prices and shock detection, Saturdays for trade data and models, and the 3rd of each month for commodity prices. Every step is logged, and a failed run sends an email.

## Limits

TradeStat has no public API, so trade data comes from the site's search form and can break if the site changes. Recent trade months are provisional and get revised.

Not investment advice. The sections below document each week of the build.

---

# India Global Shock Monitor: week 1 (data foundation)

Goal of week 1: all seven tables loaded into Neon PostgreSQL, and the test query in
`check_week1.sql` returning India's monthly crude imports by top source country.

## Files

| File | What it does |
|---|---|
| `schema.sql` | Creates the seven tables (safe to re-run) |
| `data/commodities.csv` | The 8 commodities and their HS codes |
| `data/companies.csv` | The 26 stocks plus the Nifty 50, with sector and linked commodity |
| `db.py` | Connects to Neon and inserts rows without creating duplicates |
| `load_reference.py` | Loads the commodity and company lists |
| `fetch_market.py` | Downloads daily stock prices and USD/INR from 2015 (yfinance) |
| `load_commodity_prices.py` | Loads monthly world prices from the World Bank Pink Sheet file |
| `load_trade.py` | Loads monthly imports and exports you download from TradeStat |
| `check_week1.sql` | Row counts, date coverage and the week 1 test query |

## Setup (once)

```bash
pip install -r requirements.txt
cp .env.example .env          # then paste your Neon connection string into .env
psql "<your Neon connection string>" -f schema.sql
```

You can also paste `schema.sql` into the Neon SQL Editor instead of using psql.

## Run order

```bash
python load_reference.py          # 1. commodities + companies
python fetch_market.py            # 2. stock prices + USD/INR (takes a few minutes)
python load_commodity_prices.py   # 3. after saving the Pink Sheet file (see the script's header)
python load_trade.py              # 4. after preparing your TradeStat CSVs (see the script's header)
psql "<your Neon connection string>" -f check_week1.sql
```

Every loader can be re-run safely: existing rows are updated, never duplicated.

## Manual downloads

- **World Bank Pink Sheet:** download the monthly historical prices Excel file and save it as
  `data/prices/pink_sheet_monthly.xlsx`.
- **TradeStat:** use the "Commodity x Country wise (Monthly)" report for each HS code in
  `data/commodities.csv`, imports and exports, 2015 onwards. Reshape each download into the tidy
  CSV format described at the top of `load_trade.py`, in US$ million, and save it in `data/trade/`.

## Things to check

- **Tickers:** confirm each ticker in `data/companies.csv` on NSE. Kalyan Jewellers and Kaynes
  Technology listed after 2015, so their history starts later. That is expected.
- **One unit for trade values:** US$ million everywhere.
- **Download dates:** recent TradeStat months are provisional and get revised; `trade_monthly`
  records the download date automatically.
- **Secrets:** `.env` is in `.gitignore`. Never commit your Neon connection string.

---

# Week 3: shock detection and event studies

Goal of week 3: an unsupervised model that finds unusual market days on its own, a check of how
many of them match real global shocks, and an event study of how each sector reacted and recovered.

## New files

| File | What it does |
|---|---|
| `schema_week3.sql` | Adds 4 tables: `commodity_daily`, `shock_days`, `shock_episodes`, `event_returns` |
| `data/events.csv` | 26 known global shocks, 2015 to 2026 (wars, sanctions, tariffs, supply cuts) |
| `load_events.py` | Loads `events.csv` into the `events` table |
| `fetch_daily_commodities.py` | Downloads daily Brent and gold prices (yfinance) |
| `detect_shocks.py` | Isolation Forest shock detector, groups flagged days into episodes and matches them to events |
| `event_study.py` | Returns after 5, 20 and 60 trading days, vs the Nifty, plus drawdown and recovery time |
| `week3_analysis.sql` | Detector precision and recall, event impacts, sector winners and losers, recovery, trade lag |

## Run order

```bash
pip install -r requirements.txt           # adds scikit-learn
python run_sql.py schema_week3.sql        # 1. new tables
python load_events.py                     # 2. events list
python fetch_daily_commodities.py         # 3. daily Brent and gold (about a minute)
python detect_shocks.py                   # 4. shock detector (prints episodes, precision, recall)
python event_study.py                     # 5. event study (prints the Nifty's reaction to each event)
```

Then run `week3_analysis.sql` one query at a time in the Neon SQL Editor.

## How to read the detector

- **Precision:** the share of detected episodes that match a known event. Episodes with no match
  are not automatically errors: check the news for those dates. If a real event explains one,
  add it to `events.csv` and re-run steps 2 and 4.
- **Recall:** the share of known events the detector caught. Missed events usually moved markets
  only a little (or had been expected in advance).
- **Sensitivity:** `--contamination 0.03` flags more days (higher recall, lower precision).
  `0.01` flags fewer. Comparing these is the offline alert-threshold test for the product side.
- **Glitches:** a flagged day that fully reverses the next day may be a bad price tick or a
  futures roll, not a shock. Check it before treating it as an event.

---

# Week 4: regression sensitivity

Goal of week 4: measure how much each stock and sector moves when oil, the rupee or gold moves,
after allowing for the overall market, using every week since 2015 instead of only the 26 events.
Then test whether those sensitivities predict how sectors moved after the 2026 events.

## New files

| File | What it does |
|---|---|
| `schema_week4.sql` | Adds 3 tables: `sensitivity`, `sensitivity_rolling`, `event_predictions` |
| `sensitivity.py` | Weekly-return regressions per stock and sector, rolling two-year betas, and predicted vs actual event moves |
| `week4_analysis.sql` | Sector and stock sensitivities, producers vs consumers, changes over time, a what-if scenario calculator and prediction accuracy |

## Run order

```bash
pip install -r requirements.txt      # adds statsmodels
python run_sql.py schema_week4.sql
python sensitivity.py                # run event_study.py first, so actual event moves exist
```

## How to read the results

- **beta_oil:** -0.07 means that when Brent rises 10% in a week, the stock does about 0.7% worse
  than its link to the Nifty alone would suggest.
- **beta_inr:** positive means the stock does better when the rupee weakens (exporters such as pharma).
- **t-statistics** use Newey-West standard errors. Beyond about +-2 suggests a real effect, but with
  10 sectors and 4 factors, one or two will cross that line by chance.
- **Weekly, not daily, returns:** Brent trades while the NSE is closed, so a daily model would link
  oil moves to the wrong NSE day.
- **Out-of-sample test:** betas fitted on 2015-2025 predict the 20-day sector moves after the two
  2026 events. That is the fair test. The in-sample numbers for older events are only a sanity check.

---

# Week 5: sector risk classifier

Goal of week 5: each Friday, for each of the 10 sectors, answer two questions about the next 4
weeks, and test honestly whether the models beat simple baselines:

- **Direction:** will the sector do more than 3% worse than the Nifty? (First run: no better than random.)
- **Turbulence:** will the sector have unusually large daily swings (top 25% of its own 2017-2022
  history)? Volatility tends to persist, so this is the more predictable question. The persistence
  rule ("stormy now = stormy next") is the baseline the models must beat.

## New files

| File | What it does |
|---|---|
| `schema_week5.sql` | Drops and recreates 3 tables: `risk_predictions`, `risk_model_metrics`, `risk_feature_importance` |
| `risk_classifier.py` | Builds about 5,000 sector-week rows, trains logistic regression, random forest and gradient boosting, compares them with two baselines, and ranks sectors for the latest week |
| `week5_analysis.sql` | Model scores, current ranking, a check that risk scores match reality, important inputs, and results by sector |

## Run order

```bash
python run_sql.py schema_week5.sql
python risk_classifier.py            # needs sensitivity.py in the same folder (it reuses its loader)
```

## How it is tested

- **Time split:** train 2017-2022, validation 2023-2024 (used once to choose the model), test 2025
  onwards. The 4 weeks before each split are dropped because their 4-week-ahead labels overlap.
- **Baselines:** `sector_base_rate` (each sector's historical high-risk rate) and `exposure_rule`
  (week 4 betas x recent oil, rupee and gold moves). An ML model is only worth keeping if it beats both.
- **Metrics:** AUC (0.5 = random), PR-AUC (compare with the base rate) and top-10% precision
  (of the riskiest-looking 10% of sector-weeks, the share that really did badly).
- The gradient boosting model is scikit-learn's HistGradientBoostingClassifier, the same method
  as XGBoost, so nothing extra needs installing.

---

# Week 6: dashboard and automatic updates

## New and changed files

| File | What it does |
|---|---|
| `app.py` | Streamlit dashboard: shock monitor, sector turbulence, stress test, event explorer, trade dependency, method and results |
| `update.py` | Runs the daily, weekly or monthly update steps and logs each one to `update_log` |
| `fetch_pink_sheet.py` | Finds the current World Bank monthly prices link, downloads the file and loads it |
| `schema_week6.sql` | Adds the `update_log` table |
| `.github/workflows/update.yml` | GitHub Actions schedule: weekdays 18:30 IST, Saturdays 09:30 IST, 3rd of each month |
| `.streamlit/secrets.toml.example` | Template for the dashboard's database connection |
| `fetch_market.py`, `fetch_daily_commodities.py` | Now fail loudly if the data source returns nothing, so a broken feed is never logged as "ok" |
| `risk_classifier.py` | Also saves the live persistence-rule turbulence scores the dashboard shows |

## Run the dashboard on your computer

```bash
pip install -r requirements.txt
python run_sql.py schema_week6.sql
python risk_classifier.py        # once, to save the live turbulence scores
streamlit run app.py             # opens in your browser; reads DATABASE_URL from .env
```

## What updates automatically

| Schedule | Steps |
|---|---|
| Weekdays, 18:30 IST | stock prices, USD/INR, Brent and gold (last 14 days), shock detector, event study |
| Saturdays, 09:30 IST | the daily steps + new TradeStat trade data + sensitivity regressions + risk classifier |
| 3rd of each month | World Bank Pink Sheet prices |

TradeStat has no public API, so `fetch_tradestat.py` fills in the site's own search form (one month
and series at a time, 1 second apart). It re-downloads the last 2 stored months to pick up revisions,
skips months not yet published, and refuses to write if TradeStat's country names or codes no longer
match the stored data. If the site ever blocks it or adds a CAPTCHA, it stops and the run is marked as
failed; download that month by hand and run `load_trade.py` instead.

If a step fails, the later steps still run, the failure is logged in `update_log` (shown on the
dashboard's Method page) and GitHub emails you that the run failed.

## Notes

- **Never commit `.env` or `.streamlit/secrets.toml`.** Both are in `.gitignore`. The connection
  string lives only in GitHub's and Streamlit's secret settings.
- GitHub pauses scheduled workflows in a public repo after 60 days without any commits. A commit,
  or a click on "Enable workflow" in the Actions tab, restarts it.
- Yahoo Finance sometimes limits requests from cloud servers. If a daily run fails on a download,
  the next day's run re-downloads the last 14 days, so short gaps fill themselves.
