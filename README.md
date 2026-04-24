# NIFTY Options Research Lab

A production-style quantitative trading research project for systematic NIFTY options strategies, covering backtesting, signal generation, risk controls, execution workflow, and monitoring.

## Project Highlights

- Built a rule-based options selling research framework for NIFTY derivatives
- Designed 5-minute signal generation logic using price deviation, EMA trend filters, ATR volatility filters, and spike protection
- Added risk controls including max loss per trade, daily loss cap, and position limits
- Integrated structured trade logging and monitoring through Google Sheets
- Prepared deployment-ready scripts for cloud/VPS execution

## Architecture

```text
                ┌──────────────────────┐
                │  Market Data (Live / Historical) │
                └────────────┬─────────┘
                             ↓
                ┌──────────────────────┐
                │ Feature Engineering  │
                │ EMA | ATR | Gaps     │
                └────────────┬─────────┘
                             ↓
                ┌──────────────────────┐
                │   Signal Engine      │
                │ CE / PE Logic        │
                └────────────┬─────────┘
                             ↓
                ┌──────────────────────┐
                │   Risk Manager       │
                │ SL | Daily Cap       │
                └────────────┬─────────┘
                             ↓
                ┌──────────────────────┐
                │ Execution Layer      │
                │ Zerodha API / Paper  │
                └────────────┬─────────┘
                             ↓
                ┌──────────────────────┐
                │ Monitoring & Logs    │
                │ Google Sheets / Logs │
                └──────────────────────┘
## Tech Stack

- Python
- Pandas / NumPy
- Jupyter Notebook
- Zerodha Kite API
- Google Sheets API
- Shell Scripts
- VPS (DigitalOcean)

## Use Cases

- Backtesting NIFTY options strategies using historical data  
- Running structured paper trading workflows  
- Building automated trading systems with risk controls  
- Monitoring live trades via Google Sheets dashboards  
- Experimenting with quantitative and rule-based trading models



## 📊 Strategy Performance (Backtest)

- Total Trades: 800+  
- Win Rate: ~55–60%  
- Strategy Type: Options Selling (Premium Decay)  
- Holding Period: Intraday / Short Duration  

### Key Observations

- Majority of profits come from **time decay (theta)**  
- Losses are controlled using **strict stop-loss rules**  
- Strategy avoids trading during **high volatility spikes**  
- Consistent edge achieved through **probability-based entries**

> Note: Performance is based on historical backtesting and may vary in live market conditions.
## 🧠 Strategy Logic

The strategy is designed around identifying **high-probability premium selling opportunities** using structured signals and risk filters.

### 1. Entry Logic

- Trades are triggered when price moves significantly away from a reference level  
- Separate logic for:
  - PE (Put Selling)
  - CE (Call Selling)

Example:
- Market moves UP → Sell PUT (mean reversion expected)
- Market moves DOWN → Sell CALL  

---

### 2. Trend Filter (EMA)

- Uses Exponential Moving Averages (EMA)
- Helps determine overall market direction  

Rules:
- EMA Fast > EMA Slow → Bullish bias  
- EMA Fast < EMA Slow → Bearish bias  

---

### 3. Volatility Filter (ATR)

- Uses Average True Range (ATR)
- Avoids trades during high volatility  

Why:
- High volatility = unpredictable moves  
- Low volatility = better premium decay  

---

### 4. Spike Protection

- Detects sudden large moves in price  
- Avoids entering trades during spikes  

Purpose:
- Prevents entering just before sharp reversals  

---

### 5. Risk Management

- Max Loss per Trade (e.g., ₹2000)  
- Daily Loss Limit (e.g., ₹4000)  
- Max Open Positions control  

---

### 6. Exit Logic

- Target: Premium decay (e.g., 70% decay)  
- Stop Loss: Premium increase (e.g., 50%)  

---

### 7. Monitoring

- All trades logged to Google Sheets  
- Real-time tracking of:
  - Open positions  
  - Closed PnL  
  - Strategy signals  

---

### Summary

This is a **rule-based quantitative system** combining:

- Price action  
- Trend detection  
- Volatility control  
- Risk management  

to generate consistent trading signals.

## Disclaimer

This project is intended for educational and research purposes only.  
It does not constitute financial advice or a recommendation to trade.  

Trading in derivatives, especially options, involves significant risk, including the potential loss of capital.  
Use this system at your own discretion and responsibility.
