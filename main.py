"""
NIFTY Options Research Lab - exported from notebook.

This script was generated from:
notebooks/nifty_options_research_lab.ipynb

Use this for local/server runs after setting the parquet paths.
Credentials and tokens are intentionally not included.
"""

import os
from pathlib import Path

# Optional environment overrides:
# export SPOT_PARQUET_PATH="/path/to/spot.parquet"
# export OPTIONS_PARQUET_PATH="/path/to/options.parquet"
# export OUTPUT_DIR="./research_outputs"

# %% [Cell 1]
# ============================================================
# 1. IMPORTS
# ============================================================
import warnings
warnings.filterwarnings("ignore")

import os
from pathlib import Path
from dataclasses import dataclass
from typing import Optional, List

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from sklearn.model_selection import train_test_split
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    roc_auc_score
)
from sklearn.tree import DecisionTreeClassifier, export_text
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression

pd.set_option("display.max_columns", 200)
pd.set_option("display.width", 220)


# %% [Cell 2]
# ============================================================
# 2. CONFIGURATION
# ============================================================
SPOT_PARQUET_PATH = os.getenv("SPOT_PARQUET_PATH", "./data/nifty_spot_filtered_for_options.parquet")
OPTIONS_PARQUET_PATH = os.getenv("OPTIONS_PARQUET_PATH", "./data/nifty_options_survivor_raw.parquet")

OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "./research_outputs"))
OUTPUT_DIR.mkdir(exist_ok=True, parents=True)

SPOT_TIMEFRAME_MINUTES = 1
SIGNAL_TIMEFRAME_MINUTES = 5

CONFIG = {
    "pe_gap": 30,
    "ce_gap": 20,
    "pe_symbol_gap": 100,
    "ce_symbol_gap": 100,
    "pe_reset_gap": 60,
    "ce_reset_gap": 40,
    "max_move_filter_points": 30,
    "max_atr_pct": 0.8,
    "ema_fast_span": 20,
    "ema_slow_span": 50,
    "atr_window": 14,
    "rv_window": 20,
    "lookahead_bars": 12,
    "entry_start_time": "09:20",
    "entry_end_time": "15:15",
    "entry_cutoff_time": "14:30",
}

PARAM_GRID = {
    "pe_gap": [10, 15, 20, 25, 30],
    "ce_gap": [10, 15, 20, 25],
    "pe_symbol_gap": [50, 100, 150],
    "ce_symbol_gap": [50, 100, 150],
    "max_move_filter_points": [10, 15, 20, 30],
    "max_atr_pct": [0.3, 0.5, 0.8, 1.2],
}

RUN_FULL_GRID_SEARCH = False
ROW_LIMIT_SPOT = None
ROW_LIMIT_OPTIONS = None


# %% [Cell 4]
# ============================================================
# 3. HELPER FUNCTIONS
# ============================================================
def ensure_datetime(df: pd.DataFrame, col: str = "datetime") -> pd.DataFrame:
    out = df.copy()
    out[col] = pd.to_datetime(out[col])
    return out

def get_entry_window_mask(dt_series: pd.Series, start_time: str, end_time: str, cutoff_time: Optional[str] = None) -> pd.Series:
    hhmm = dt_series.dt.strftime("%H:%M")
    mask = (hhmm >= start_time) & (hhmm <= end_time)
    if cutoff_time is not None:
        mask = mask & (hhmm <= cutoff_time)
    return mask

def floor_to_step(value: float, step: int = 50) -> int:
    return int(np.floor(value / step) * step)

def ceil_to_step(value: float, step: int = 50) -> int:
    return int(np.ceil(value / step) * step)

def compute_true_range(df: pd.DataFrame, high_col: str, low_col: str, close_col: str) -> pd.Series:
    prev_close = df[close_col].shift(1)
    tr1 = df[high_col] - df[low_col]
    tr2 = (df[high_col] - prev_close).abs()
    tr3 = (df[low_col] - prev_close).abs()
    return pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

def realized_volatility(close: pd.Series, window: int = 20) -> pd.Series:
    returns = np.log(close / close.shift(1))
    return returns.rolling(window).std()

