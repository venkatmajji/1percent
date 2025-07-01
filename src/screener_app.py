# screener_app.py – 1% Upside Daily Stock Screener (Scalar-safe Final Version)

from __future__ import annotations
import streamlit as st
import yfinance as yf
import pandas as pd

# ── Load thresholds from secrets ──────────────────────────────
try:
    ATR_PCT_THRESHOLD = float(st.secrets["atr_pct_threshold"])
    VOLUME_MULT = float(st.secrets["volume_mult"])
    UP_PCT_DAYS = float(st.secrets["up_pct_days"])
    DEFAULT_MIN_SCORE = int(st.secrets["min_score"])
except KeyError as exc:
    st.error(f"Missing key in secrets.toml → {exc}")
    st.stop()

# ── Indicator helpers ─────────────────────────────────────────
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
        (df["Low"] - df["Close"].shift()).abs()
    ], axis=1).max(axis=1)
    return tr.rolling(window).mean()

# ── Screener logic ─────────────────────────────────────────────
def screen_stocks(symbols: list[str]) -> pd.DataFrame:
    rows = []
    for tk in symbols:
        try:
            df = yf.download(tk, period="3mo", interval="1d", auto_adjust=False, progress=False)
        except Exception as e:
            st.warning(f"⚠️ {tk}: fetch error – {e}")
            continue
        if df.empty or len(df) < 50:
            st.warning(f"⚠️ {tk}: not enough data")
            continue

        close = df["Close"].dropna()
        close_val = float(close.iat[-1])
        ema50_val = float(ema(close, 50).iat[-1])
        ema200_val = float(ema(close, 200).iat[-1])
        rsi_val = float(rsi(close).iat[-1])
        macd_line, signal_line = macd(close)
        macd_val = float(macd_line.iat[-1])
        signal_val = float(signal_line.iat[-1])
        atr_pct_val = float(atr(df).iat[-1] / close_val)
        vol_ratio = float(df["Volume"].iat[-1] / df["Volume"].rolling(20).mean().iat[-1])
        pct_up_val = float((close.pct_change() > 0.01).tail(20).sum() / 20)

        # Scalar boolean flags only
        f_trend = (close_val > ema50_val) and (ema50_val > ema200_val)
        f_rsi = rsi_val > 55
        f_macd = macd_val > signal_val
        f_vol = vol_ratio > VOLUME_MULT
        f_up = pct_up_val >= UP_PCT_DAYS
        f_atr = atr_pct_val >= ATR_PCT_THRESHOLD

        score = int(sum([f_trend, f_rsi, f_macd, f_vol, f_up, f_atr]))
        rows.append({
            "Ticker": tk,
            "Price": round(close_val, 2),
            "Score": score,
            "RSI": round(rsi_val, 1),
            "Vol×20": round(vol_ratio, 2),
            "%Up1%(20d)": f"{pct_up_val*100:.0f}%",
            "ATR%": f"{atr_pct_val*100:.2f}%"
        })

    return pd.DataFrame(rows)

# ── Streamlit UI ───────────────────────────────────────────────
st.set_page_config(page_title="1% Upside Screener", layout="wide")
st.title("🚀 1% Upside Daily Stock Screener (Final)")

st.sidebar.header("Settings")
def_tickers = "AAPL,MSFT,NVDA,AMZN,GOOGL,TSLA,META,AMD,NFLX,AVGO"
user_input = st.sidebar.text_area("Tickers (comma-separated)", value=def_tickers)
symbols = [s.strip().upper() for s in user_input.split(",") if s.strip()]
min_score = st.sidebar.slider("Minimum Score", 0, 6, DEFAULT_MIN_SCORE)

if st.sidebar.button("Run Screener"):
    st.write("### ▶️ Current thresholds in use")
    st.write(f"• ATR% ≥ {ATR_PCT_THRESHOLD*100:.2f}%  • Volume > {VOLUME_MULT}×  • %UpDays ≥ {UP_PCT_DAYS*100:.0f}%  • Min Score {min_score}")

    with st.spinner("Screening …"):
        out_df = screen_stocks(symbols)

    if out_df.empty:
        st.warning("No data returned; check symbols or API connectivity.")
    else:
        st.write("### 🧪 Diagnostics")
        for _, row in out_df.iterrows():
            st.write(
                f"{row.Ticker}: Price ${row.Price}, Score {row.Score}, RSI {row.RSI}, "
                f"Vol×20 {row['Vol×20']}, %Up1% {row['%Up1%(20d)']}, ATR% {row.ATR%}"
            )
        top = out_df[out_df.Score >= min_score]
        if top.empty:
            st.info("No stocks met the minimum score.")
        else:
            st.subheader(f"📊 Top {len(top)} Candidate(s) (Score ≥ {min_score})")
            st.dataframe(top.head(5), use_container_width=True)

st.caption("✅ Final version with scalar-safe logic and debug outputs.")
