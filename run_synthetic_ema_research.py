from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from jarvis.config import Settings
from jarvis.scalp_research.ema_crossover import EmaCrossoverParams, apply_annual_swap, simulate_ema_crossover
from jarvis.scalp_research.experiment import costs_from, load_research_data
from jarvis.scalp_research.params import BASELINE
from jarvis.scalp_research.sim import segment_bounds, simulate
from jarvis.scalp_research.stats import summarize

SYMBOLS = ("FX Vol 20", "FX Vol 40", "FX Vol 60", "FX Vol 80", "FX Vol 99",
           "SFX Vol 20", "SFX Vol 40", "SFX Vol 60")


def _percentile(values: list[float], percentile: float) -> float | None:
    values = sorted(value for value in values if value > 0 and math.isfinite(value))
    if not values:
        return None
    index = min(len(values) - 1, max(0, math.ceil(percentile * len(values)) - 1))
    return values[index]


def _attach_baseline_costs(trades: list[dict[str, Any]], data, slippage: float,
                           commission_per_lot_rt: float, costs) -> None:
    base = data.bars["M1"]
    indices = {bar.timestamp.isoformat(): index for index, bar in enumerate(base)}
    for trade in trades:
        entry_index = indices[trade["entry_timestamp"]]
        exit_index = indices[trade["exit_timestamp"]]
        if data.spreads is not None:
            entry_spread = data.spreads[entry_index] if data.spreads[entry_index] > 0 else costs.spread
            exit_spread = data.spreads[exit_index] if data.spreads[exit_index] > 0 else costs.spread
        else:
            entry_spread = exit_spread = costs.spread
        trade["spread_cost_per_unit"] = round(
            entry_spread if trade["direction"] == "BUY" else exit_spread, 8)
        trade["slippage_cost_per_unit"] = round(2 * slippage, 8)
        trade["commission_cost_per_unit"] = round(commission_per_lot_rt / costs.contract_size, 8)
        trade["holding_seconds"] = max(0.0, (base[exit_index].timestamp - base[entry_index].timestamp).total_seconds())


def _cash_metrics(trades: list[dict[str, Any]], volume: float, payout: float,
                  starting_equity: float | None) -> dict[str, Any]:
    pnl = [float(row["net_pnl_per_unit"]) * payout * volume for row in trades]
    wins = [value for value in pnl if value > 0]
    losses = [value for value in pnl if value < 0]
    gross_profit, gross_loss = sum(wins), abs(sum(losses))
    average = statistics.mean(pnl) if pnl else None
    if len(pnl) > 1:
        se = statistics.stdev(pnl) / math.sqrt(len(pnl))
        ci95 = [average - 1.96 * se, average + 1.96 * se]
    else:
        ci95 = [None, None]
    balance = starting_equity or 0.0
    peak, max_drawdown = balance, 0.0
    for value in pnl:
        balance += value
        peak = max(peak, balance)
        max_drawdown = max(max_drawdown, peak - balance)
    scale = payout * volume
    sum_component = lambda key: sum(float(row.get(key, 0.0) or 0.0) for row in trades) * scale
    return {
        "trades": len(pnl),
        "win_pct": round(100 * len(wins) / len(pnl), 2) if pnl else None,
        "expectancy_usd_per_trade_at_minimum_volume": round(average, 6) if average is not None else None,
        "expectancy_ci95_usd_per_trade_at_minimum_volume": [round(x, 6) if x is not None else None for x in ci95],
        "profit_factor": round(gross_profit / gross_loss, 6) if gross_loss else ("INF" if gross_profit else None),
        "net_usd_at_min_lot": round(sum(pnl), 6),
        "gross_usd_at_min_lot": round(sum(float(row.get("gross_pnl_per_unit", 0.0)) for row in trades) * scale, 6),
        "max_drawdown_usd_at_min_lot": round(max_drawdown, 6),
        "max_drawdown_pct_of_starting_equity": (round(max_drawdown / starting_equity * 100, 4)
                                                  if starting_equity and starting_equity > 0 else None),
        "avg_holding_hours": (round(statistics.mean(float(row.get("holding_seconds", 0.0))
                                      for row in trades) / 3600, 3) if trades else None),
        "spread_cost_usd_at_min_lot": round(sum_component("spread_cost_per_unit"), 6),
        "slippage_cost_usd_at_min_lot": round(sum_component("slippage_cost_per_unit"), 6),
        "commission_cost_usd_at_min_lot": round(sum_component("commission_cost_per_unit"), 6),
        "swap_charge_usd_at_min_lot": round(-sum_component("swap_pnl_per_unit"), 6),
    }


