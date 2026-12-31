"""India Global Shock Monitor: Streamlit dashboard.

Run on your computer:  streamlit run app.py
(needs DATABASE_URL in .streamlit/secrets.toml or in .env)

Pages
1. Shock monitor     today's alert level, recent shock days, oil / rupee / gold / Nifty
2. Sector turbulence which sectors are likely to see big swings over the next 4 weeks
3. Stress test       what-if sliders: expected sector moves for an oil, rupee, gold or market move
4. Event explorer    how each sector reacted to and recovered from 26 global shocks
5. Trade dependency  India's import bills, top suppliers and concentration risk
6. Method & results  how it works, what worked and what did not, update log
"""
import os

import altair as alt
import pandas as pd
import psycopg
import streamlit as st
from dotenv import load_dotenv
from psycopg.types.numeric import FloatLoader

from clean import despike

st.set_page_config(page_title="India Global Shock Monitor", layout="wide")

# Palette (validated reference palette): blue = series / positive, red = negative,
# status critical = shock days. Text always uses the theme's own ink.
BLUE, RED, CRITICAL, GRID = "#257de0", "#ec4647", "#dc3c3d", "#c2c2c2"
PERIODS = {"3 months": 90, "1 year": 365, "5 years": 1826, "Since 2015": 5000}


# ---------- data access ----------
def database_url() -> str:
    try:
        return st.secrets["DATABASE_URL"]
    except Exception:
        load_dotenv()
        url = os.getenv("DATABASE_URL")
        if not url:
            st.error("No database connection set. Add DATABASE_URL to .streamlit/secrets.toml.")
            st.stop()
        return url


@st.cache_data(ttl=1800, show_spinner=False)
def q(sql: str, params: tuple = ()) -> pd.DataFrame:
    with psycopg.connect(database_url()) as conn:
        conn.adapters.register_loader("numeric", FloatLoader)
        with conn.cursor() as cur:
            cur.execute(sql, params)
            cols = [d.name for d in cur.description]
            return pd.DataFrame(cur.fetchall(), columns=cols)


def safe_q(sql: str, params: tuple = ()) -> pd.DataFrame:
    """For tables that may not exist yet (e.g. before the first automatic update)."""
    try:
        return q(sql, params)
    except Exception:
        return pd.DataFrame()


def bar_diverging(df: pd.DataFrame, value: str, label: str, title: str, tooltip: list) -> alt.Chart:
    base = alt.Chart(df).encode(
        y=alt.Y(f"{label}:N", sort=alt.SortField(value, order="ascending"), title=None,
                axis=alt.Axis(labelLimit=240)),
        x=alt.X(f"{value}:Q", title=title),
        tooltip=tooltip,
    )
    bars = base.mark_bar(cornerRadiusEnd=4, height={"band": 0.7}).encode(
        color=alt.condition(alt.datum[value] >= 0, alt.value(BLUE), alt.value(RED)))
    zero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color=GRID).encode(x="x:Q")
    return (bars + zero).properties(height=max(30 * len(df), 200))


def line(df: pd.DataFrame, x: str, y: str, y_title: str, fmt: str = ",.2f") -> alt.Chart:
    base = alt.Chart(df).encode(x=alt.X(f"{x}:T", title=None),
                                y=alt.Y(f"{y}:Q", title=y_title, scale=alt.Scale(zero=False)))
    hover = alt.selection_point(fields=[x], nearest=True, on="pointerover", empty=False)
    lines = base.mark_line(color=BLUE, strokeWidth=2)
    points = base.mark_point(color=BLUE, size=60, filled=True).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0)),
        tooltip=[alt.Tooltip(f"{x}:T", title="Date"), alt.Tooltip(f"{y}:Q", title=y_title, format=fmt)],
    ).add_params(hover)
    rule = base.mark_rule(color=GRID).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0))).transform_filter(hover)
    return (lines + points + rule).properties(height=220)


