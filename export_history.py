"""Export candle history for XAUUSD (or another symbol) from the logged-in MT5 terminal to CSV.

    py -3.12 export_history.py                 # XAUUSD, as many bars as the terminal will give
    py -3.12 export_history.py --instrument EURUSD --m1-bars 60000

Read-only: it only reads candles. Run run_backtest.py afterwards.
MT5 limits how much history it hands out ("Max bars in chart" under Tools > Options > Charts); raise it and
let the terminal download history (scroll the chart back) for a longer sample.
"""
from __future__ import annotations

import argparse
import json
import statistics
import hashlib
from datetime import datetime, timezone
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from jarvis.broker.mt5_gateway import MT5Gateway
from jarvis.config import Settings
from jarvis.history_io import write_candles_csv

DEFAULT_COUNTS = {"M1": 100000, "M5": 40000, "M15": 20000, "H1": 8000}


def fetch_with_fallback(gateway, instrument, timeframe, count):
    while count >= 500:
        rows = gateway.fetch_bars(instrument, timeframe, count)
        if rows:
            return rows
        count //= 2
    return None


def fetch_m1_with_spread(gateway, symbol, count):
    """Same candles and timestamp convention as gateway.fetch_bars, plus each bar's spread in price units."""
    from datetime import datetime, timezone
    info = gateway.mt5.symbol_info(symbol)
    while count >= 500:
        rates = gateway.mt5.copy_rates_from_pos(symbol, getattr(gateway.mt5, "TIMEFRAME_M1"), 1, int(count))
        if rates is not None and len(rates):
            rows = []
            for row in sorted(rates, key=lambda r: int(r["time"])):
                close = datetime.fromtimestamp(int(row["time"]) - gateway.server_utc_offset_hours * 3600 + 60, timezone.utc)
                rows.append({"timestamp": close.isoformat(), "open": float(row["open"]), "high": float(row["high"]),
                             "low": float(row["low"]), "close": float(row["close"]), "volume": float(row["tick_volume"]),
                             "spread": float(row["spread"]) * float(info.point)})
            return rows
        count //= 2
    return None


