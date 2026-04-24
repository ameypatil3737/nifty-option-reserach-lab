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
Historical / Live Market Data
        ↓
Feature Engineering
EMA | ATR | Price Gaps | Volatility | Spike Filters
        ↓
Signal Engine
PE / CE Entry Logic
        ↓
Risk Manager
Max Trade Loss | Daily Loss Cap | Position Limit
        ↓
Execution Layer
Paper / Live Trading via Broker API
        ↓
Monitoring
Google Sheets | Logs | Research Outputs