def add_spot_indicators(spot_df: pd.DataFrame, config: dict) -> pd.DataFrame:
    df = spot_df.copy()
    df["ema_fast"] = df["spot_close"].ewm(span=config["ema_fast_span"], adjust=False).mean()
    df["ema_slow"] = df["spot_close"].ewm(span=config["ema_slow_span"], adjust=False).mean()
    df["trend"] = np.where(
        df["ema_fast"] > df["ema_slow"], "BULLISH",
        np.where(df["ema_fast"] < df["ema_slow"], "BEARISH", "UNKNOWN")
    )
    df["tr"] = compute_true_range(df, "spot_high", "spot_low", "spot_close")
    df["atr_points"] = df["tr"].rolling(config["atr_window"]).mean()
    df["atr_pct"] = (df["atr_points"] / df["spot_close"]) * 100
    df["rv20"] = realized_volatility(df["spot_close"], config["rv_window"])
    df["recent_move"] = (df["spot_close"] - df["spot_close"].shift(1)).abs()
    df["trend_strength"] = (df["ema_fast"] - df["ema_slow"]).abs()
    return df

def resample_spot_to_signal_tf(spot_df: pd.DataFrame, timeframe_minutes: int = 5) -> pd.DataFrame:
    df = spot_df.copy().set_index("datetime")
    agg = df.resample(f"{timeframe_minutes}min").agg({
        "spot_open": "first",
        "spot_high": "max",
        "spot_low": "min",
        "spot_close": "last",
        "spot_volume": "sum"
    }).dropna().reset_index()
    return agg

def resample_options_to_signal_tf(options_df: pd.DataFrame, timeframe_minutes: int = 5) -> pd.DataFrame:
    grouped = []
    for keys, g in options_df.groupby(["symbol", "right", "strike_price", "expirydate"], dropna=False):
        gg = g.set_index("datetime").sort_index().resample(f"{timeframe_minutes}min").agg({
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "open_interest": "last",
            "volume": "sum",
            "trade_date": "last",
            "days_to_expiry": "last"
        }).dropna(subset=["open", "high", "low", "close"]).reset_index()
        gg["symbol"] = keys[0]
        gg["right"] = keys[1]
        gg["strike_price"] = keys[2]
        gg["expirydate"] = keys[3]
        grouped.append(gg)
    return pd.concat(grouped, ignore_index=True) if grouped else pd.DataFrame()

def choose_option_strike(spot_price: float, side: str, symbol_gap: int, strike_step: int = 50) -> int:
    if side == "PE":
        return floor_to_step(spot_price - symbol_gap, strike_step)
    elif side == "CE":
        return ceil_to_step(spot_price + symbol_gap, strike_step)
    raise ValueError(f"Unknown side: {side}")

def get_next_expiry(expiry_series: pd.Series, trade_dt: pd.Timestamp) -> Optional[pd.Timestamp]:
    valid = sorted(pd.to_datetime(expiry_series.dropna().unique()))
    for e in valid:
        e = pd.Timestamp(e)
        if e >= trade_dt.normalize():
            return e
    return None


# %% [Cell 5]
# ============================================================
# 4. LOAD DATA
# ============================================================
spot_df = pd.read_parquet(SPOT_PARQUET_PATH)
opt_df = pd.read_parquet(OPTIONS_PARQUET_PATH)

if ROW_LIMIT_SPOT is not None:
    spot_df = spot_df.head(ROW_LIMIT_SPOT).copy()

if ROW_LIMIT_OPTIONS is not None:
    opt_df = opt_df.head(ROW_LIMIT_OPTIONS).copy()

print("Spot shape   :", spot_df.shape)
print("Options shape:", opt_df.shape)

display(spot_df.head())
display(opt_df.head())


# %% [Cell 6]
# ============================================================
# 5. STANDARDIZE COLUMN TYPES
# ============================================================
spot_df = ensure_datetime(spot_df, "datetime")
opt_df = ensure_datetime(opt_df, "datetime")

if "expirydate" in opt_df.columns:
    opt_df["expirydate"] = pd.to_datetime(opt_df["expirydate"])

if "trade_date" in opt_df.columns:
    opt_df["trade_date"] = pd.to_datetime(opt_df["trade_date"], errors="coerce")

spot_df = spot_df.sort_values("datetime").drop_duplicates(subset=["datetime"]).reset_index(drop=True)
opt_df = opt_df.sort_values(["datetime", "right", "strike_price"]).drop_duplicates(subset=["datetime", "symbol"]).reset_index(drop=True)

