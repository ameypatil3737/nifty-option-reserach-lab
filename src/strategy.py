import numpy as np
import pandas as pd
from pathlib import Path
from dataclasses import dataclass
from typing import Optional, List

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
