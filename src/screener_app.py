# screener_app.py – 1% Upside Daily Stock Screener (debug v3)
"""
Streamlit screener that identifies stocks likely to move ≥ 1 % intraday.

Key changes in **v3**
--------------------
1. **Reliable data fetch**: uses `period="3mo"` with `auto_adjust=False` to avoid
   yfinance warnings and inconsistent results.
2. **Explicit bool casting** for every flag, eliminating the pandas
   `ValueError: truth value of a Series is ambiguous`.
3. Per‑ticker **diagnostic print‑out** so you can see the raw indicator values
   and understand why a stock scored as it did.
4. Graceful handling of API failures or too‑little data.

Run locally:
```
streamlit run src/screener_app.py
```
"""

from __future__ import annotations

import streamlit as st
import yfinance as yf
import pandas as pd

# ──────────────────────────────────────────────────────────────────────────────
# 🔐  Load thresholds from Streamlit secrets
# ──────────────────────────────────────────────────────────────────────────────
try:
    ATR_PCT_THRESHOLD = float(st.secrets["atr_pct_threshold"])
    VOLUME_MULT = float(st.secrets["volume_mult"])
    UP_PCT_DAYS = float(st.secrets["up_pct_days"])
    DEFAULT_MIN_SCORE = int(st.secrets["min_score"])
except KeyError as exc:
    st.error(f"Missing key in secrets.toml → {exc}")
    st.stop()

# ──────────────────────────────────────────────────────────────────────────────
# 📐  Indicator helpers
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
# 🔍  Screener core – ALWAYS returns a DataFrame (may be empty)
# ──────────────────────────────────────────────────────────────────────────────

def screen_stocks(tickers: list[str]) -> pd.DataFrame:
    results = []

    for ticker in tickers:
        try:
            data = yf.download(
                ticker,
                period="3mo",
                interval="1d",
                auto_adjust=False,
                progress=False,
            )
        except Exception as exc:
            st.warning(f"⚠️ {ticker}: data fetch error – {exc}")
            continue

        if data.empty or len(data) < 50:
            st.warning(f"⚠️ {ticker}: no/insufficient data returned 💤")
            continue

        close = data["Close"]
        ema50 = ema(close, 50).iloc[-1]
        ema200 = ema(close, 200).iloc[-1]
        rsi_val = rsi(close).iloc[-1]
        macd_line, signal_line = macd(close)
        macd_val = macd_line.iloc[-1]
        signal_val = signal_line.iloc[-1]
        atr_val = atr(data).iloc[-1]
        atr_pct = atr_val / close.iloc[-1]
        vol_ratio = data["Volume"].iloc[-1] / data["Volume"].rolling(20).mean().iloc[-1]
        pct_up_days = (close.pct_change() > 0.01).tail(20).sum() / 20

        # Explicit bool casting
        c_trend = bool(close.iloc[-1] > ema50 and ema50 > ema200)
        c_rsi = bool(rsi_val > 55)
        c_macd = bool(macd_val > signal_val)
        c_vol = bool(vol_ratio > VOLUME_MULT)
        c_up = bool(pct_up_days >= UP_PCT_DAYS)
        c_atr = bool(atr_pct >= ATR_PCT_THRESHOLD)

        score = sum([c_trend, c_rsi, c_macd, c_vol, c_up, c_atr])

        results.append({
            "Ticker": ticker,
            "Price": round(close.iloc[-1], 2),
            "Score": score,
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
st.title("🚀 1% Upside Daily Stock Screener (Debug v3)")

st.sidebar.header("Settings")

def_tickers = "AAPL,MSFT,NVDA,AMZN,GOOGL,TSLA,META,AMD,NFLX,AVGO"
user_tickers = st.sidebar.text_area("Tickers (comma-separated)", value=def_tickers)

tickers = [t.strip().upper() for t in user_tickers.split(",") if t.strip()]
min_score = st.sidebar.slider("Minimum Score", 0, 6, DEFAULT_MIN_SCORE)

if st.sidebar.button("Run Screener"):
    # Display current thresholds
    st.write("### ▶️ Current thresholds")
    st.write(f"• ATR% ≥ {ATR_PCT_THRESHOLD*100:.2f}%")
    st.write(f"• Volume > {VOLUME_MULT}× 20‑day avg")
    st.write(f"• ≥ {UP_PCT_DAYS*100:.0f}% of last 20 days closed +1%")
    st.write(f"• Minimum display score: {min_score}\n")

    with st.spinner("Screening …"):
        df = screen_stocks(tickers)

    if df.empty:
        st.warning("No data returned – verify tickers or API connectivity.")
    else:
        st.write("### 🧪 Diagnostics")
        for _, r in df.iterrows():
            st.write(
                f"{r['Ticker']}: Price ${r['Price']}, Score {r['Score']}, "
                f"RSI {r['RSI']}, Vol×20 {r['Vol×20']}, %Up1% {r['%Up1%(20d)']}, ATR% {r['ATR%']}"
            )

        top_df = df[df["Score"] >= min_score]
        if top_df.empty:
            st.info("No stocks met the minimum score today.")
        else:
            st.subheader(f"Top Candidates (Score ≥ {min_score})")
            st.dataframe(top_df.head(5), use_container_width=True)

st.caption("💡 Thresholds via `secrets.toml` · Debug v3 – bool‑safe flags & no Series ambiguity")