print("Spot datetime range   :", spot_df["datetime"].min(), "to", spot_df["datetime"].max())
print("Options datetime range:", opt_df["datetime"].min(), "to", opt_df["datetime"].max())
print("Option rights:", opt_df["right"].dropna().unique())


# %% [Cell 7]
# ============================================================
# 6. RESAMPLE TO SIGNAL TIMEFRAME
# ============================================================
if SIGNAL_TIMEFRAME_MINUTES != SPOT_TIMEFRAME_MINUTES:
    spot_sig = resample_spot_to_signal_tf(spot_df, SIGNAL_TIMEFRAME_MINUTES)
else:
    spot_sig = spot_df.copy()

opt_sig = resample_options_to_signal_tf(opt_df, SIGNAL_TIMEFRAME_MINUTES)

print("Signal timeframe spot shape   :", spot_sig.shape)
print("Signal timeframe options shape:", opt_sig.shape)
display(spot_sig.head())
display(opt_sig.head())


# %% [Cell 8]
# ============================================================
# 7. ADD SPOT INDICATORS
# ============================================================
spot_sig = add_spot_indicators(spot_sig, CONFIG)
spot_sig["in_entry_window"] = get_entry_window_mask(
    spot_sig["datetime"],
    start_time=CONFIG["entry_start_time"],
    end_time=CONFIG["entry_end_time"],
    cutoff_time=CONFIG["entry_cutoff_time"],
)
display(spot_sig.head(30))


# %% [Cell 10]
# ============================================================
# 8. FUTURE LABELING HELPERS
# ============================================================
def add_future_outcome_columns(df: pd.DataFrame, lookahead_bars: int) -> pd.DataFrame:
    out = df.copy()

    future_min = []
    future_max = []
    future_close = []

    closes = out["spot_close"].values
    n = len(out)

    for i in range(n):
        start = i + 1
        end = min(i + 1 + lookahead_bars, n)
        if start >= end:
            future_min.append(np.nan)
            future_max.append(np.nan)
            future_close.append(np.nan)
        else:
            window = closes[start:end]
            future_min.append(np.min(window))
            future_max.append(np.max(window))
            future_close.append(window[-1])

    out[f"future_min_{lookahead_bars}"] = future_min
    out[f"future_max_{lookahead_bars}"] = future_max
    out[f"future_close_{lookahead_bars}"] = future_close

    out["favorable_ce"] = out["spot_close"] - out[f"future_min_{lookahead_bars}"]
    out["adverse_ce"] = out[f"future_max_{lookahead_bars}"] - out["spot_close"]

    out["favorable_pe"] = out[f"future_max_{lookahead_bars}"] - out["spot_close"]
    out["adverse_pe"] = out["spot_close"] - out[f"future_min_{lookahead_bars}"]

    out["entry_quality_ce"] = out["favorable_ce"] / (out["adverse_ce"] + 1e-6)
    out["entry_quality_pe"] = out["favorable_pe"] / (out["adverse_pe"] + 1e-6)

    out["ce_good_trade"] = (out["favorable_ce"] > out["adverse_ce"]).astype(int)
    out["pe_good_trade"] = (out["favorable_pe"] > out["adverse_pe"]).astype(int)

    return out

spot_sig = add_future_outcome_columns(spot_sig, CONFIG["lookahead_bars"])
display(spot_sig.head(20))


# %% [Cell 11]
# ============================================================
# 9. OPTION PRICE LOOKUP PREPARATION
# ============================================================
opt_lookup = opt_sig.copy()
opt_lookup["expirydate"] = pd.to_datetime(opt_lookup["expirydate"])
opt_lookup["datetime"] = pd.to_datetime(opt_lookup["datetime"])
opt_lookup = opt_lookup.sort_values(["datetime", "expirydate", "right", "strike_price"]).reset_index(drop=True)
opt_lookup_idx = opt_lookup.set_index(["datetime", "expirydate", "right", "strike_price"]).sort_index()
print("Prepared option lookup index.")


# %% [Cell 12]
# ============================================================
# 10. STRATEGY SIMULATION / SIGNAL ENGINE
# ============================================================
@dataclass
class StrategyConfig:
    pe_gap: int
    ce_gap: int
    pe_symbol_gap: int
    ce_symbol_gap: int
    pe_reset_gap: int
    ce_reset_gap: int
    max_move_filter_points: float
    max_atr_pct: float
    lookahead_bars: int

