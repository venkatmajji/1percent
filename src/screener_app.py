# screener_app.py – 1% Upside Daily Stock Screener (v8 with Live‐Filters stubs)
"""
Adds **intraday volume surge**, **bid‑ask spread**, and **SPY context** guards.
The live data calls are *stubbed* so you can wire them to Alpaca, Polygon, or
any broker API.  Uncomment sections and drop in your keys to go live.
"""

from __future__ import annotations

import streamlit as st
import yfinance as yf
import pandas as pd
from datetime import datetime, timezone, timedelta

# ──────────────────── Secrets / keys ────────────────────
try:
    ATR_PCT_THRESHOLD   = float(st.secrets["atr_pct_threshold"])
    VOLUME_MULT_DAILY   = float(st.secrets["volume_mult"])
    UP_PCT_DAYS         = float(st.secrets["up_pct_days"])
    DEFAULT_MIN_SCORE   = int(st.secrets["min_score"])
    LIVE_VOL_THRESHOLD  = float(st.secrets.get("live_vol_threshold", 1.5))   # intraday
    LIVE_SPREAD_MAX     = float(st.secrets.get("live_spread_max", 0.0025))   # 0.25 %
    SPY_RET_WINDOW_MIN  = int(st.secrets.get("spy_ret_window_min", 30))
    SPY_RET_MIN         = float(st.secrets.get("spy_ret_min", -0.005))       # −0.5 %
except Exception as exc:
    st.error(f"Secrets missing → {exc}")
    st.stop()

# OPTIONAL: Alpaca credentials (uncomment & populate)
ALPACA_KEY = st.secrets.get("alpaca_key")
ALPACA_SECRET = st.secrets.get("alpaca_secret")
# -----------------------------------------------------------------------------

# -------- Indicator helpers (unchanged) --------------------------------------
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

# -------- Live‑filter stubs ---------------------------------------------------

def get_intraday_vol_ratio(symbol: str, minutes: int = 30) -> float:
    """Return current X‑minute volume ÷ avg historical X‑minute volume.
    Stub returns 1.0. Replace with Alpaca bars call."""
    # TODO: replace with API call
    return 1.0

def get_spread_pct(symbol: str) -> float:
    """Return bid‑ask spread % (ask‑bid)/mid. Stub = 0.001.
    Replace with live quotes feed."""
    return 0.001

def spy_recent_return(minutes: int = SPY_RET_WINDOW_MIN) -> float:
    """Return SPY percentage change over last *minutes* using yfinance 5‑m bars."""
    try:
        bars = yf.download("SPY", period="1d", interval="5m", progress=False)
        if len(bars) < minutes//5 + 1:
            return 0.0
        recent = bars["Close"].pct_change().tail(minutes//5)
        return float((recent + 1).prod() - 1)
    except Exception:
        return 0.0

# -------- Screener logic (daily) ---------------------------------------------

def daily_screen(symbols: list[str]) -> pd.DataFrame:
    rows = []
    for sym in symbols:
        df = yf.download(sym, period="3mo", interval="1d", auto_adjust=False, progress=False)
        if df.empty or len(df) < 50:
            continue
        close = df["Close"].dropna(); vol = df["Volume"].dropna()
        close_val   = float(close.iloc[-1]); ema50_val = float(ema(close,50).iloc[-1])
        ema200_val  = float(ema(close,200).iloc[-1]); rsi_val = float(rsi(close).iloc[-1])
        macd_line, signal_line = macd(close);
        macd_val = float(macd_line.iloc[-1]); signal_val = float(signal_line.iloc[-1])
        atr_pct  = float(atr(df).iloc[-1] / close_val)
        vol_ratio = float(vol.iloc[-1] / vol.rolling(20).mean().iloc[-1])
        pct_up   = float((close.pct_change() > 0.01).tail(20).sum() / 20)
        score = int((close_val>ema50_val>ema200_val) + (rsi_val>55) + (macd_val>signal_val) + (vol_ratio>VOLUME_MULT_DAILY) + (pct_up>=UP_PCT_DAYS) + (atr_pct>=ATR_PCT_THRESHOLD))
        rows.append({"Ticker":sym,"Price":round(close_val,2),"Score":score,"ATR%":f"{atr_pct*100:.2f}%"})
    return pd.DataFrame(rows)

# -------- Execution gate ------------------------------------------------------

def trade_allowed(symbol: str) -> bool:
    if get_intraday_vol_ratio(symbol) < LIVE_VOL_THRESHOLD:
        return False
    if get_spread_pct(symbol) > LIVE_SPREAD_MAX:
        return False
    if spy_recent_return() < SPY_RET_MIN:
        return False
    return True

# ──────────────────── Streamlit UI ────────────────────
st.set_page_config(page_title="1% Upside Screener + Live Filters", layout="wide")
st.title("🚀 Intraday‑Aware 1% Screener")

st.sidebar.header("Settings")
input_syms = st.sidebar.text_area("Tickers", "AAPL,MSFT,NVDA,AMZN,GOOGL,TSLA")
syms = [s.strip().upper() for s in input_syms.split(',') if s.strip()]
min_score = st.sidebar.slider("Min daily score", 0, 6, DEFAULT_MIN_SCORE)

if st.sidebar.button("Run Daily Screener"):
    daily_df = daily_screen(syms)
    if daily_df.empty:
        st.warning("No daily candidates found."); st.stop()
    daily_df = daily_df[daily_df.Score >= min_score]
    st.subheader("Daily Candidates (pre‑market)")
    st.dataframe(daily_df, use_container_width=True)

    st.subheader("Live Filters Status (stubbed)")
    live_rows = []
    for sym in daily_df.Ticker:
        ok = trade_allowed(sym)
        live_rows.append({"Ticker": sym, "Live OK": ok, "VolRatio": get_intraday_vol_ratio(sym), "Spread%": get_spread_pct(sym)})
    st.dataframe(pd.DataFrame(live_rows), use_container_width=True)

st.caption("v8 – integrates intraday volume, spread, and SPY context filters. Live data calls are stubbed; wire them to your broker API and remove the stubs.")
