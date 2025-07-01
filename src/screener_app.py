# screener_app.py – 1% Upside Daily Stock Screener (Secrets‑enabled, guarded)
"""
Streamlit application that scans a list of tickers and surfaces stocks that meet
at least a minimum technical/volatility score suggesting they can move ≥ 1% in
a day. Thresholds live in `.streamlit/secrets.toml` so you can tweak them in
production without touching code.

Run locally:
    streamlit run src/screener_app.py
"""

from __future__ import annotations

import streamlit as st
import yfinance as yf
import pandas as pd
from datetime import datetime, timedelta

# ──────────────────────────────────────────────────────────────────────────────
# 🔐  Load thresholds from Streamlit secrets (or fail fast)
# ──────────────────────────────────────────────────────────────────────────────
try:
    ATR_PCT_THRESHOLD = float(st.secrets["atr_pct_threshold"])
    VOLUME_MULT = float(st.secrets["volume_mult"])
    UP_PCT_DAYS = float(st.secrets["up_pct_days"])
    DEFAULT_MIN_SCORE = int(st.secrets["min_score"])
except KeyError as exc:
    st.error(f"Missing key in secrets.toml → {exc}. Please add it and restart.")
    st.stop()

# ──────────────────────────────────────────────────────────────────────────────
# 📐  Indicator helper functions (pure‑pandas, no extra deps)
# ──────────────────────────────────────────────────────────────────────────────

def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def rsi(series: pd.Series, window: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.rolling(window).mean()
    avg_loss = loss.rolling(window).mean()
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def macd(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
    macd_line = ema(series, fast) - ema(series, slow)
    signal_line = ema(macd_line, signal)
    return macd_line, signal_line


def atr(df: pd.DataFrame, window: int = 14) -> pd.Series:
    high_low = df["High"] - df["Low"]
    high_close = (df["High"] - df["Close"].shift()).abs()
    low_close = (df["Low"] - df["Close"].shift()).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(window).mean()

# ──────────────────────────────────────────────────────────────────────────────
# 🔍  Core screening logic – ALWAYS returns a DataFrame (may be empty)
# ──────────────────────────────────────────────────────────────────────────────

def screen_stocks(
    tickers: list[str],
    atr_pct_threshold: float,
    vol_mult: float,
    up_pct_days: float,
) -> pd.DataFrame:
    """Return DataFrame with scoring columns – empty on failure."""

    results: list[dict] = []
    end = datetime.utcnow()
    start = end - timedelta(days=60)  # 2 months daily bars

    for ticker in tickers:
        try:
            data = yf.download(ticker, start=start, end=end, interval="1d", progress=False)
        except Exception as exc:
            st.warning(f"⚠️  Data fetch error for {ticker}: {exc}")
            continue

        if data.empty or len(data) < 50:
            continue

        close = data["Close"]
        ema50 = ema(close, 50).iloc[-1]
        ema200 = ema(close, 200).iloc[-1]
        rsi_val = rsi(close).iloc[-1]
        macd_line, signal_line = macd(close)
        macd_val, signal_val = macd_line.iloc[-1], signal_line.iloc[-1]
        atr_val = atr(data).iloc[-1]
        atr_pct = atr_val / close.iloc[-1]
        vol_ratio = data["Volume"].iloc[-1] / data["Volume"].rolling(20).mean().iloc[-1]
        pct_up_days = (close.pct_change() > 0.01).tail(20).sum() / 20

        flags = [
            close.iloc[-1] > ema50 and ema50 > ema200,  # trend
            rsi_val > 55,                                # RSI momentum
            macd_val > signal_val,                       # MACD momentum
            vol_ratio > vol_mult,                        # volume spike
            pct_up_days >= up_pct_days,                  # consistency
            atr_pct >= atr_pct_threshold,                # volatility
        ]

        results.append({
            "Ticker": ticker,
            "Price": round(close.iloc[-1], 2),
            "Score": int(sum(flags)),
            "RSI": round(rsi_val, 1),
            "Vol×20": round(vol_ratio, 2),
            "%Up1%(20d)": f"{pct_up_days*100:.0f}%",
            "ATR%": f"{atr_pct*100:.2f}%",
        })

    return pd.DataFrame(results)

# ──────────────────────────────────────────────────────────────────────────────
# 🖥️  Streamlit UI
# ──────────────────────────────────────────────────────────────────────────────

st.set_page_config(page_title="1% Upside Screener", layout="wide")
st.title("🚀 1% Upside Daily Stock Screener (MVP)")

st.sidebar.header("Settings")

def_tickers = "AAPL,MSFT,NVDA,AMZN,GOOGL,TSLA,META,AMD,NFLX,AVGO"
user_tickers = st.sidebar.text_area("Tickers (comma-separated)", value=def_tickers)

tickers = [t.strip().upper() for t in user_tickers.split(",") if t.strip()]
min_score = st.sidebar.slider("Minimum Score", 0, 6, DEFAULT_MIN_SCORE)

if st.sidebar.button("Run Screener"):
    with st.spinner("Running screener …"):
        df = screen_stocks(tickers, ATR_PCT_THRESHOLD, VOLUME_MULT, UP_PCT_DAYS)

    if df.empty:
        st.warning("No data returned – check tickers or API connectivity.")
    else:
        top_df = df[df["Score"] >= min_score].head(5)
        if top_df.empty:
            st.info("No stocks met the criteria today. 🤷‍♂️")
        else:
            st.subheader(f"Top Candidates (Score ≥ {min_score})")
            st.dataframe(top_df, use_container_width=True)

st.caption("💡 Thresholds managed via `secrets.toml` for clean deployments.")