def fetch_option_price(
    lookup_idx: pd.DataFrame,
    dt: pd.Timestamp,
    expiry: pd.Timestamp,
    right: str,
    strike: int,
    price_col: str = "close"
) -> Optional[float]:
    try:
        row = lookup_idx.loc[(dt, expiry, right, strike)]
        if isinstance(row, pd.DataFrame):
            return float(row[price_col].iloc[0])
        return float(row[price_col])
    except Exception:
        return np.nan

def simulate_signals(
    spot_features: pd.DataFrame,
    option_lookup_idx: pd.DataFrame,
    opt_sig_df: pd.DataFrame,
    cfg: StrategyConfig,
    strike_step: int = 50,
) -> pd.DataFrame:
    df = spot_features.copy().reset_index(drop=True)
    pe_last_ref = None
    ce_last_ref = None
    records = []

    all_expiries = pd.Series(opt_sig_df["expirydate"].dropna().unique())

    for i, row in df.iterrows():
        dt = row["datetime"]
        spot = row["spot_close"]
        trend = row["trend"]

        if pe_last_ref is None:
            pe_last_ref = spot
        if ce_last_ref is None:
            ce_last_ref = spot

        in_entry_window = bool(row["in_entry_window"])
        skip_recent_move = bool(row["recent_move"] > cfg.max_move_filter_points) if pd.notna(row["recent_move"]) else False
        skip_volatility = bool(row["atr_pct"] > cfg.max_atr_pct) if pd.notna(row["atr_pct"]) else False

        pe_price_diff = spot - pe_last_ref
        ce_price_diff = ce_last_ref - spot

        pe_gap_ready = pe_price_diff >= cfg.pe_gap
        ce_gap_ready = ce_price_diff >= cfg.ce_gap
        pe_reset_gap_flag = pe_price_diff >= cfg.pe_reset_gap
        ce_reset_gap_flag = ce_price_diff >= cfg.ce_reset_gap

        allow_pe = trend == "BULLISH"
        allow_ce = trend == "BEARISH"

        pe_signal = in_entry_window and allow_pe and pe_gap_ready and (not skip_recent_move) and (not skip_volatility)
        ce_signal = in_entry_window and allow_ce and ce_gap_ready and (not skip_recent_move) and (not skip_volatility)

        if pe_reset_gap_flag:
            pe_last_ref = spot
        if ce_reset_gap_flag:
            ce_last_ref = spot

        chosen_side = None
        chosen_strike = np.nan
        chosen_expiry = pd.NaT
        option_entry_px = np.nan
        option_exit_px = np.nan
        signal_reason = ""

        if pe_signal and not ce_signal:
            chosen_side = "PE"
            pe_last_ref = spot
            signal_reason = f"Spot up by {pe_price_diff:.1f} points from PE ref | trend={trend}"
            chosen_strike = choose_option_strike(spot, "PE", cfg.pe_symbol_gap, strike_step)
        elif ce_signal and not pe_signal:
            chosen_side = "CE"
            ce_last_ref = spot
            signal_reason = f"Spot down by {ce_price_diff:.1f} points from CE ref | trend={trend}"
            chosen_strike = choose_option_strike(spot, "CE", cfg.ce_symbol_gap, strike_step)

        if chosen_side is not None:
            expiry = get_next_expiry(all_expiries, dt)
            chosen_expiry = expiry
            if expiry is not None:
                option_entry_px = fetch_option_price(option_lookup_idx, dt, expiry, chosen_side, int(chosen_strike), "close")
                exit_idx = min(i + cfg.lookahead_bars, len(df) - 1)
                exit_dt = df.loc[exit_idx, "datetime"]
                option_exit_px = fetch_option_price(option_lookup_idx, exit_dt, expiry, chosen_side, int(chosen_strike), "close")

        rec = row.to_dict()
        rec.update({
            "pe_last_ref": pe_last_ref,
            "ce_last_ref": ce_last_ref,
            "pe_price_diff": pe_price_diff,
            "ce_price_diff": ce_price_diff,
            "pe_gap_ready": int(pe_gap_ready),
            "ce_gap_ready": int(ce_gap_ready),
            "pe_reset_gap_flag": int(pe_reset_gap_flag),
            "ce_reset_gap_flag": int(ce_reset_gap_flag),
            "allow_pe": int(allow_pe),
            "allow_ce": int(allow_ce),
            "skip_recent_move_flag": int(skip_recent_move),
            "skip_volatility_flag": int(skip_volatility),
            "pe_signal": int(pe_signal),
            "ce_signal": int(ce_signal),
            "any_signal": int(pe_signal or ce_signal),
            "signal_side": chosen_side,
            "signal_reason": signal_reason,
            "selected_strike": chosen_strike,
            "selected_expiry": chosen_expiry,
            "option_entry_px": option_entry_px,
            "option_exit_px": option_exit_px,
        })
        records.append(rec)

    out = pd.DataFrame(records)

    out["option_proxy_pnl"] = np.where(
        out["signal_side"].isin(["PE", "CE"]),
        out["option_entry_px"] - out["option_exit_px"],
        np.nan
    )
    out["future_good_trade"] = np.where(
        out["signal_side"] == "CE",
        out["ce_good_trade"],
        np.where(out["signal_side"] == "PE", out["pe_good_trade"], np.nan)
    )
    out["entry_quality"] = np.where(
        out["signal_side"] == "CE",
        out["entry_quality_ce"],
        np.where(out["signal_side"] == "PE", out["entry_quality_pe"], np.nan)
    )
    out["favorable_move"] = np.where(
        out["signal_side"] == "CE",
        out["favorable_ce"],
        np.where(out["signal_side"] == "PE", out["favorable_pe"], np.nan)
    )
    out["adverse_move"] = np.where(
        out["signal_side"] == "CE",
        out["adverse_ce"],
        np.where(out["signal_side"] == "PE", out["adverse_pe"], np.nan)
    )
    return out