def last_updated() -> str:
    log = safe_q("SELECT MAX(run_at) AS t FROM update_log WHERE status = 'ok'")
    data = q("SELECT MAX(date) AS d FROM stock_prices WHERE ticker = '^NSEI'")
    text = f"Market data to {data.d.iloc[0]}"
    if not log.empty and pd.notna(log.t.iloc[0]):
        text += f" · last automatic update {pd.Timestamp(log.t.iloc[0]).tz_convert('Asia/Kolkata'):%d %b %Y, %H:%M} IST"
    return text


# ---------- page 1: shock monitor ----------
def page_shock_monitor() -> None:
    st.title("Shock monitor")
    st.caption(last_updated())

    latest = q("SELECT * FROM shock_days ORDER BY date DESC LIMIT 1")
    ranks = q("SELECT COUNT(*) FILTER (WHERE score <= (SELECT score FROM shock_days ORDER BY date DESC LIMIT 1))"
              " * 100.0 / COUNT(*) AS pct FROM shock_days")
    if not latest.empty:
        r = latest.iloc[0]
        if r.is_shock:
            st.error(f"⚠ Shock day on {r.date}: {r.top_driver}. One of the most unusual 3% of days since 2015.")
        else:
            st.success(f"✓ No shock on {r.date}. Market moves were more unusual than on "
                       f"{ranks.pct.iloc[0]:.0f}% of days since 2015.")

    factors = {
        "Brent crude ($/bbl)": "SELECT date, close AS v FROM commodity_daily WHERE series = 'brent'",
        "USD/INR (₹ per $)": "SELECT date, usd_inr AS v FROM fx_daily",
        "Gold ($/oz)": "SELECT date, close AS v FROM commodity_daily WHERE series = 'gold'",
        "Nifty 50": "SELECT date, close AS v FROM stock_prices WHERE ticker = '^NSEI'",
    }
    series = {name: q(sql + " ORDER BY date").dropna(subset=["v"]).reset_index(drop=True)  # skip days the source has no value for
                  for name, sql in factors.items()}
    for name in ("Brent crude ($/bbl)", "USD/INR (₹ per $)", "Gold ($/oz)"):
        df = series[name]                      # hide one-day data errors from the source
        df["v"] = despike(df.set_index("date").v.astype(float))[0].to_numpy()
    cols = st.columns(4)
    for col, (name, df) in zip(cols, series.items()):
        last, prev = df.v.iloc[-1], df.v.iloc[-2]
        month = df[pd.to_datetime(df.date) <= pd.to_datetime(df.date.iloc[-1]) - pd.Timedelta(days=30)].v.iloc[-1]
        col.metric(name, f"{last:,.2f}", f"{(last / prev - 1) * 100:+.2f}% today",
                   help=f"{(last / month - 1) * 100:+.1f}% over the last month")

    period = st.segmented_control("Period", list(PERIODS), default="1 year")
    days = PERIODS[period or "1 year"]
    start = pd.Timestamp.today() - pd.Timedelta(days=days)

    st.subheader("Daily shock score")
    st.caption("Each day's single most unusual move in Brent, gold, USD/INR or the Nifty, compared with "
               "the previous 60 days. Red dots are flagged shock days (top 3% since 2015).")
    sd = q("SELECT date, score, is_shock, top_driver FROM shock_days ORDER BY date")
    sd["date"] = pd.to_datetime(sd.date)
    sd = sd[sd.date >= start]
    threshold = q("SELECT MIN(score) AS t FROM shock_days WHERE is_shock").t.iloc[0]
    base = alt.Chart(sd).encode(x=alt.X("date:T", title=None))
    chart = (base.mark_line(color=BLUE, strokeWidth=1.5).encode(y=alt.Y("score:Q", title="Shock score"))
             + base.transform_filter(alt.datum.is_shock).mark_point(
                 color=CRITICAL, filled=True, size=90, stroke="white", strokeWidth=2).encode(
                 y="score:Q", tooltip=[alt.Tooltip("date:T", title="Date"), alt.Tooltip("top_driver:N", title="Main move"),
                                       alt.Tooltip("score:Q", format=".1f")])
             + alt.Chart(pd.DataFrame({"t": [threshold]})).mark_rule(color=GRID, strokeDash=[4, 4]).encode(y="t:Q"))
    st.altair_chart(chart.properties(height=260), width="stretch")

    c1, c2 = st.columns(2)
    for i, (name, df) in enumerate(series.items()):
        df = df.assign(date=pd.to_datetime(df.date))
        with (c1 if i % 2 == 0 else c2):
            st.markdown(f"**{name}**")
            st.altair_chart(line(df[df.date >= start], "date", "v", name), width="stretch")

    st.subheader("Recent shock episodes")
    eps = q("""SELECT s.start_date, s.end_date, s.shock_days, s.top_driver AS main_move,
                      COALESCE(e.name, 'No event on the list (check the news)') AS matched_event
               FROM shock_episodes s LEFT JOIN events e USING (event_id)
               ORDER BY s.start_date DESC LIMIT 12""")
    st.dataframe(eps.rename(columns={"start_date": "Start", "end_date": "End", "shock_days": "Shock days",
                                     "main_move": "Main move", "matched_event": "Matched event"}),
                 hide_index=True, width="stretch")


