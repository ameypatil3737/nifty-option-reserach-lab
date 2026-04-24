import numpy as np
import pandas as pd
from pathlib import Path
from dataclasses import dataclass
from typing import Optional, List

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