def read_contract(gateway, symbol):
    """Symbol specification and a cross-check of the money value of a price move, straight from the broker."""
    mt5 = gateway.mt5
    info = mt5.symbol_info(symbol)
    contract = {"broker_symbol": symbol}
    for key, attr in (("contract_size", "trade_contract_size"), ("tick_size", "trade_tick_size"), ("tick_value", "trade_tick_value"),
                      ("tick_value_profit", "trade_tick_value_profit"), ("tick_value_loss", "trade_tick_value_loss"),
                      ("volume_min", "volume_min"), ("volume_max", "volume_max"), ("volume_step", "volume_step"),
                      ("digits", "digits"), ("point", "point"), ("stops_level", "trade_stops_level"),
                      ("freeze_level", "trade_freeze_level"), ("swap_long", "swap_long"), ("swap_short", "swap_short"),
                      ("currency_profit", "currency_profit"), ("trade_mode", "trade_mode")):
        value = getattr(info, attr, None)
        if value is not None:
            contract[key] = value
    try:
        price = float(info.ask) or float(info.bid)
        profit = mt5.order_calc_profit(mt5.ORDER_TYPE_BUY, symbol, 1.0, price, price + 1.0)
        if profit is not None:
            contract["calc_profit_1lot_1unit_move"] = float(profit)
    except Exception as error:
        contract["calc_profit_note"] = f"order_calc_profit failed: {type(error).__name__}"
    return contract


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--instrument", default=Settings.load(ROOT / "config.json").instrument)
    parser.add_argument("--out", default=str(ROOT / "data" / "history"))
    parser.add_argument("--m1-bars", type=int, default=DEFAULT_COUNTS["M1"])
    args = parser.parse_args()

    settings = Settings.load(ROOT / "config.json")
    gateway = MT5Gateway(settings.symbol_aliases, broker_name=settings.broker_name, read_only=settings.research_only, terminal_path=settings.mt5_terminal_path,
                         expected_server=settings.expected_server, expected_login=settings.expected_login,
                         max_quote_age_seconds=settings.max_quote_age_seconds,
                         server_utc_offset_hours=settings.mt5_server_utc_offset_hours)
    if not gateway.connect():
        print(f"Cannot connect to MT5: {gateway.last_error}")
        return 1
    source_status = gateway.status()
    if settings.broker_name == "deriv" and not source_status.get("identity_verified"):
        gateway.shutdown()
        print("Cannot export: the pinned Deriv demo identity is unverified.")
        return 1
    symbol = gateway.resolve_symbol(args.instrument)
    if not symbol:
        print(f"No enabled MT5 symbol matches {args.instrument}. Log into the account that lists it, then retry.")
        return 1
    out = Path(args.out) / args.instrument
    counts = dict(DEFAULT_COUNTS, M1=args.m1_bars)
    exported, problems = {}, []
    for timeframe, count in counts.items():
        print(f"{timeframe}: requesting up to {count} candles (large requests can take a minute)...", flush=True)
        try:
            rows = (fetch_m1_with_spread(gateway, symbol, count) if timeframe == "M1"
                    else fetch_with_fallback(gateway, args.instrument, timeframe, count))
            if not rows:
                problems.append(f"{timeframe}: no data returned ({gateway.last_error})")
                print(problems[-1])
                continue
            write_candles_csv(out / f"{timeframe}.csv", rows)
            exported[timeframe] = len(rows)
            print(f"{timeframe}: {len(rows)} candles, {rows[0]['timestamp']} -> {rows[-1]['timestamp']}", flush=True)
        except Exception as error:   # one bad timeframe must not stop the others or the spread measurement
            problems.append(f"{timeframe}: {type(error).__name__}: {error}")
            print(problems[-1])

    # Typical spread over the exported M1 window (MT5 stores the bar's spread in points).
    meta = {"instrument": args.instrument, "broker_symbol": symbol, "exported_candles": exported}
    try:
        frame = getattr(gateway.mt5, "TIMEFRAME_M1")
        rates = gateway.mt5.copy_rates_from_pos(symbol, frame, 1, min(counts["M1"], 20000))
        info = gateway.mt5.symbol_info(symbol)
        if rates is not None and info is not None and len(rates):
            spreads = [int(row["spread"]) for row in rates if int(row["spread"]) > 0]
            if spreads:
                meta.update({"point": info.point, "median_spread_points": statistics.median(spreads),
                             "p90_spread_points": sorted(spreads)[int(len(spreads) * 0.9)],
                             "median_spread_price": statistics.median(spreads) * info.point})
    except Exception as error:
        meta["spread_note"] = f"could not read bar spreads: {type(error).__name__}"
    try:
        meta["contract"] = read_contract(gateway, symbol)
        account = gateway.mt5.account_info()
        if account is not None:
            meta["account_equity"] = float(account.equity)
    except Exception as error:
        meta["contract_note"] = f"could not read the symbol specification: {type(error).__name__}"
    # Recheck identity after collection; never certify data if the account changed.
    final_status = gateway.status()
    if settings.broker_name == "deriv" and (not final_status.get("identity_verified") or final_status.get("login") != source_status.get("login")):
        gateway.shutdown()
        raise RuntimeError("Deriv identity changed during export; data is not certified for research.")
    meta["source"] = {"broker": settings.broker_name, "server": source_status.get("server"),
                      "login": source_status.get("login"), "account_type": source_status.get("account_type"),
                      "identity_verified": source_status.get("identity_verified"),
                      "exported_at_utc": datetime.now(timezone.utc).isoformat(), "read_only": True}
    meta["file_sha256"] = {f"{tf}.csv": hashlib.sha256((out / f"{tf}.csv").read_bytes()).hexdigest() for tf in exported}
    out.mkdir(parents=True, exist_ok=True)
    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"\nSaved to {out}. Typical spread: {meta.get('median_spread_price', 'unknown')} (price units).")
    if problems:
        print("Some timeframes failed; run_backtest builds a missing M5/M15/H1 from a finer one when it can:")
        for line in problems:
            print("  -", line)
    if "M1" not in exported:
        print("M1 candles are required for the scalping backtest. Fix the problem above and run this again.")
        return 1
    gateway.shutdown()
    print("Next: run_backtest.bat (Deriv export provenance is required).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
