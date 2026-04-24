"""
Broker integration placeholder.

Your current uploaded notebook is a research workflow. When you move the
paper-trading/live-trading code into GitHub, put Zerodha Kite connection,
token loading, quotes, and order simulation/live order handling here.

Safety recommendation:
- Keep ENABLE_LIVE_ORDERS = False by default.
- Never commit API keys or access tokens.
"""

from pathlib import Path
import json


def load_zerodha_token(token_path: str):
    """Load Zerodha token JSON from a local/server path that is not committed."""
    path = Path(token_path)
    if not path.exists():
        raise FileNotFoundError(f"Zerodha token file not found: {path}")
    return json.loads(path.read_text())
