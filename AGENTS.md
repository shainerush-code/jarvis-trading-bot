# Jarvis project conventions

- Deriv is the selected broker for all new research, backtests, audits and strategy development.
- Current connection: Deriv MT5 demo, exact `Deriv-Demo` server and demo account pin in `config.json`. Use the existing signed-in terminal; never request, store or log passwords.
- Preserve research-only/signal-only operation: `research_only=true`, `trading_enabled=false`, `live_enabled=false`. Do not place demo smoke-test orders. Any future execution work requires an explicit user request and separate review.
- Use fresh Deriv history and account-specific contract data. Keep Weltrade archives as historical records only; never label their prices, costs or results as Deriv evidence.
- Preserve raw missing/zero tick fields. Use read-only broker calculations as separate evidence; do not invent a tick value or reuse another broker's conversion.
- Keep contract size, spread, minimum volume/step, source identity, timestamps and file fingerprints inspectable. Report history gaps and unverified cost assumptions.
- Strategy rules and specialized legacy cost models are not validated for Deriv by the connection migration. Do not present a successful connection or passing software checks as evidence of profitability.

- Active strategy: SMC BOS + FVG from `strategies/baseline.py`, one `scalping` profile using H1/M15/M5 and fixed 2R before costs. Preserve identical baseline selection in signals, CLI, API and dashboard; never restore a hidden pullback/sweep fallback.

- Reviewed entry revision: buffered_level_v2 confirms current and previous closes against the same buffered swing level. Expired M15 breaks are classified before direction alignment. Current app research risk is 2%; daily loss remains 2%; backtest drawdown screen is 10%. Execution remains OFF. Historical control recorders retain their frozen v1 logic and risk under an exact reviewed installed-revision pin.

- Synthetic selection: the original three INSTRUMENTS are a frozen comparison cohort, not a universal live-signal allowlist. Additional live signal markets require exact enabled symbol_info in a recognised synthetic broker category on the pinned Deriv demo account, fresh H1/M15/M5 data and unchanged SMC entry rules. Selection is stored separately in data/signal_selection.json; changing it does not rewrite config watchlists, frozen research protocols or order settings. These expanded signals remain unvalidated research and execution OFF.

- Second baseline: supplied `smc_bos_fvg_rsi_source.py` is preserved exactly. M5-only entries and RSI event exits are exposed by `rsi_baseline.py` and `baseline2_api.py` in the separate Baseline 2 research page. It does not replace the default H1/M15/M5 baseline or enter the execution pipeline. No native price stop exists; do not claim 2% risk sizing. Backtests use fixed exported minimum lots and label prior inspected history. Execution stays OFF until profitability validation passes.
