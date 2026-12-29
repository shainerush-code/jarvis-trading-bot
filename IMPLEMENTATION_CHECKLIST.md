# Jarvis implementation and verification status

## Existing Codex project preserved

- [x] Updated the current `outputs/Jarvis` project in place; no other Jarvis project was accessed.
- [x] Kept the prior static dashboard, analysis/backtest features, SQLite store, six agent boundaries, and chart-side reference files.
- [x] Confirmed Chrome was used because `run.py` serves the existing HTML dashboard at `127.0.0.1:8765`.
- [x] Added a separate Python engine process and Windows start/stop/status launchers; the engine does not import or require the browser server.

## Python trading engine and guarded demo execution

- [x] Split live market acquisition into `MarketDataService`, strategies behind a registry, risk into `RiskManager`, guarded demo execution into `ExecutionManager`, and loop/logging/monitoring into `JarvisEngine`.
- [x] Implemented reconnection, terminal auto-detection/configuration, expected server/login checks, demo classification, permission reporting, symbol suffix matching, quote/candle freshness, spread checks, position snapshots, cached symbol inventory, deal history reads, SQLite audit events, rotating logs, graceful stop and emergency analysis stop.
- [x] Default risk cap is 1% equity per trade; daily drawdown default is 3%. Invalid stop/target geometry, unknown exposure, duplicate same-symbol exposure, and position caps fail closed.
- [x] Demo market orders use a broker-side order check, volume/stop/quote/account rechecks, a unique order tag, verified fill and protective stop checks, ambiguous-response no-retry behavior, and a tagged emergency close if a fill lacks protection. No modify or pending-order path exists.
- [x] The Settings page includes a demo execution switch, an independent scalping switch, and a user-confirmed one-shot minimum-volume EURUSD demo test that is never triggered by refresh/navigation.
- [x] Backend keeps live mode unavailable, verifies demo identity and permission, requires `risk_budget_pct <= 1`, and applies the existing anti-chase/risk gates before automated demo orders.
- [x] Actual Weltrade terminal connection verified: terminal company Weltrade Ltd., server Weltrade-Demo, demo account, exact server match; package MetaTrader5 5.0.6231.
- [x] Read-only account snapshot succeeded (USD), 0 current positions, 0 pending orders, and 11 recent deal rows were read at verification time.
- [x] Resolved the broker's XAUUSD and EURUSD to `XAUUSD_i` and `EURUSD_i`; fresh quotes and completed M1 data were retrieved.
- [x] Observed MT5 feed timestamps were three hours ahead of system UTC. Added `mt5_server_utc_offset_hours` and configured the ignored local `config.json` to `3`; freshness checks now use normalized UTC values.
- [x] Connected Weltrade MT5 currently reports terminal `trade_allowed=false` (account-level permission is true). The one-shot test was not sent because the terminal does not authorize automated trading yet.
- [x] Current local configuration is `mode=demo`, with `trading_enabled=false`, `scalping_enabled=false`, and `live_enabled=false`.
- [x] The previous real-market cycle returned NO TRADE for each instrument/profile. No order was sent.

## Strategy status and limits

- [x] Existing deterministic pullback strategy retained and tested for scalping (M15/M5/M1) and intraday (H1/M15).
- [x] Added completed-candle Liquidity Sweep Reversal for scalping as a fallback only when pullback returns NO TRADE. M15 volatility, 12-bar M5 sweep/reclaim, M1 directional rejection, structural sweep stop and 1.5R target have synthetic-candle tests.
- [ ] BOS/MSS, order blocks, fair value gaps, broad liquidity mapping, and Stochastic confirmation remain unimplemented or unvalidated.
- [ ] No verified external economic-calendar/news feed is connected; the adapter remains unavailable.
- [ ] No actual demo order was submitted: MT5 terminal trading permission is off. Demo order handling is tested with mocks only; no live-trading functionality is available.
- [ ] No 8–12 week forward demo validation has been performed.

## Automated verification

- [x] All 189 unit tests pass after the 0.3.0 upgrade (a baseline run found 4 stale failures out of 69, since corrected). They exercise strategy BUY/SELL/NO TRADE logic, risk sizing/caps/duplicate exposure, demo order-check/fill/rejection/ambiguity/emergency-close handling with mocks, server/account identity, symbol/data handling, stale feed failures, missing connector behavior, and disconnected-engine decisions.
- [x] Real-terminal probe confirmed the installed Weltrade demo identity and current terminal trading permission state; no real demo order was sent because MT5 permission is off.
- [ ] Backtest research remains synthetic/CSV-driven; this update does not claim performance or a win rate.

## 0.3.0 upgrade (see docs/UPGRADE_NOTES.md)

- [x] Spread-to-stop gate, news-calendar file with demo policy, three XAUUSD positions, demo risk ceilings, duplicate-signal handling, bar-close scheduling, chart-signal bridge: implemented and covered by tests/test_upgrade.py.
- [ ] `JarvisChartSignals.mq5` is not compiled or run yet; verify in MetaEditor/MT5.
- [ ] No order has been sent through MT5 yet; the demo smoke test and 8-12 weeks of forward testing are still outstanding.
- [ ] No strategy win rate or profitability is claimed; no verified out-of-sample XAUUSD backtest exists yet.
- [x] Preflight report, closed-trade recorder, candle export and backtest runner with simulated drawdown: implemented and tested with fakes/synthetic data. None has run against a real MT5 terminal yet.
- [x] Scalping research (0.4.x): 21 variants tested on the first XAUUSD_i dataset; none accepted; out-of-sample sealed. See docs/SCALP_RESEARCH_RESULTS.md.
- [ ] No profitable scalping configuration exists yet. Do not enable automated trading of the scalping strategy.
- [x] Liquid Glass dashboard (0.5.0): 189 Python tests and 51 Chromium checks pass against synthetic data; see docs/UI_REDESIGN.md.
- [ ] Not yet run against a live MT5 feed in a real browser session on your PC (the chart's candle endpoint is unit-tested with a fake broker).
