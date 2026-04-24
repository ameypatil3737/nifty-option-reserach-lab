"""
Risk management helpers for paper/live trading.

Use these checks before any live-order transition.
"""


def is_live_trading_allowed(enable_live_orders: bool, dry_run_log_only: bool) -> bool:
    """Return True only when live trading is explicitly enabled and dry-run is off."""
    return bool(enable_live_orders) and not bool(dry_run_log_only)


def check_daily_loss_limit(today_pnl: float, max_daily_loss: float) -> bool:
    """Return True if trading should be blocked for the day."""
    return today_pnl <= -abs(max_daily_loss)


def check_trade_loss_limit(open_trade_pnl: float, max_loss_per_trade: float) -> bool:
    """Return True if a trade should be force-exited."""
    return open_trade_pnl <= -abs(max_loss_per_trade)
