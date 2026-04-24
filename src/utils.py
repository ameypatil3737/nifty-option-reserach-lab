import numpy as np
import pandas as pd
from pathlib import Path
from dataclasses import dataclass
from typing import Optional, List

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