# ---------- page 2: sector turbulence ----------
def page_turbulence() -> None:
    st.title("Sector turbulence: next 4 weeks")
    st.caption(last_updated())
    st.markdown("Volatility tends to persist: stormy weeks follow stormy weeks. Each sector's recent daily "
                "swings are compared with its own **turbulent level** (the top 25% of 2017-2022). "
                "A score above 1 means the sector is already in turbulent territory.")
    live = safe_q("""SELECT sector, model, prob, outcome, week FROM risk_predictions
                     WHERE target = 'turbulence' AND split = 'live'""")
    if live.empty:
        st.warning("No turbulence results yet. Run risk_classifier.py (or wait for the Saturday update).")
        return
    rule = live[live.model == "persistence_rule"].rename(columns={"prob": "score", "outcome": "vol"})
    ml = live[live.model != "persistence_rule"][["sector", "prob"]].rename(columns={"prob": "ml_prob"})
    df = rule.merge(ml, on="sector", how="left").sort_values("score", ascending=False)
    st.caption(f"Week of {df.week.iloc[0]}")

    bars = alt.Chart(df).mark_bar(cornerRadiusEnd=4, color=BLUE, height={"band": 0.7}).encode(
        y=alt.Y("sector:N", sort="-x", title=None, axis=alt.Axis(labelLimit=240)),
        x=alt.X("score:Q", title="Recent swings ÷ turbulent level"),
        tooltip=[alt.Tooltip("sector:N"), alt.Tooltip("score:Q", format=".2f", title="Score"),
                 alt.Tooltip("vol:Q", format=".2f", title="Daily volatility, last 20 days (%)"),
                 alt.Tooltip("ml_prob:Q", format=".0%", title="ML model probability")])
    one = alt.Chart(pd.DataFrame({"x": [1.0]})).mark_rule(color=CRITICAL, strokeDash=[4, 4]).encode(x="x:Q")
    label = alt.Chart(pd.DataFrame({"x": [1.0], "t": ["turbulent level"]})).mark_text(
        align="left", dx=4, dy=-6, color="gray").encode(x="x:Q", y=alt.value(0), text="t:N")
    st.altair_chart((bars + one + label).properties(height=330), width="stretch")

    table = df[["sector", "score", "vol", "ml_prob"]].rename(columns={
        "sector": "Sector", "score": "Turbulence score", "vol": "Daily volatility, last 20 days (%)",
        "ml_prob": "ML model: chance of a turbulent month"})
    st.dataframe(table.style.format({"Turbulence score": "{:.2f}", "Daily volatility, last 20 days (%)": "{:.2f}",
                                     "ML model: chance of a turbulent month": "{:.0%}"}),
                 hide_index=True, width="stretch")

    m = safe_q("SELECT target, model, auc FROM risk_model_metrics WHERE split = 'test'")
    if not m.empty:
        t = m[m.target == "turbulence"].set_index("model").auc
        rule = t.get("persistence_rule", float("nan"))
        best_ml = t.drop(["persistence_rule", "sector_base_rate"], errors="ignore").max()
        d = m[m.target == "direction"].auc.max()
        verdict = ("did not beat it, so the simple rule is shown" if best_ml <= rule + 0.02 else
                   "scored higher on test, but it was not the model chosen in advance on validation data")
        direction = ("did not work" if d < 0.55 else "worked only weakly")
        st.info(f"**How reliable is this?** On 2025-2026 data the models never saw, the simple persistence rule "
                f"ranked turbulent sector-weeks with AUC {rule:.2f} (0.5 = random). The best ML model reached "
                f"{best_ml:.2f} and {verdict}. Predicting *which sector will fall* {direction} "
                f"(best AUC {d:.2f}), so this page shows expected turbulence, not direction.")