def _run_one_symbol(symbol: str, args: dict[str, Any]) -> dict[str, Any]:
    folder = Path(args["data_root"]) / symbol
    data = load_research_data(folder)
    base = data.bars["M1"]
    bounds = segment_bounds(len(base))
    if len(base) <= 300:
        raise ValueError(f"Not enough M1 history for {symbol}.")
    contract = data.meta.get("contract", {})
    volume = float(contract.get("volume_min") or 0.0)
    volume_step = float(contract.get("volume_step") or 0.0)
    volume_max = float(contract.get("volume_max") or 0.0)
    contract_size = float(contract.get("contract_size") or 0.0)
    payout = float(contract.get("calc_profit_1lot_1unit_move") or 0.0)
    if min(volume, volume_step, volume_max, contract_size, payout) <= 0:
        raise ValueError(f"Incomplete broker contract specification for {symbol}; backtest refused.")
    spreads = data.spreads
    costs = costs_from(data.meta, spread=None, slippage=args["slippage_per_side"],
                       commission_per_lot=args["commission_per_lot_round_turn"])
    equity = float(data.meta.get("account_equity") or 0.0) or None
    params_off = EmaCrossoverParams(args["fast_period"], args["slow_period"], False,
                                    args["trend_period"])
    params_on = EmaCrossoverParams(args["fast_period"], args["slow_period"], True,
                                   args["trend_period"])
    if params_on.warmup_bars > bounds["development"][0]:
        raise ValueError(f"The configured warmup ({params_on.warmup_bars}) does not fit the shared split for {symbol}.")

    segments: dict[str, Any] = {}
    segment_dates: dict[str, list[str]] = {}
    for name, (start, end) in bounds.items():
        segment_dates[name] = [base[start].timestamp.isoformat(), base[end - 1].timestamp.isoformat()]
        baseline_trades = simulate(BASELINE, data.bars, start, end, costs, mode="bidask",
                                   spreads=spreads, instrument=symbol)
        _attach_baseline_costs(baseline_trades, data, args["slippage_per_side"],
                               args["commission_per_lot_round_turn"], costs)
        apply_annual_swap(baseline_trades,
                          swap_long_annual_pct=float(contract.get("swap_long") or 0.0),
                          swap_short_annual_pct=float(contract.get("swap_short") or 0.0),
                          contract_size=contract_size,
                          profit_per_price_unit_per_lot=payout)
        params_map = {"ema20_50_no_filter": params_off, "ema20_50_200_filter": params_on}
        strategies = {"jarvis_baseline_scalping_auto": _cash_metrics(
                          baseline_trades, volume, payout, equity)}
        baseline_r = summarize(baseline_trades, risk_pct=1.0)
        strategies["jarvis_baseline_scalping_auto"]["expectancy_r"] = (
            round(baseline_r["exp_r"], 6) if baseline_r["exp_r"] is not None else None)
        strategies["jarvis_baseline_scalping_auto"]["max_drawdown_pct_at_1pct_risk"] = round(
            baseline_r["max_dd_pct"], 4)
        for variant, params in params_map.items():
            trades = simulate_ema_crossover(base, start, end, costs, spreads=spreads,
                                            instrument=symbol, params=params)
            apply_annual_swap(trades,
                              swap_long_annual_pct=float(contract.get("swap_long") or 0.0),
                              swap_short_annual_pct=float(contract.get("swap_short") or 0.0),
                              contract_size=contract_size,
                              profit_per_price_unit_per_lot=payout)
            strategies[variant] = _cash_metrics(trades, volume, payout, equity)
        segments[name] = strategies

    all_spreads = [float(value) for value in (spreads or []) if float(value) > 0]
    stop_points = float(contract.get("stops_level") or 0.0)
    point = float(contract.get("point") or 0.0)
    stop_distance = stop_points * point
    minimum_stop_risk = stop_distance * payout * volume
    sizing = {
        "backtest_volume_lots": volume,
        "broker_volume_step_lots": volume_step,
        "broker_volume_max_lots": volume_max,
        "risk_sized_lots": None,
        "risk_sizing_reason": "The moving-average crossover defines no protective stop; fixed-risk lot sizing cannot be calculated.",
        "minimum_stop_distance_price_units": round(stop_distance, 5),
        "minimum_lot_loss_at_minimum_stop_usd": round(minimum_stop_risk, 6),
        "account_equity_snapshot_usd": equity,
        "risk_budget_reference_pct": args["risk_budget_reference_pct"],
        "risk_budget_reference_usd": round(equity * args["risk_budget_reference_pct"] / 100, 6) if equity else None,
        "minimum_stop_risk_pct_of_snapshot_equity": round(minimum_stop_risk / equity * 100, 4)
            if equity else None,
        "minimum_stop_distance_fits_reference_budget": minimum_stop_risk <= equity * args["risk_budget_reference_pct"] / 100
            if equity else None,
    }
    return {
        "symbol": symbol,
        "history": {"m1_bars": len(base), "start_utc": base[0].timestamp.isoformat(),
                    "end_utc": base[-1].timestamp.isoformat(), "fingerprint": data.fingerprint()},
        "contract": {key: contract.get(key) for key in (
            "broker_symbol", "contract_size", "tick_size", "tick_value", "volume_min", "volume_max",
            "volume_step", "digits", "point", "stops_level", "swap_long", "swap_short",
            "currency_profit", "calc_profit_1lot_1unit_move")},
        "spread": {"bar_spread_series_used": spreads is not None,
                   "median_price_units_full_history": round(statistics.median(all_spreads), 5)
                       if all_spreads else None,
                   "p90_price_units_full_history": round(_percentile(all_spreads, 0.90), 5)
                       if all_spreads else None,
                   "fallback_median_price_units": data.meta.get("median_spread_price")},
        "sizing": sizing,
        "segment_dates_utc": segment_dates,
        "segments": segments,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Signal-only synthetic-index EMA crossover research; never sends orders.")
    parser.add_argument("--data-root", type=Path, default=ROOT / "data" / "history")
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "research" / "ema_crossover_results.json")
    parser.add_argument("--fast-period", type=int, default=20)
    parser.add_argument("--slow-period", type=int, default=50)
    parser.add_argument("--trend-period", type=int, default=200)
    parser.add_argument("--slippage-per-side", type=float, default=None,
                        help="Price units per side; defaults to Jarvis config or 0.15.")
    parser.add_argument("--commission-per-lot-round-turn", type=float, default=None,
                        help="USD per lot round turn; defaults to Jarvis config or 0.")
    parser.add_argument("--risk-budget-reference-pct", type=float, default=1.0,
                        help="Reference value for the minimum-stop-distance diagnostic; not read from or applied to orders.")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--symbols", nargs="+", choices=SYMBOLS, default=list(SYMBOLS))
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    if args.slippage_per_side is not None and args.slippage_per_side < 0:
        parser.error("--slippage-per-side cannot be negative")
    if args.commission_per_lot_round_turn is not None and args.commission_per_lot_round_turn < 0:
        parser.error("--commission-per-lot-round-turn cannot be negative")
    if not 0 < args.risk_budget_reference_pct <= 100:
        parser.error("--risk-budget-reference-pct must be greater than zero and at most 100")

    settings = Settings.load(ROOT / "config.json")
    if settings.broker_name == "deriv":
        raise RuntimeError("This legacy research runner requires a Deriv cost-model audit. Use the Deriv export and run_backtest.py baseline meanwhile; Weltrade assumptions are not accepted.")
    payload = {
        "data_root": str(args.data_root.resolve()),
        "fast_period": args.fast_period,
        "slow_period": args.slow_period,
        "trend_period": args.trend_period,
        "slippage_per_side": args.slippage_per_side if args.slippage_per_side is not None
            else settings.assumed_slippage_price,
        "commission_per_lot_round_turn": args.commission_per_lot_round_turn
            if args.commission_per_lot_round_turn is not None else settings.commission_per_lot_round_turn,
        "risk_budget_reference_pct": args.risk_budget_reference_pct,
    }
    # Validate the fixed default and optional trend-filter configurations before starting workers.
    EmaCrossoverParams(payload["fast_period"], payload["slow_period"], False, payload["trend_period"])
    EmaCrossoverParams(payload["fast_period"], payload["slow_period"], True, payload["trend_period"])
    results: dict[str, Any] = {}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        pending = {pool.submit(_run_one_symbol, symbol, payload): symbol for symbol in args.symbols}
        for future in as_completed(pending):
            symbol = pending[future]
            result = future.result()
            results[symbol] = result
            print(f"Completed {symbol}: {result['history']['m1_bars']} M1 bars", flush=True)
    ordered_results = {symbol: results[symbol] for symbol in args.symbols}
    output = {
        "schema_version": 1,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "execution_safety": {"runtime_config_mode": settings.mode,
                             "runtime_live_enabled": bool(settings.live_enabled),
                             "runtime_trading_enabled": bool(settings.trading_enabled),
                             "runtime_risk_budget_pct": settings.risk_budget_pct,
                             "orders_submitted": False, "broker_connection_used": False,
                             "module_has_broker_access": False},
        "methodology": {
            "strategies": ["Jarvis scalping_auto baseline", "EMA20/EMA50 crossover, 200 EMA filter off",
                           "EMA20/EMA50 crossover, 200 EMA filter on"],
            "split": "First 60% development, next 20% validation, final 20% out-of-sample by M1 bar index per instrument; same boundaries for every strategy.",
            "warmup": "The first 205 M1 bars are excluded from trade entries; earlier bars are only indicator warmup.",
            "signals": "Crossover uses the last two completed M1 closes; entry is at the next M1 open.",
            "exit": "Close at the next M1 open after an opposite completed crossover; any remaining position is marked out at the segment's final close.",
            "fills": "M1 candles are bid bars. Buys pay the observed next-bar spread at entry; shorts pay it when covered. Slippage is charged on both sides.",
            "commission": "Configured round-turn commission is included (current SyntX account export and Weltrade SyntX account terms report no commission).",
            "swap": "The MT5 snapshot long/short values match Weltrade's published annual percentages and are accrued pro-rata by elapsed holding time. This approximates overnight rollover; exact charge times, the weekly triple-charge day, and historical rate changes are not reproduced.",
            "sizing": "All P&L is translated at the broker's minimum lot for that symbol. Fixed-risk sizing is unavailable because the crossover strategy has no protective stop.",
            "baseline": "Existing Jarvis baseline is run with its unchanged parameters and the same bars, spread series, slippage, commission, swap adjustment, and segment boundaries.",
            "limitations": ["No tick-level path, queueing, variable execution latency, partial fills, margin usage, stop-out, or broker rejections are modeled.",
                            "Swap rates are a single export snapshot. Pro-rata accrual does not reproduce exact overnight rollovers, the weekly triple charge, or later rate changes.",
                            "The close-based strategy has no stop-loss or take-profit; reported drawdown is at the fixed minimum lot and is not a risk-budget sizing recommendation.",
                            "The historical window is about ten weeks and each instrument's 20% holdout is about two weeks; results are not evidence of future profitability."]
        },
        "cost_assumptions": {"slippage_price_units_each_side": payload["slippage_per_side"],
                             "commission_usd_per_lot_round_turn": payload["commission_per_lot_round_turn"],
                             "spread_source": "per-bar MT5 M1 spread series; metadata median only as fallback",
                             "swap_source": "MT5 contract snapshot, cross-checked against Weltrade annual percentages; pro-rata holding-time approximation"},
        "results": ordered_results,
    }
    output_path = args.output.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Saved research results to {output_path}")
    print(f"Live enabled in loaded config: {output['execution_safety']['runtime_live_enabled']}; "
          f"trading enabled in loaded config: {output['execution_safety']['runtime_trading_enabled']}; "
          f"orders submitted: {output['execution_safety']['orders_submitted']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