strategy_cfg = StrategyConfig(
    pe_gap=CONFIG["pe_gap"],
    ce_gap=CONFIG["ce_gap"],
    pe_symbol_gap=CONFIG["pe_symbol_gap"],
    ce_symbol_gap=CONFIG["ce_symbol_gap"],
    pe_reset_gap=CONFIG["pe_reset_gap"],
    ce_reset_gap=CONFIG["ce_reset_gap"],
    max_move_filter_points=CONFIG["max_move_filter_points"],
    max_atr_pct=CONFIG["max_atr_pct"],
    lookahead_bars=CONFIG["lookahead_bars"],
)

research_df = simulate_signals(spot_sig, opt_lookup_idx, opt_sig, strategy_cfg)
display(research_df.head(40))


# %% [Cell 13]
# ============================================================
# 11. EXTRACT SIGNAL ROWS
# ============================================================
trades_df = research_df[research_df["any_signal"] == 1].copy().reset_index(drop=True)

print("Total signal rows:", len(trades_df))
display(trades_df.head(20))

research_df.to_csv(OUTPUT_DIR / "full_research_df.csv", index=False)
trades_df.to_csv(OUTPUT_DIR / "trade_candidates.csv", index=False)

print("Saved:")
print(OUTPUT_DIR / "full_research_df.csv")
print(OUTPUT_DIR / "trade_candidates.csv")