# ---------- page 3: stress test ----------
def page_stress_test() -> None:
    st.title("Stress test: what if…")
    st.markdown("Move the sliders to see the expected move of each sector or stock, based on its sensitivity "
                "to oil, the rupee, gold and the Nifty over 624 weeks since 2015.")
    c1, c2, c3, c4 = st.columns(4)
    brent = c1.slider("Brent crude (%)", -50, 50, 20, 5)
    inr = c2.slider("USD/INR (%, + = rupee weaker)", -10, 10, 3, 1)
    nifty = c3.slider("Nifty 50 (%)", -20, 20, -5, 1)
    gold = c4.slider("Gold (%)", -20, 20, 5, 1)
    level = st.segmented_control("Show", ["Sectors", "Stocks"], default="Sectors")
    s = q("""SELECT s.level, s.unit, s.sector, s.beta_mkt, s.beta_oil, s.t_oil, s.beta_inr, s.t_inr,
                    s.beta_gold, s.r2, c.company_name
             FROM sensitivity s LEFT JOIN companies c ON c.ticker = s.unit
             WHERE s.sample = 'full'""")
    s = s[s.level == ("stock" if level == "Stocks" else "sector")].copy()
    s["name"] = s.company_name.fillna(s.unit) if level == "Stocks" else s.unit
    s["expected"] = s.beta_mkt * nifty + s.beta_oil * brent + s.beta_inr * inr + s.beta_gold * gold
    s["vs_nifty"] = s.expected - nifty
    tooltip = [alt.Tooltip("name:N", title="Name"), alt.Tooltip("expected:Q", format="+.1f", title="Expected move (%)"),
               alt.Tooltip("vs_nifty:Q", format="+.1f", title="vs the Nifty (%)"),
               alt.Tooltip("t_oil:Q", format=".1f", title="Oil t-stat"), alt.Tooltip("t_inr:Q", format=".1f", title="Rupee t-stat")]
    st.altair_chart(bar_diverging(s, "vs_nifty", "name", "Expected move vs the Nifty (%)", tooltip),
                    width="stretch")
    st.caption(f"Nifty assumed {nifty:+d}%. Blue = expected to beat the Nifty, red = expected to trail it. "
               "Hover for t-statistics: beyond about ±2 suggests a real effect.")
    st.warning("This shows **average** sensitivity, useful for comparing risk. Fitted on 2015-2025, these "
               "sensitivities did not beat a 'no change' forecast for the 2026 events, so treat this as a "
               "stress test, not a prediction.")
    out = s[["name", "expected", "vs_nifty", "beta_oil", "t_oil", "beta_inr", "t_inr", "r2"]].sort_values("vs_nifty")
    st.dataframe(out.rename(columns={"name": "Name", "expected": "Expected move (%)", "vs_nifty": "vs Nifty (%)",
                                     "beta_oil": "Oil beta", "t_oil": "Oil t", "beta_inr": "Rupee beta",
                                     "t_inr": "Rupee t", "r2": "R²"}).round({"Expected move (%)": 2, "vs Nifty (%)": 2, "Oil beta": 3,
                                                       "Oil t": 1, "Rupee beta": 3, "Rupee t": 1, "R²": 2}),
                 hide_index=True, width="stretch")


