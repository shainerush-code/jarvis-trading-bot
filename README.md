# Jarvis — Deriv demo research

This configuration targets Deriv MT5 demo account 32477226 on `Deriv-Demo`, using `C:\Program Files\MetaTrader 5 Terminal\terminal64.exe`.
Jarvis reads the existing signed-in MT5 session; it stores no password and makes no login request.

The active watchlist is Volatility 10 Index (standard two-second variant), Boom 500 Index, and Range Break 100 Index.
`research_only=true`, `trading_enabled=false`, and `live_enabled=false` are enforced. The backend rejects order submission, position closes and demo order tests. The dashboard cannot arm execution. A real account, different login, different server or another broker is refused.

## Installation and verification

Use the supplied migration launcher. It stops the old Jarvis engine and its dashboard, archives Weltrade data/logs and replaced files, installs this configuration in the existing Jarvis directory, verifies Deriv quotes/M1 candles/contract calculations, and starts the engine and dashboard with orders OFF.
If verification fails, it leaves execution OFF and reports the failed check. It does not place a test trade or revert to an armed Weltrade setup. Existing MT5 positions are never closed or modified.

After installation use the existing `start_jarvis.bat`, `status_jarvis.bat`, `stop_jarvis.bat` and `open_dashboard.bat` in the installed Jarvis folder. `verify_deriv_readonly.py` records connection evidence in `data/deriv_connection_verification.json`.

## Deriv data and backtests

Run `collect_deriv_history.py` with Jarvis's Python 3.12 runtime to export all three instruments (up to 100,000 M1 candles plus M5/M15/H1) and produce `data/deriv_history_audit.json`. Availability depends on the terminal's downloaded history. Gaps are reported, never filled silently.

Every export records broker/server/account identity, raw contract values, a separate read-only profit-calculation conversion, per-bar spread where available, export time and file hashes. `run_backtest.py --instrument "Volatility 10 Index"` requires those Deriv source fields and unchanged export files. Repeat for the other two symbols. The default instrument is Volatility 10 Index.

The existing baseline strategy rules are unchanged and unvalidated for Deriv. Baseline replay uses its configured commission/slippage assumptions and measured spread; financing/swaps are not included, so it is not a completed cost audit. The specialized legacy scalping and EMA research launchers block Deriv use until their cost models are audited; research_smc.py now delegates to the shared Deriv SMC baseline runner. In particular, the old Weltrade annualized swap model is not applied to Deriv instruments.

Boom 500's zero tick fields are retained as returned. `order_calc_profit` provides a separate hypothetical P/L calculation, without submitting an order. A missing or invalid contract conversion blocks certified backtests.

Weltrade history, trades and previous results are retained only in the migration archive. The new active database starts empty; old results do not become Deriv evidence.

## Sources used for the connection

- [MetaQuotes initialize API](https://www.mql5.com/en/docs/python_metatrader5/mt5initialize_py)
- [MetaQuotes completed-bar retrieval](https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesfrompos_py)
- [MetaQuotes hypothetical profit calculation](https://www.mql5.com/en/docs/python_metatrader5/mt5ordercalcprofit_py)
- [Deriv product specifications](https://deriv.com/markets/derived-indices/synthetic-indices)

## Active SMC baseline alignment

SMC BOS + FVG is now the single active baseline: H1 structure, M15 BOS and M5 FVG retest/rejection; 2R before costs. The active profile ID remains `scalping` for compatibility; EMA intraday and sweep fallback are inactive. Signals, CLI Auto, `research_smc.py` and the dashboard share `strategies/baseline.py`. The dashboard/CLI use verified Deriv exports, M5 replay bars, point-based slippage and per-lot commission conversion. The historical SMC research holding limit of 720 minutes is explicit; orders remain OFF. Earlier pullback/sweep modules exist only as explicitly requested legacy benchmarks.

Use `verify_baseline_alignment.py` for offline wiring checks and `--runtime` after restarting the engine. Baseline metadata/fingerprint appears in the API and every SMC replay. `run_backtest.py --describe` describes rules without using market data or consuming a holdout.
