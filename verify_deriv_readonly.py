"""Verify the pinned Deriv demo connection; no order requests or account login calls."""
from __future__ import annotations

import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from jarvis.broker.mt5_gateway import MT5Gateway
from jarvis.config import Settings


def main() -> int:
    settings = Settings.load(ROOT / "config.json")
    errors = settings.validate()
    if errors or settings.broker_name != "deriv" or not settings.research_only or settings.trading_enabled or settings.live_enabled:
        raise RuntimeError("Deriv verification requires a valid pinned research-only config with orders OFF: " + "; ".join(errors))
    gateway = MT5Gateway(settings.symbol_aliases, broker_name="deriv", read_only=True,
                         terminal_path=settings.mt5_terminal_path, expected_server=settings.expected_server,
                         expected_login=settings.expected_login,
                         server_utc_offset_hours=settings.mt5_server_utc_offset_hours)
    report = {"verified_at_utc": datetime.now(timezone.utc).isoformat(), "order_execution": "OFF", "symbols": []}
    try:
        status = gateway.status()
        report["connection"] = status
        if not status.get("identity_verified") or status.get("account_type") != "DEMO":
            print(json.dumps(report, indent=2))
            return 1
        healthy = True
        for instrument in settings.watchlist:
            symbol = gateway.resolve_symbol(instrument)
            quote = gateway.quote(instrument) if symbol else None
            spec = gateway.symbol_spec(instrument) if symbol else None
            bars = gateway.fetch_bars(instrument, "M1", 10) if symbol else None
            conversion = None
            if quote:
                conversion = gateway.mt5.order_calc_profit(gateway.mt5.ORDER_TYPE_BUY, symbol, 1.0,
                                                           float(quote["ask"]), float(quote["ask"]) + 1.0)
            row = {"requested": instrument, "symbol": symbol, "quote": quote, "contract": spec,
                   "completed_m1_bars": len(bars or []), "profit_calc_usd_per_price_unit_per_lot": conversion}
            if spec and (not spec.get("tick_size") or not spec.get("tick_value")):
                row["tick_metadata_note"] = "MT5 returned zero tick metadata; preserved without substitution. Profit calculation is an independent read-only conversion check."
            healthy &= bool(symbol and quote and not quote.get("stale") and bars and conversion is not None
                            and math.isfinite(float(conversion)) and conversion > 0)
            report["symbols"].append(row)
        report["verified"] = bool(healthy)
        out = ROOT / "data" / "deriv_connection_verification.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2, default=str))
        return 0 if healthy else 1
    finally:
        gateway.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())