# %% [Cell 14]
# ============================================================
# 12. HIGH-LEVEL SUMMARY
# ============================================================
def summarize_trades(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    return pd.DataFrame({
        "metric": [
            "trade_count",
            "pe_signals",
            "ce_signals",
            "avg_favorable_move",
            "avg_adverse_move",
            "avg_entry_quality",
            "pct_good_trade_future_label",
            "avg_option_proxy_pnl",
            "pct_option_proxy_pnl_positive",
        ],
        "value": [
            len(df),
            (df["signal_side"] == "PE").sum(),
            (df["signal_side"] == "CE").sum(),
            df["favorable_move"].mean(),
            df["adverse_move"].mean(),
            df["entry_quality"].mean(),
            df["future_good_trade"].mean(),
            df["option_proxy_pnl"].mean(),
            (df["option_proxy_pnl"] > 0).mean(),
        ]
    })

summary_df = summarize_trades(trades_df)
display(summary_df)
summary_df.to_csv(OUTPUT_DIR / "summary_metrics.csv", index=False)


# %% [Cell 15]
# ============================================================
# 13. VISUALIZE BASIC RESEARCH OUTPUT
# ============================================================
if not trades_df.empty:
    plt.figure(figsize=(12, 5))
    plt.hist(trades_df["entry_quality"].dropna(), bins=40)
    plt.title("Distribution of Entry Quality")
    plt.xlabel("Entry Quality")
    plt.ylabel("Count")
    plt.show()

    plt.figure(figsize=(12, 5))
    plt.hist(trades_df["option_proxy_pnl"].dropna(), bins=40)
    plt.title("Distribution of Option Proxy PnL")
    plt.xlabel("Option Proxy PnL")
    plt.ylabel("Count")
    plt.show()

    plt.figure(figsize=(12, 5))
    plt.scatter(trades_df["adverse_move"], trades_df["favorable_move"], alpha=0.4)
    plt.title("Favorable vs Adverse Move")
    plt.xlabel("Adverse Move")
    plt.ylabel("Favorable Move")
    plt.show()


# %% [Cell 16]
# ============================================================
# 14. BINNING / CONDITION DIAGNOSTICS
# ============================================================
if not trades_df.empty:
    diag_df = trades_df.copy()
    diag_df["recent_move_bin"] = pd.cut(diag_df["recent_move"], bins=[-np.inf, 5, 10, 15, 20, 30, np.inf])
    diag_df["atr_pct_bin"] = pd.cut(diag_df["atr_pct"], bins=[-np.inf, 0.1, 0.2, 0.3, 0.5, 0.8, np.inf])

    print("Good trade rate by recent_move_bin")
    display(
        diag_df.groupby("recent_move_bin")["future_good_trade"]
        .agg(["count", "mean"])
        .rename(columns={"mean": "good_trade_rate"})
        .reset_index()
    )

    print("Good trade rate by atr_pct_bin")
    display(
        diag_df.groupby("atr_pct_bin")["future_good_trade"]
        .agg(["count", "mean"])
        .rename(columns={"mean": "good_trade_rate"})
        .reset_index()
    )

    print("Good trade rate by signal_side")
    display(
        diag_df.groupby("signal_side")["future_good_trade"]
        .agg(["count", "mean"])
        .rename(columns={"mean": "good_trade_rate"})
        .reset_index()
    )


# %% [Cell 17]
# ============================================================
# 15. CREATE ML DATASET
# ============================================================
ml_df = trades_df.copy()
ml_df = ml_df[ml_df["future_good_trade"].notna()].copy()
ml_df["future_good_trade"] = ml_df["future_good_trade"].astype(int)
ml_df["ema_spread"] = ml_df["ema_fast"] - ml_df["ema_slow"]
ml_df["time_of_day_minutes"] = ml_df["datetime"].dt.hour * 60 + ml_df["datetime"].dt.minute
ml_df["is_ce"] = (ml_df["signal_side"] == "CE").astype(int)
ml_df["is_pe"] = (ml_df["signal_side"] == "PE").astype(int)

feature_cols = [
    "spot_close",
    "ema_fast",
    "ema_slow",
    "ema_spread",
    "trend_strength",
    "atr_points",
    "atr_pct",
    "rv20",
    "recent_move",
    "pe_price_diff",
    "ce_price_diff",
    "time_of_day_minutes",
    "is_ce",
    "is_pe",
]

model_df = ml_df[feature_cols + ["future_good_trade"]].dropna().copy()
print("Model dataset shape:", model_df.shape)
display(model_df.head())


# %% [Cell 18]
# ============================================================
# 16. MODELING - DECISION TREE / RANDOM FOREST / LOGISTIC
# ============================================================
if not model_df.empty and model_df["future_good_trade"].nunique() > 1:
    X = model_df[feature_cols]
    y = model_df["future_good_trade"]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.25, random_state=42, stratify=y
    )

    models = {
        "DecisionTree": DecisionTreeClassifier(max_depth=4, min_samples_leaf=50, random_state=42),
        "RandomForest": RandomForestClassifier(n_estimators=200, max_depth=6, min_samples_leaf=30, random_state=42, n_jobs=-1),
        "LogisticRegression": LogisticRegression(max_iter=1000)
    }

    model_results = []

    for name, model in models.items():
        model.fit(X_train, y_train)
        pred = model.predict(X_test)
        proba = model.predict_proba(X_test)[:, 1] if hasattr(model, "predict_proba") else None

        row = {"model": name, "accuracy": accuracy_score(y_test, pred)}
        if proba is not None:
            row["roc_auc"] = roc_auc_score(y_test, proba)
        model_results.append(row)

        print("=" * 80)
        print(name)
        print(classification_report(y_test, pred))
        print("Confusion matrix:")
        print(confusion_matrix(y_test, pred))

        if name == "DecisionTree":
            print("\nDecision Tree Rules:")
            print(export_text(model, feature_names=list(X.columns)))

    model_results_df = pd.DataFrame(model_results)
    display(model_results_df)
    model_results_df.to_csv(OUTPUT_DIR / "model_results.csv", index=False)
