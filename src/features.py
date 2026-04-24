import numpy as np
import pandas as pd
from pathlib import Path
from dataclasses import dataclass
from typing import Optional, List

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
