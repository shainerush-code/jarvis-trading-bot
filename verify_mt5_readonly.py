from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

import MetaTrader5 as mt5  # type: ignore[import-not-found]

from jarvis.broker.mt5_gateway import MT5Gateway
from jarvis.config import Settings


def main() -> int:
    settings = Settings.load(ROOT / "config.json")
    gateway = MT5Gateway(settings.symbol_aliases, broker_name=settings.broker_name, read_only=settings.research_only, terminal_path=settings.mt5_terminal_path,
                         expected_server=settings.expected_server,
                         expected_login=settings.expected_login,
                         max_quote_age_seconds=settings.max_quote_age_seconds,
                         server_utc_offset_hours=settings.mt5_server_utc_offset_hours)
    try:
        status = gateway.status()
        report = {"connector_version": mt5.__version__,
                  "connected": status.get("connected"), "terminal_path": status.get("terminal_path"),
                  "terminal_company": status.get("terminal_company"),
                  "account_type": status.get("account_type"), "server": status.get("server"),
                  "server_match": status.get("server_match"),
                  "identity_verified": status.get("identity_verified"),
                  "trade_allowed": status.get("trade_allowed"),
                  "execution_enabled": False, "reason": status.get("reason"),
                  "server_utc_offset_hours": settings.mt5_server_utc_offset_hours,
                  "account_snapshot_read": False, "symbols": [], "history_rows": None}
        if status.get("connected"):
            account = gateway.account_snapshot()
            report["account_snapshot_read"] = account is not None
            report["account_currency"] = account.get("currency") if account else None
            report["open_position_count"] = len(account.get("open_positions", [])) if account else None
            report["pending_order_count"] = len(account.get("pending_orders", [])) if account else None
            for canonical in settings.watchlist:
                symbol = gateway.resolve_symbol(canonical)
                quote = gateway.quote(canonical) if symbol else None
                candles = gateway.fetch_bars(canonical, "M1", 3) if symbol else None
                report["symbols"].append({"requested": canonical, "resolved": symbol,
                                          "quote_read": quote is not None,
                                          "quote_stale": quote.get("stale") if quote else None,
                                          "completed_m1_bars": len(candles or [])})
            report["history_rows"] = len(gateway.trade_history(days=30, limit=1000))
        print(json.dumps(report, indent=2))
        return 0 if status.get("connected") else 1
    finally:
        gateway.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