else:
    print("Not enough labeled signal variety to train models.")


# %% [Cell 19]
# ============================================================
# 17. FEATURE IMPORTANCE
# ============================================================
if not model_df.empty and model_df["future_good_trade"].nunique() > 1:
    X = model_df[feature_cols]
    y = model_df["future_good_trade"]
    rf = RandomForestClassifier(n_estimators=300, max_depth=6, min_samples_leaf=30, random_state=42, n_jobs=-1)
    rf.fit(X, y)

    fi = pd.DataFrame({"feature": feature_cols, "importance": rf.feature_importances_}).sort_values("importance", ascending=False).reset_index(drop=True)
    display(fi)

    plt.figure(figsize=(12, 6))
    plt.bar(fi["feature"], fi["importance"])
    plt.xticks(rotation=60, ha="right")
    plt.title("Random Forest Feature Importance")
    plt.ylabel("Importance")
    plt.show()

    fi.to_csv(OUTPUT_DIR / "feature_importance.csv", index=False)


# %% [Cell 20]
# ============================================================
# 18. PARAMETER SWEEP / OPTIMIZATION
# ============================================================
def evaluate_strategy_run(run_df: pd.DataFrame) -> dict:
    trades = run_df[run_df["any_signal"] == 1].copy()
    if trades.empty:
        return {"trade_count": 0, "good_trade_rate": np.nan, "avg_entry_quality": np.nan, "avg_option_proxy_pnl": np.nan}
    return {
        "trade_count": len(trades),
        "good_trade_rate": trades["future_good_trade"].mean(),
        "avg_entry_quality": trades["entry_quality"].mean(),
        "avg_option_proxy_pnl": trades["option_proxy_pnl"].mean(),
    }

def quick_parameter_search(spot_features: pd.DataFrame, option_lookup_idx: pd.DataFrame, opt_sig_df: pd.DataFrame, base_config: dict) -> pd.DataFrame:
    rows = []
    for pe_gap in PARAM_GRID["pe_gap"]:
        for ce_gap in PARAM_GRID["ce_gap"]:
            for pe_symbol_gap in PARAM_GRID["pe_symbol_gap"]:
                for ce_symbol_gap in PARAM_GRID["ce_symbol_gap"]:
                    for max_move_filter_points in PARAM_GRID["max_move_filter_points"]:
                        for max_atr_pct in PARAM_GRID["max_atr_pct"]:
                            cfg = StrategyConfig(
                                pe_gap=pe_gap,
                                ce_gap=ce_gap,
                                pe_symbol_gap=pe_symbol_gap,
                                ce_symbol_gap=ce_symbol_gap,
                                pe_reset_gap=pe_gap * 2,
                                ce_reset_gap=ce_gap * 2,
                                max_move_filter_points=max_move_filter_points,
                                max_atr_pct=max_atr_pct,
                                lookahead_bars=base_config["lookahead_bars"],
                            )
                            run_df = simulate_signals(spot_features, option_lookup_idx, opt_sig_df, cfg)
                            metrics = evaluate_strategy_run(run_df)
                            rows.append({
                                "pe_gap": pe_gap,
                                "ce_gap": ce_gap,
                                "pe_symbol_gap": pe_symbol_gap,
                                "ce_symbol_gap": ce_symbol_gap,
                                "max_move_filter_points": max_move_filter_points,
                                "max_atr_pct": max_atr_pct,
                                **metrics,
                            })
    return pd.DataFrame(rows)

if RUN_FULL_GRID_SEARCH:
    grid_results = quick_parameter_search(spot_sig, opt_lookup_idx, opt_sig, CONFIG)
    grid_results = grid_results.sort_values(["good_trade_rate", "avg_entry_quality", "avg_option_proxy_pnl"], ascending=[False, False, False]).reset_index(drop=True)
    display(grid_results.head(20))
    grid_results.to_csv(OUTPUT_DIR / "grid_search_results.csv", index=False)
    print("Saved:", OUTPUT_DIR / "grid_search_results.csv")