# ---------- page 4: event explorer ----------
def page_events() -> None:
    st.title("Event explorer")
    events = q("SELECT event_id, name, start_date, type, notes FROM events ORDER BY start_date DESC")
    labels = [f"{r.start_date} · {r.name}" for r in events.itertuples()]
    pick = st.selectbox("Event", labels)
    e = events.iloc[labels.index(pick)]
    st.caption(f"Type: {e.type}" + (f" · {e.notes}" if e.notes else ""))

    rets = q("""SELECT r.*, c.company_name, c.sector FROM event_returns r JOIN companies c USING (ticker)
                WHERE r.event_id = %s""", (int(e.event_id),))
    n = rets[rets.ticker == "^NSEI"]
    if not n.empty:
        n = n.iloc[0]
        c1, c2, c3 = st.columns(3)
        c1.metric("Nifty, 20 trading days later", f"{n.ret_20d:+.1f}%" if pd.notna(n.ret_20d) else "n/a")
        c2.metric("Nifty's worst fall", f"{n.max_drawdown:.1f}%")
        rec = ("not yet" if pd.notna(n.recovered) and not bool(n.recovered)
               else f"{int(n.recovery_days)} days" if pd.notna(n.recovery_days) else "n/a")
        c3.metric("Time to recover", rec)

    stocks = rets[rets.ticker != "^NSEI"]
    sec = stocks.groupby("sector")[["abn_5d", "abn_20d", "abn_60d", "max_drawdown"]].mean().reset_index()
    horizon = st.segmented_control("Window", ["5 days", "20 days", "60 days"], default="20 days")
    col = {"5 days": "abn_5d", "20 days": "abn_20d", "60 days": "abn_60d"}[horizon or "20 days"]
    sec = sec.dropna(subset=[col])
    if sec.empty:
        st.info("Not enough trading days after this event yet.")
        return
    tooltip = [alt.Tooltip("sector:N"), alt.Tooltip(f"{col}:Q", format="+.1f", title="vs the Nifty (%)"),
               alt.Tooltip("max_drawdown:Q", format=".1f", title="Average worst fall (%)")]
    st.altair_chart(bar_diverging(sec, col, "sector", f"Average return vs the Nifty after {horizon} (%)", tooltip),
                    width="stretch")
    st.caption("Sectors with 1-2 stocks (aviation, electronics, jewellery) can swing on single-company news. "
               "Other news in the same weeks also counts here, which is the main weakness of event studies.")
    stocks = stocks.assign(recovery=[
        "not yet" if pd.notna(ok) and not bool(ok) else (f"{int(d)}" if pd.notna(d) else "")
        for ok, d in zip(stocks.recovered, stocks.recovery_days)])
    st.dataframe(stocks[["company_name", "sector", "ret_20d", "abn_20d", "max_drawdown", "recovery"]]
                 .round(1).sort_values("abn_20d").rename(columns={
                     "company_name": "Company", "sector": "Sector", "ret_20d": "20-day return (%)",
                     "abn_20d": "vs Nifty (%)", "max_drawdown": "Worst fall (%)", "recovery": "Trading days to recover"}),
                 hide_index=True, width="stretch")


