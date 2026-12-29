"""Replay the canonical Deriv SMC BOS + FVG baseline on verified exports. Orders OFF."""
from __future__ import annotations
import argparse
from pathlib import Path
import sys
from uuid import uuid4
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"src"))
from jarvis.config import Settings
from jarvis.deriv_baseline import run_verified_baseline
from jarvis.history_io import format_report
from jarvis.storage import Storage
from jarvis.strategies.baseline import INSTRUMENTS, STRATEGY, descriptor
from jarvis.research_history import SYNTHETIC_INSTRUMENTS

def main() -> int:
    settings=Settings.load(ROOT/"config.json")
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instrument",choices=SYNTHETIC_INSTRUMENTS,default=settings.instrument)
    parser.add_argument("--dir",type=Path,default=None,help="Verified export root; defaults to research_history_root in config")
    parser.add_argument("--cost-basis",choices=["export_quote","development_bar_median"],default="export_quote")
    parser.add_argument("--profile",choices=["scalping"],default="scalping",help="SMC H1/M15/M5")
    parser.add_argument("--strategy",choices=["auto","baseline",STRATEGY],default="baseline")
    parser.add_argument("--spread",type=float)
    parser.add_argument("--slippage",type=float,help="Price units per side; default: broker points times this symbol's point")
    parser.add_argument("--commission",type=float,help="Account currency per lot round turn")
    parser.add_argument("--risk-pct",type=float)
    parser.add_argument("--no-cost-gate",action="store_true",help="Explicit comparison, cost gate OFF")
    parser.add_argument("--describe",action="store_true",help="Describe shared rules; no MT5/data access")
    args=parser.parse_args()
    if args.describe:
        import json
        print(json.dumps(descriptor(),indent=2));return 0
    try:
        result=run_verified_baseline(ROOT,settings,instrument=args.instrument,history_root=args.dir,
                    spread=args.spread,slippage=args.slippage,commission=args.commission,
                    risk_pct=args.risk_pct,cost_gate=not args.no_cost_gate,cost_basis=args.cost_basis)
    except (ValueError,OSError) as error:
        print(f"Cannot run: {error}");return 1
    result["run_id"]=str(uuid4())
    Storage(ROOT/settings.database_path).save_backtest(result["run_id"],result)
    print(format_report(result))
    print("Baseline fingerprint:",result["baseline"]["fingerprint"])
    print(result["cost_audit_status"])
    return 0
if __name__=="__main__":raise SystemExit(main())