else:
    print("RUN_FULL_GRID_SEARCH is False. Turn it on only when you are ready for a heavier run.")


# %% [Cell 21]
# ============================================================
# 19. LIGHTWEIGHT SENSITIVITY TESTS
# ============================================================
def single_param_sensitivity(param_name: str, values: List, base_cfg: dict, spot_features: pd.DataFrame, option_lookup_idx: pd.DataFrame, opt_sig_df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for val in values:
        cfg_dict = dict(base_cfg)
        cfg_dict[param_name] = val
        cfg_dict["pe_reset_gap"] = cfg_dict["pe_gap"] * 2
        cfg_dict["ce_reset_gap"] = cfg_dict["ce_gap"] * 2

        cfg = StrategyConfig(
            pe_gap=cfg_dict["pe_gap"],
            ce_gap=cfg_dict["ce_gap"],
            pe_symbol_gap=cfg_dict["pe_symbol_gap"],
            ce_symbol_gap=cfg_dict["ce_symbol_gap"],
            pe_reset_gap=cfg_dict["pe_reset_gap"],
            ce_reset_gap=cfg_dict["ce_reset_gap"],
            max_move_filter_points=cfg_dict["max_move_filter_points"],
            max_atr_pct=cfg_dict["max_atr_pct"],
            lookahead_bars=cfg_dict["lookahead_bars"],
        )
        run_df = simulate_signals(spot_features, option_lookup_idx, opt_sig_df, cfg)
        metrics = evaluate_strategy_run(run_df)
        rows.append({param_name: val, **metrics})
    return pd.DataFrame(rows)

for param_name, values in [
    ("pe_gap", PARAM_GRID["pe_gap"]),
    ("ce_gap", PARAM_GRID["ce_gap"]),
    ("pe_symbol_gap", PARAM_GRID["pe_symbol_gap"]),
    ("ce_symbol_gap", PARAM_GRID["ce_symbol_gap"]),
    ("max_move_filter_points", PARAM_GRID["max_move_filter_points"]),
    ("max_atr_pct", PARAM_GRID["max_atr_pct"]),
]:
    res = single_param_sensitivity(param_name, values, CONFIG, spot_sig, opt_lookup_idx, opt_sig)
    print("\n", "=" * 80)
    print("Sensitivity:", param_name)
    display(res)
    res.to_csv(OUTPUT_DIR / f"sensitivity_{param_name}.csv", index=False)


# %% [Cell 22]
# ============================================================
# 20. OPTIONAL: EXPORT BEST-WORKING FILTERED TRADESET
# ============================================================
if not trades_df.empty:
    best_trades = trades_df[
        (trades_df["entry_quality"] >= trades_df["entry_quality"].quantile(0.70)) &
        (trades_df["future_good_trade"] == 1)
    ].copy()

    best_trades.to_csv(OUTPUT_DIR / "best_trades_subset.csv", index=False)
    print("Saved:", OUTPUT_DIR / "best_trades_subset.csv")
    display(best_trades.head(20))


# %% [Cell 23]
# ============================================================
# 21. YEAR-WISE PERFORMANCE SPLIT
# ============================================================
if not trades_df.empty:
    yr = trades_df.copy()
    yr["year"] = yr["datetime"].dt.year

    year_summary = (
        yr.groupby("year")
        .agg(
            trade_count=("signal_side", "size"),
            good_trade_rate=("future_good_trade", "mean"),
            avg_entry_quality=("entry_quality", "mean"),
            avg_option_proxy_pnl=("option_proxy_pnl", "mean"),
        )
        .reset_index()
    )

    display(year_summary)
    year_summary.to_csv(OUTPUT_DIR / "yearwise_summary.csv", index=False)


# %% [Cell 24]
# ============================================================
# 22. SAVE FINAL NOTEBOOK-FRIENDLY TABLES
# ============================================================
final_exports = {
    "spot_signal_features.parquet": spot_sig,
    "research_signal_rows.parquet": research_df,
    "trade_candidates.parquet": trades_df,
}

for fname, dfx in final_exports.items():
    dfx.to_parquet(OUTPUT_DIR / fname, index=False)

print("Parquet exports completed:")
for fname in final_exports:
    print(" -", OUTPUT_DIR / fname)