# ---------- page 5: trade dependency ----------
COUNTRY_NAMES = {
    "U ARAB EMTS": "UAE", "SAUDI ARAB": "Saudi Arabia", "U S A": "USA", "U K": "UK",
    "CHINA P RP": "China", "KOREA RP": "South Korea", "KOREA DP RP": "North Korea",
    "HONG KONG": "Hong Kong", "VIETNAM SOC REP": "Vietnam", "NETHERLAND": "Netherlands",
    "SOUTH AFRICA": "South Africa", "NEW ZEALAND": "New Zealand", "PAPUA N GNA": "Papua New Guinea",
    "RUSSIA": "Russia", "BRAZIL": "Brazil", "IRAQ": "Iraq", "KUWAIT": "Kuwait", "QATAR": "Qatar",
    "OMAN": "Oman", "NIGERIA": "Nigeria", "ANGOLA": "Angola", "INDONESIA": "Indonesia",
    "MALAYSIA": "Malaysia", "SINGAPORE": "Singapore", "TAIWAN": "Taiwan", "JAPAN": "Japan",
    "SWITZERLAND": "Switzerland", "IRELAND": "Ireland", "AUSTRALIA": "Australia",
    "ARGENTINA": "Argentina", "UKRAINE": "Ukraine", "CANADA": "Canada", "GERMANY": "Germany",
    "FRANCE": "France", "MOROCCO": "Morocco", "JORDAN": "Jordan", "ISRAEL": "Israel",
    "THAILAND": "Thailand", "BELGIUM": "Belgium", "ITALY": "Italy", "MEXICO": "Mexico",
}


def country_name(raw: str) -> str:
    raw = (raw or "").strip()
    return COUNTRY_NAMES.get(raw.upper(), raw.title())
def page_trade() -> None:
    st.title("Trade dependency")
    combos = q("""SELECT DISTINCT t.commodity_id, t.direction, c.name FROM trade_monthly t
                  JOIN commodities c USING (commodity_id) ORDER BY c.name, t.direction""")
    labels = [f"{r.name} ({r.direction}s)" for r in combos.itertuples()]
    pick = st.selectbox("Commodity", labels, index=next((i for i, l in enumerate(labels) if "rude" in l), 0))
    cid, direction = combos.iloc[labels.index(pick)][["commodity_id", "direction"]]

    monthly = q("""SELECT month, SUM(value_usd_mn) / 1000 AS bn FROM trade_monthly
                   WHERE commodity_id = %s AND direction = %s GROUP BY month ORDER BY month""", (cid, direction))
    monthly["month"] = pd.to_datetime(monthly.month)
    last = monthly.iloc[-1]
    year_ago = monthly[monthly.month == last.month - pd.DateOffset(years=1)]
    c1, c2 = st.columns(2)
    c1.metric(f"Latest month ({last.month:%b %Y})", f"US${last.bn:,.2f} bn",
              f"{(last.bn / year_ago.bn.iloc[0] - 1) * 100:+.1f}% vs a year earlier" if not year_ago.empty else None)
    c2.metric("Last 12 months", f"US${monthly.bn.tail(12).sum():,.1f} bn")
    st.markdown("**Monthly value (US$ bn)**")
    st.altair_chart(line(monthly, "month", "bn", "US$ bn"), width="stretch")

    annual = q("""SELECT EXTRACT(YEAR FROM month)::int AS year, country, SUM(value_usd_mn) AS v
                  FROM trade_monthly WHERE commodity_id = %s AND direction = %s AND month < date_trunc('year', now())
                  GROUP BY 1, 2""", (cid, direction))
    annual["country"] = annual.country.map(country_name)
    annual = annual.groupby(["year", "country"], as_index=False).v.sum()
    annual["share"] = annual.v / annual.groupby("year").v.transform("sum") * 100
    hhi = annual.groupby("year").share.apply(lambda s: (s ** 2).sum()).reset_index(name="hhi")
    latest_year = int(annual.year.max())
    top = annual[annual.year == latest_year].nlargest(5, "share")

    c1, c2 = st.columns(2)
    with c1:
        st.markdown(f"**Top 5 partners, {latest_year} (% of value)**")
        st.altair_chart(alt.Chart(top).mark_bar(cornerRadiusEnd=4, color=BLUE, height={"band": 0.7}).encode(
            y=alt.Y("country:N", sort="-x", title=None, axis=alt.Axis(labelLimit=200)),
            x=alt.X("share:Q", title="% of value"),
            tooltip=[alt.Tooltip("country:N"), alt.Tooltip("share:Q", format=".1f", title="Share (%)")]
        ).properties(height=220), width="stretch")
    with c2:
        st.markdown("**Concentration risk (HHI) by year**")
        bands = alt.Chart(pd.DataFrame({"y": [1500, 2500]})).mark_rule(color=GRID, strokeDash=[4, 4]).encode(y="y:Q")
        st.altair_chart((alt.Chart(hhi).mark_line(color=BLUE, strokeWidth=2, point=True).encode(
            x=alt.X("year:O", title=None, axis=alt.Axis(labelAngle=0)), y=alt.Y("hhi:Q", title="HHI (0-10,000)"),
            tooltip=[alt.Tooltip("year:O"), alt.Tooltip("hhi:Q", format=",.0f", title="HHI")]) + bands
        ).properties(height=220), width="stretch")
        st.caption("Below 1,500 = low concentration, 1,500-2,500 = moderate, above 2,500 = high. "
                   "HHI by country understates shared risks such as several suppliers using the same sea route.")
    st.caption("Source: Ministry of Commerce TradeStat (updated monthly). Values mix price and volume changes.")


