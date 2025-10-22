# screener_app.py – 1% Upside Screener (v10.6 – final scalar-safe + debug)
"""
A Streamlit app that screens for stocks likely to move +1% intraday,
using YFinance historical data and Alpaca intraday metrics.

✅ Fixes in v10.6:
- All Series → scalar .item() unwrapping
- No chained comparisons
- Explicit bool() casting
- Debug mode prints types + values for diagnostics
"""

from __future__ import annotations
import os
from datetime import datetime, timezone, timedelta
import warnings
import pandas as pd
import streamlit as st
import yfinance as yf

# Alpaca imports
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame

# -----------------------
# Setup
# -----------------------
warnings.filterwarnings("ignore", category=FutureWarning)
st.set_page_config(page_title="1Percent Screener", layout="wide")
st.title("📈 1Percent Stock Screener (v10.6)")

# -----------------------
# Alpaca credentials
# -----------------------
ALPACA_KEY = os.getenv("ALPACA_KEY", st.secrets.get("alpaca_key"))
ALPACA_SECRET = os.getenv("ALPACA_SECRET", st.secrets.get("alpaca_secret"))

if not ALPACA_KEY or not ALPACA_SECRET:
    st.error("❌ Alpaca API keys missing – add to environment or .streamlit/secrets.toml")
    st.stop()

hist_client = StockHistoricalDataClient(ALPACA_KEY, ALPACA_SECRET)

# -----------------------
# Helpers
# -----------------------
def ema(series: pd.Series, window: int) -> pd.Series:
    return series.ewm(span=window, adjust=False).mean()

def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))

def _normalize_alpaca_df(df: pd.DataFrame, symbol: str) -> pd.DataFrame:
    if df.empty:
        return df
    if isinstance(df.index, pd.MultiIndex):
        try:
            df = df.xs(symbol, level="symbol")
        except Exception:
            df = df.droplevel(0)
    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)
    return df.sort_index()

def get_intraday_vol_ratio(symbol: str, window_days: int = 30, slice_minutes: int = 15) -> float:
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=window_days)
    try:
        req = StockBarsRequest(
            symbol_or_symbols=symbol,
            timeframe=TimeFrame(slice_minutes, "Minute"),
            start=start,
            end=now,
        )
        bars = hist_client.get_stock_bars(req).df
        bars = _normalize_alpaca_df(bars, symbol)
        if bars.empty:
            return 0.0
        latest_vol = float(bars["volume"].iloc[-1])
        times = pd.DatetimeIndex(bars.index)
        last_time = times[-1].time()
        mean_vol = bars.groupby(times.time)["volume"].mean()
        mean_slice = float(mean_vol.get(last_time, 0.0))
        return (latest_vol / mean_slice) if mean_slice else 0.0
    except Exception as e:
        st.warning(f"⚠️ Alpaca volume error for {symbol}: {e}")
        return 0.0

def get_spread_pct(symbol: str) -> float:
    """Placeholder for Alpaca quote API."""
    return 0.001

