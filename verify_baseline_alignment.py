"""Verify shared strategy wiring without orders or a performance replay."""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"src"))
from jarvis.agents.market_scout import MarketScout
from jarvis.backtesting import _resolve_strategy
from jarvis.config import Settings
from jarvis.market_data import PROFILE_REQUESTS
from jarvis.strategies.baseline import INSTRUMENTS,REQUESTS,STRATEGY,descriptor
from jarvis.strategies.smc_bos_fvg import APPROVED_INSTRUMENTS,DEFAULT_SMC


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime",action="store_true")
    args=parser.parse_args()
    settings=Settings.load(ROOT/"config.json")
    checks={"config_valid":not settings.validate(),"broker_deriv":settings.broker_name=="deriv",
            "research_only":settings.research_only,"orders_off":not settings.trading_enabled and not settings.live_enabled,
            "one_active_profile":settings.profiles==["scalping"] and settings.default_profile=="scalping",
            "deriv_universe":settings.watchlist==list(INSTRUMENTS),
            "backtest_auto":_resolve_strategy("scalping","auto")==STRATEGY,
            "data_timeframes":PROFILE_REQUESTS["scalping"]==REQUESTS,
            "smc_rules":DEFAULT_SMC.name==STRATEGY and DEFAULT_SMC.minimum_rr==2,
            "smc_instruments":APPROVED_INSTRUMENTS=={"".join(ch for ch in name.lower() if ch.isalnum()) for name in INSTRUMENTS}}
    scout=MarketScout()
    checks["signal_default"]=all(scout.analyze("scalping",{},symbol).strategy==STRATEGY for symbol in INSTRUMENTS)
    if args.runtime:
        path=ROOT/"data"/"engine_status.json"
        runtime=json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        engine=runtime.get("engine",{});conn=runtime.get("connection",{})
        stamp=datetime.fromisoformat(runtime.get("timestamp","1970-01-01T00:00:00+00:00"))
        age=(datetime.now(timezone.utc)-stamp).total_seconds()
        rows=engine.get("last_decisions",[])
        checks.update(runtime_fresh=-5<=age<=120 and engine.get("state")=="RUNNING",
            runtime_deriv=conn.get("server")==settings.expected_server and conn.get("login")==settings.expected_login and conn.get("identity_verified") is True,
            runtime_orders_off=engine.get("order_placement")=="OFF",
            runtime_baseline=engine.get("baseline",{}).get("fingerprint")==descriptor()["fingerprint"],
            runtime_decisions=len(rows)==len(INSTRUMENTS) and {r.get("instrument") for r in rows}==set(INSTRUMENTS)
                and all(r.get("strategy")==STRATEGY and r.get("profile")=="scalping" and "not approved" not in r.get("reason","").lower() for r in rows))
    report={"verified_at_utc":datetime.now(timezone.utc).isoformat(),"verified":all(checks.values()),
            "checks":checks,"baseline":descriptor(),"orders":"OFF"}
    print(json.dumps(report,indent=2))
    if args.runtime:
        (ROOT/"data"/"baseline_alignment_verification.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    return 0 if report["verified"] else 1

if __name__=="__main__":raise SystemExit(main())