# ---------- page 6: method and results ----------
def page_method() -> None:
    st.title("Method & results")
    st.markdown("""
**What this is.** A personal research project that tracks how global shocks (wars, sanctions, tariffs,
oil supply cuts) reach India through trade, the rupee and the stock market. It covers 8 commodities,
10 sectors and 26 stocks, with data from 2015.

**Data.** NSE stock prices, USD/INR, Brent and gold futures (Yahoo Finance, daily); World Bank Pink Sheet
commodity prices (monthly); Ministry of Commerce TradeStat imports and exports by country (monthly).
Stored in PostgreSQL (Neon) and refreshed automatically by GitHub Actions.

**What worked**
- A simple volatility-scaled rule flagged shock days better than an Isolation Forest: it caught 13 of 26
  known global shocks at a 3% alert rate, against 8 for the model.
- Weekly regressions over 624 weeks found clear oil sensitivities: oil producers ONGC and Oil India gain,
  and Asian Paints and HPCL lose, when Brent rises.
- Sector turbulence over the next 4 weeks is predictable (test AUC 0.70) with a simple persistence rule.

**What did not work, and is reported anyway**
- Predicting *which sector will underperform* over the next 4 weeks: three ML models were no better than
  random on 2025-2026 data (AUC 0.47-0.49).
- Average sensitivities did not beat a "no change" forecast for sector moves after the 2026 events.
- Event studies pick up other news in the same weeks (for example India's 2019 corporate tax cut after the
  Abqaiq attack), so single-event results are read with care.

**Testing rules.** Models are trained on older data, chosen on 2023-2024 and scored once on 2025 onwards,
always against simple baselines. Not investment advice.
""")
    st.subheader("Update log")
    log = safe_q("SELECT run_at, mode, step, status, seconds FROM update_log ORDER BY run_at DESC LIMIT 20")
    if log.empty:
        st.caption("No automatic updates logged yet.")
    else:
        log["run_at"] = pd.to_datetime(log.run_at).dt.tz_convert("Asia/Kolkata").dt.strftime("%d %b %Y %H:%M IST")
        st.dataframe(log, hide_index=True, width="stretch")


PAGES = {
    "Shock monitor": page_shock_monitor,
    "Sector turbulence": page_turbulence,
    "Stress test": page_stress_test,
    "Event explorer": page_events,
    "Trade dependency": page_trade,
    "Method & results": page_method,
}
st.sidebar.title("India Global Shock Monitor")
choice = st.sidebar.radio("Page", list(PAGES), label_visibility="collapsed")
st.sidebar.caption("How global shocks reach India's trade, rupee and stocks. Personal research project, "
                   "not investment advice.")
PAGES[choice]()
