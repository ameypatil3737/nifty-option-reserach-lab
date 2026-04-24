# NIFTY Options Research Lab

A Python research and paper-trading workflow for systematic NIFTY options strategy analysis.

This repository is created from the uploaded notebook:

`notebooks/nifty_options_research_lab.ipynb`

It includes:
- the actual research notebook,
- an exported runnable Python script,
- modular source files,
- server setup scripts,
- cron schedule template,
- requirements file,
- and safe GitHub defaults to avoid leaking credentials.

---

## Project Structure

```text
nifty-options-research-lab-upload-ready/
├── README.md
├── main.py
├── requirements.txt
├── .gitignore
├── config.example.py
├── start_algo.sh
├── config/
│   └── settings.example.env
├── data/
│   └── README.md
├── logs/
│   └── .gitkeep
├── notebooks/
│   └── nifty_options_research_lab.ipynb
├── research_outputs/
│   └── .gitkeep
├── scripts/
│   ├── setup_server.sh
│   ├── run_research_local.sh
│   └── cron_market_hours.txt
└── src/
    ├── __init__.py
    ├── broker.py
    ├── features.py
    ├── google_sheets.py
    ├── labels.py
    ├── risk_manager.py
    ├── strategy.py
    └── utils.py
```

---

## What This Project Does

The notebook/script is designed to:

1. Load NIFTY spot and options parquet files.
2. Resample data to a 5-minute signal timeframe.
3. Add market indicators such as:
   - EMA fast / EMA slow
   - ATR
   - ATR percentage
   - realized volatility
   - recent move
4. Simulate PE and CE signal logic.
5. Create future-looking labels from historical data.
6. Evaluate entry quality and proxy trade outcomes.
7. Run parameter sensitivity and optimization research.
8. Export research outputs.

---

## Input Data Expected

Place these files in `data/` or pass custom paths using environment variables:

```text
data/nifty_spot_filtered_for_options.parquet
data/nifty_options_survivor_raw.parquet
```

The expected spot columns are similar to:

```text
datetime
spot_open
spot_high
spot_low
spot_close
spot_volume
```

The expected options columns are similar to:

```text
expirydate
datetime
strike_price
right
open
high
low
close
open_interest
volume
symbol
trade_date
days_to_expiry
```

---

## Local Setup

```bash
cd nifty-options-research-lab-upload-ready
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Run the exported script:

```bash
python main.py
```

Run the notebook:

```bash
jupyter notebook notebooks/nifty_options_research_lab.ipynb
```

---

## Environment Path Override

By default, `main.py` looks for:

```bash
./data/nifty_spot_filtered_for_options.parquet
./data/nifty_options_survivor_raw.parquet
```

To override:

```bash
export SPOT_PARQUET_PATH="/your/path/spot.parquet"
export OPTIONS_PARQUET_PATH="/your/path/options.parquet"
export OUTPUT_DIR="./research_outputs"
python main.py
```

---

## DigitalOcean / Ubuntu Server Setup

Upload this repo to `/root/algo` on the server.

Then run:

```bash
cd /root/algo
chmod +x scripts/setup_server.sh
./scripts/setup_server.sh
```

Manual run:

```bash
cd /root/algo
source venv/bin/activate
python main.py
```

Background run:

```bash
screen -S trading
cd /root/algo
source venv/bin/activate
python main.py
```

Detach screen:

```text
CTRL + A, then D
```

Reconnect:

```bash
screen -r trading
```

Check running screen sessions:

```bash
screen -ls
```

---

## Market-Hours Cron Automation

Timezone:

```bash
sudo timedatectl set-timezone Asia/Kolkata
timedatectl
```

Open cron:

```bash
crontab -e
```

Add:

```cron
0 9 * * 1-5 /usr/bin/pkill -f main.py; /usr/bin/screen -dmS trading /root/algo/start_algo.sh
30 15 * * 1-5 /usr/bin/pkill -f main.py
```

This means:

```text
9:00 AM IST Monday-Friday   -> start algo
3:30 PM IST Monday-Friday   -> stop algo
```

Check cron:

```bash
crontab -l
```

---

## Security: Do Not Upload Secrets

Never commit:

```text
Credentials.json
credentials.json
zerodha_access_token.json
.env
API keys
access tokens
```

These are already blocked by `.gitignore`.

---

## Safety Disclaimer

This repository is for research and paper-trading workflows.  
Live trading should be enabled only after complete validation, robust error handling, broker-order reconciliation, risk controls, and compliance review.

Default posture:

```python
ENABLE_LIVE_ORDERS = False
DRY_RUN_LOG_ONLY = True
```
