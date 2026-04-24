# Example config only. Do not commit real secrets.

ENABLE_LIVE_ORDERS = False
DRY_RUN_LOG_ONLY = True

SPOT_PARQUET_PATH = "./data/nifty_spot_filtered_for_options.parquet"
OPTIONS_PARQUET_PATH = "./data/nifty_options_survivor_raw.parquet"
OUTPUT_DIR = "./research_outputs"

GOOGLE_CREDENTIALS_PATH = "/root/algo/Credentials.json"
ZERODHA_TOKEN_PATH = "/root/algo/zerodha_access_token.json"

TIMEZONE = "Asia/Kolkata"
MARKET_START_TIME = "09:00"
MARKET_END_TIME = "15:30"
