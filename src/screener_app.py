# screener_app.py – 1% Upside Daily Stock Screener (debug v6)
"""
Streamlit screener that flags stocks likely to gain ≥ 1 % intraday.

v6 **(final scalar‑safe fix)**
────────────────────────────
* Converts every numeric indicator to a plain Python `float` **before** any
  comparison, wiping out the lingering pandas *Series ambiguity* error.
* Keeps diagnostics and threshold display.
* Uses `period="3mo"` and `auto_adjust=False` for stable yfinance pulls.

Run:
    streamlit run src/screener_app.py
"""

from __future__ import annotations

import streamlit as st
import yfinance as yf
import pandas as pd

# ─── Thresholds from secrets ─────────────────────────────────────────────────
try:
    ATR_PCT_THRESHOLD = float(st.secrets["atr_pct_threshold"])
    VOLUME_MULT = float(st.secrets["volume_mult"])
    UP_PCT_DAYS = float(st.secrets["up_pct_days"])
    DEFAULT_MIN_SCORE = int(st.secrets["min_score"])
except KeyError as exc:
    st.error(f"Missing key in secrets.toml → {exc}")
    st.stop()

# ─── Indicator helpers ───────────────────────────────────────────────────────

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
    tr = pd.concat([
        df["High"] - df["Low"],
        (df["High"] - df["Close"].shift()).abs(),
        (df["Low"] - df["Close"].shift()).abs(),
    ], axis=1).max(axis=1)
    return tr.rolling(window).mean()

# ─── Screener core ───────────────────────────────────────────────────────────

def screen_stocks(tickers: list[str]) -> pd.DataFrame:
    rows = []
    for tk in tickers:
        try:
            df = yf.download(tk, period="3mo", interval="1d", auto_adjust=False, progress=False)
        except Exception as e:
            st.warning(f"⚠️ {tk}: fetch error {e}")
            continue
        if df.empty or len(df) < 50:
            st.warning(f"⚠️ {tk}: not enough data")
            continue

        close_series = df["Close"].dropna()
        close_val   = float(close_series.iat[-1])
        ema50_val   = float(ema(close_series, 50).iat[-1])
        ema200_val  = float(ema(close_series, 200).iat[-1])
        rsi_val     = float(rsi(close_series).iat[-1])
        macd_line, signal_line = macd(close_series)
        macd_val    = float(macd_line.iat[-1])
        signal_val  = float(signal_line.iat[-1])
        atr_pct_val = float(atr(df).iat[-1] / close_val)
        vol_ratio   = float(df["Volume"].iat[-1] / df["Volume"].rolling(20).mean().iat[-1])
        pct_up_val  = float((close_series.pct_change() > 0.01).tail(20).sum() / 20)

        # Boolean flags – all scalar comparisons now
        f_trend = (close_val > ema50_val) and (ema50_val > ema200_val)
        f_rsi   = rsi_val > 55
        f_macd  = macd_val > signal_val
        f_vol   = vol_ratio > VOLUME_MULT
        f_up    = pct_up_val >= UP_PCT_DAYS
        f_atr   = atr_pct_val >= ATR_PCT_THRESHOLD

        score = int(f_trend + f_rsi + f_macd + f_vol + f_up + f_atr)

        rows.append({
            "Ticker": tk,
            "Price": round(close_val, 2),
            "Score": score,
            "RSI": round(rsi_val, 1),
            "Vol×20": round(vol_ratio, 2),
            "%Up1%(20d)": f"{pct_up_val*100:.0f}%",
            "ATR%": f"{atr_pct_val*100:.2f}%",
        })
    return pd.DataFrame(rows)

# ─── Streamlit UI ─────────────────────────────────────────────────────────────

st.set_page_config(page_title="1% Upside Screener", layout="wide")
st.title("🚀 1% Upside Daily Stock Screener (Debug v6)")

st.sidebar.header("Settings")

def_tickers = "AAPL,MSFT,NVDA,AMZN,GOOGL,TSLA,META,AMD,NFLX,AVGO"
user_tickers = st.sidebar.text_area("Tickers (comma-separated)", value=def_tickers)

symbols = [s.strip().upper() for s in user_tickers.split(",") if s.strip()]
min_score = st.sidebar.slider("Minimum Score", 0, 6, DEFAULT_MIN_SCORE)

if st.sidebar.button("Run Screener"):
    st.write("### ▶️ Thresholds in effect")
    st.write(f"• ATR% ≥ {ATR_PCT_THRESHOLD*100:.2f}%  • Volume > {VOLUME_MULT}×  • %UpDays ≥ {UP_PCT_DAYS*100:.0f}%  • Min Score {min_score}")

    with st.spinner("Screening …"):
        results_df = screen_stocks(symbols)

    if results_df.empty:
        st.warning("No data returned; check symbols/API.")
    else:
        st.write("### 🧪 Diagnostics")
        for _, r in results_df.iterrows():
            st.write(f"{r.Ticker}: Price ${r.Price}, Score {r.Score}, RSI {r.RSI}, Vol×20 {r['Vol×20']}, %Up1% {r['%Up1%(20d)']}, ATR% {r['ATR%']}")

        top_df = results_df[results_df.Score >= min_score]
        if top_df.empty:
            st.info("No stocks met the minimum score today.")
        else:
            st.subheader(f"Top Candidates (Score ≥ {min_score})")
            st.dataframe(top_df.head(5), use_container_width=True)

st.caption("Debug v6 – fully scalar comparisons; Series ambiguity removed")
