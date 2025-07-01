
# 1percent

🚀 **1% Upside Daily Stock Screener** — A Streamlit‑based MVP that identifies stocks likely to move **≥ 1% intraday** using trend, momentum, volume, and ATR filters. Perfect for traders seeking early alpha signals.

---

## ✨ Features

- Screens a custom universe of tickers (e.g., S&P 500)
- Applies six technical filters:
  1. Price > 50 EMA > 200 EMA (bullish trend)  
  2. RSI(14) > 55  
  3. MACD > Signal  
  4. Volume > 1.2 × 20‑day average  
  5. ≥30% of past 20 days up ≥1%  
  6. ATR% ≥ threshold (e.g., ≥0.8%)
- Scores each stock (0–6) based on filters passed
- Displays **top 5 candidates** scoring above a user-defined threshold
- All thresholds configurable via `.streamlit/secrets.toml` (Streamlit secrets)

---

## 🔧 Installation

```bash
git clone https://github.com/yourusername/1percent.git
cd 1percent