def spy_recent_return(minutes: int = 30) -> float:
    bars = yf.download("SPY", period="1d", interval="5m", progress=False)
    if len(bars) < minutes // 5 + 1:
        return 0.0
    recent = bars["Close"].pct_change().tail(minutes // 5)
    return float((recent + 1).prod() - 1)

# -----------------------
# Screener logic
# -----------------------
DEFAULT_TICKERS = "AAPL,MSFT,NVDA,AMZN,GOOGL,META,TSLA,AMD,CRM,ADBE"
ATR_PCT_THRESHOLD = float(st.secrets.get("ATR_PCT_THRESHOLD", 0.015))
VOLUME_MULT = float(st.secrets.get("VOLUME_MULT", 1.5))
UP_PCT_DAYS = float(st.secrets.get("UP_PCT_DAYS", 0.3))
DEFAULT_MIN_SCORE = int(st.secrets.get("DEFAULT_MIN_SCORE", 3))

def screen_stocks(tickers: list[str], debug=False) -> pd.DataFrame:
    rows = []
    for ticker in tickers:
        try:
            df = yf.download(ticker, period="6mo", interval="1d", progress=False, auto_adjust=False)
            if df.empty or len(df) < 50:
                if debug: st.info(f"{ticker}: insufficient daily history.")
                continue

            close_s = df["Close"].dropna()

            # --- Scalar-safe values ---
            price = close_s.iloc[-1].item() if hasattr(close_s.iloc[-1], "item") else float(close_s.iloc[-1])
            ema50_val = ema(close_s, 50).iloc[-1].item()
            ema200_val = ema(close_s, 200).iloc[-1].item()
            rsi_val = rsi(close_s).iloc[-1].item()

            macd_line = ema(close_s, 12) - ema(close_s, 26)
            macd_diff_last = macd_line.diff().iloc[-1].item()
            macd_cross_flag = bool(macd_diff_last > 0.0)

            pct_up_series = (df["Close"].pct_change() > 0.01).rolling(20).mean()
            pct_up_val = pct_up_series.iloc[-1].item() if hasattr(pct_up_series.iloc[-1], "item") else float(pct_up_series.iloc[-1])

            atr_series = (df["High"] - df["Low"]).rolling(14).mean()
            atr_mean_val = atr_series.iloc[-1].item()
            atr_pct_val = atr_mean_val / price if price else 0.0

            vol_ratio_val = float(get_intraday_vol_ratio(ticker))
            spread_pct_val = float(get_spread_pct(ticker))

            # --- Explicit comparisons (no chained) ---
            trend_ok = bool((price > ema50_val) and (ema50_val > ema200_val))
            rsi_ok = bool(rsi_val > 55.0)
            macd_ok = bool(macd_cross_flag)
            vol_ok = bool(vol_ratio_val > VOLUME_MULT)
            up_ok = bool(pct_up_val > UP_PCT_DAYS)
            atr_ok = bool(atr_pct_val > ATR_PCT_THRESHOLD)

            score = int(trend_ok) + int(rsi_ok) + int(macd_ok) + int(vol_ok) + int(up_ok) + int(atr_ok)

            if debug:
                st.write(
                    f"{ticker} → "
                    f"price={price:.2f}({type(price).__name__}), ema50={ema50_val:.2f}, ema200={ema200_val:.2f}, "
                    f"trend={trend_ok}, rsi={rsi_val:.1f}, macd_ok={macd_ok}, "
                    f"vol×20={vol_ratio_val:.2f}, up1%20d={pct_up_val:.2f}, atr%={atr_pct_val*100:.2f}%"
                )

            rows.append({
                "Ticker": ticker,
                "Price": round(price, 2),
                "Score": score,
                "RSI": round(rsi_val, 1),
                "Vol×20": round(vol_ratio_val, 2),
                "%Up1%(20d)": f"{int(pct_up_val * 100)}%",
                "ATR%": f"{atr_pct_val * 100:.2f}%",
                "Spread%": f"{spread_pct_val * 100:.2f}%",
            })
        except Exception as e:
            st.warning(f"⚠️ {ticker} error: {e}")
            continue
    return pd.DataFrame(rows)

# -----------------------
# UI
# -----------------------
st.sidebar.header("⚙️ Settings")
user_tickers = st.sidebar.text_area("Tickers (comma-separated)", DEFAULT_TICKERS)
tickers = [t.strip().upper() for t in user_tickers.split(",") if t.strip()]
min_score = st.sidebar.slider("Minimum Score", 0, 6, DEFAULT_MIN_SCORE)
debug_toggle = st.sidebar.checkbox("Show per-ticker debug", value=False)

if st.sidebar.button("▶️ Run Screener"):
    st.write(f"• ATR% ≥ {ATR_PCT_THRESHOLD*100:.2f}%  • Volume > {VOLUME_MULT}×  • UpDays ≥ {int(UP_PCT_DAYS*100)}%")
    with st.spinner("Running screener..."):
        df = screen_stocks(tickers, debug=debug_toggle)

    if df.empty:
        st.warning("⚠️ No qualifying stocks found.")
    else:
        top_df = df[df["Score"] >= min_score].sort_values("Score", ascending=False)
        st.subheader(f"Top Candidates (Score ≥ {min_score})")
        st.dataframe(top_df, use_container_width=True)

st.caption("✅ v10.6 — all Series → scalars, bool() safe comparisons, optional debug output.")
