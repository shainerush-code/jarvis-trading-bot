"""M1 scalping research workflow (backtest only: it cannot trade, and it never touches MT5 or your live settings).

    py -3.12 research_scalp.py diagnose                 # why does the original strategy lose?  (dev + validation only)
    py -3.12 research_scalp.py experiment [--workers 4] # test every pre-registered fix on development, judge on validation
    py -3.12 research_scalp.py freeze NAME              # lock one ACCEPTED configuration
    py -3.12 research_scalp.py oos                      # the untouched 20%: evaluated once per dataset, for the frozen config
    py -3.12 research_scalp.py report

All runs use 1% risk, bid/ask-aware fills, the spread measured at export, slippage and commission from config.json.
Export data first with export_history.bat (it also records per-bar spread and the contract specification)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from jarvis.config import Settings
from jarvis.scalp_research.diagnostics import diagnose
from jarvis.scalp_research.event_study import edge_check, render as render_edge
from jarvis.scalp_research.sim import segment_bounds
from jarvis.scalp_research.experiment import (Acceptance, OosLedger, candidate_catalog, costs_from, evaluate_out_of_sample,
                                              load_research_data, verdict)
from jarvis.scalp_research.params import BASELINE, ScalpParams
from jarvis.scalp_research.runner import evaluate_all, leaderboard, save_results, stage_two, summarize_variant
from jarvis.scalp_research.stats import fmt, summarize


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["diagnose", "edge", "experiment", "freeze", "oos", "report"])
    parser.add_argument("name", nargs="?")
    parser.add_argument("--instrument", default=Settings.load(ROOT / "config.json").instrument)
    parser.add_argument("--dir", default=str(ROOT / "data" / "history"))
    parser.add_argument("--spread", type=float)
    parser.add_argument("--slippage", type=float)
    parser.add_argument("--commission", type=float, help="round-turn commission per lot in account currency")
    parser.add_argument("--equity", type=float, help="account size for the lot-sizing check (default: equity at export, else 500)")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--only", help="comma-separated candidate names")
    args = parser.parse_args()

    settings = Settings.load(ROOT / "config.json")
    if settings.broker_name == "deriv":
        raise RuntimeError("This legacy research runner requires a Deriv cost-model audit. Use the Deriv export and run_backtest.py baseline meanwhile; Weltrade assumptions are not accepted.")
    folder = Path(args.dir) / args.instrument
    research = ROOT / "data" / "research"
    try:
        data = load_research_data(folder)
        costs = costs_from(data.meta, spread=args.spread, slippage=settings.assumed_slippage_price if args.slippage is None else args.slippage,
                           commission_per_lot=settings.commission_per_lot_round_turn if args.commission is None else args.commission)
    except (FileNotFoundError, ValueError) as error:
        print(f"Cannot run: {error}")
        return 1
    m1 = data.bars["M1"]
    print(f"Data: {len(m1)} M1 candles {m1[0].timestamp:%Y-%m-%d} to {m1[-1].timestamp:%Y-%m-%d} | "
          f"per-bar spread: {'yes' if data.spreads else 'no (flat median used)'} | spread {costs.spread} | "
          f"slippage/side {costs.slippage_per_side} | commission/lot {costs.commission_per_lot_rt} | risk 1% | data id {data.fingerprint()}\n")
    catalog = {p.name: p for p in candidate_catalog()}
    catalog["baseline"] = BASELINE

    if args.command == "diagnose":
        name = args.name or "baseline"
        params = catalog[name]
        trades = evaluate_all([params], data, costs, progress=print)[name]
        both = trades["development"] + trades["validation"]
        print(diagnose(both, risk_pct=1.0, contract=data.meta.get("contract"), equity=args.equity or data.meta.get('account_equity') or 500.0, title=f"of '{name}'"))
        old = evaluate_all([BASELINE], data, costs, mode="flat", progress=lambda *_: None)["baseline"]
        o = summarize(old["development"] + old["validation"], 1.0)
        n = summarize(both, 1.0) if name == "baseline" else None
        print(f"\nFor continuity: the OLD flat-spread model gives the baseline {o['n']} trades, expectancy {fmt(o['exp_r'], 3)} R, "
              f"PF {fmt(o['pf'], 2)}." + (f" Realistic bid/ask costs give {fmt(n['exp_r'], 3)} R, PF {fmt(n['pf'], 2)}." if n else ""))
        return 0

    if args.command == "edge":
        params = catalog[args.name or "baseline"]
        trades = evaluate_all([params], data, costs, progress=print)[params.name]
        both = trades["development"] + trades["validation"]
        b = segment_bounds(len(m1))
        bounds = [b["development"], b["validation"]]                      # out-of-sample bars are never sampled
        cost = costs.spread + 2 * costs.slippage_per_side + costs.commission_price
        print(f"Does '{params.name}' predict price better than a random entry in the same direction? "
              "(development + validation only; price units, cost-free)")
        for label, subset in (("All entries", both), ("Pullback entries", [t for t in both if t.get("component") == "pullback"]),
                              ("Sweep entries", [t for t in both if t.get("component") == "sweep"]),
                              ("BUY entries", [t for t in both if t["direction"] == "BUY"]),
                              ("SELL entries", [t for t in both if t["direction"] == "SELL"])):
            print("\n".join(render_edge(label, edge_check(subset, m1, bounds), cost)))
        return 0

    if args.command == "experiment":
        names = ["baseline"] + [n for n in catalog if n != "baseline"]
        if args.only:
            wanted = set(args.only.split(",")) | {"baseline", "pullback_only"}
            names = [n for n in names if n in wanted]
        singles_params = [catalog[n] for n in names]
        print(f"Stage 1: {len(singles_params)} single-factor candidates (development + validation only)")
        results = evaluate_all(singles_params, data, costs, workers=args.workers)
        summaries = {n: summarize_variant(results[n]) for n in names}
        combos = stage_two(summaries, catalog)
        if combos:
            print(f"\nStage 2: {len(combos)} combinations of variants that improved BOTH development and validation")
            more = evaluate_all(combos, data, costs, workers=args.workers)
            for combo in combos:
                catalog[combo.name] = combo
                summaries[combo.name] = summarize_variant(more[combo.name])
        else:
            print("\nStage 2: no single change improved both development and validation, so nothing was combined.")
        rule = Acceptance()
        print("\n" + "\n".join(leaderboard(summaries, rule)))
        accepted = [n for n, s in summaries.items() if n != "baseline" and verdict(s["development"], s["validation"], rule)[0]]
        print(f"\nCandidates tested: {len(summaries) - 1}. With that many tries, a lucky pass is plausible, so acceptance is only "
              "permission to freeze one configuration and test it once on the untouched out-of-sample set.")
        print("ACCEPTED: " + (", ".join(accepted) if accepted else "none. No tested change gave a positive, stable edge after realistic costs."))
        path = save_results(research, summaries, catalog, data, rule)
        print(f"Saved {path}")
        return 0

    if args.command == "freeze":
        saved = json.loads((research / "experiments.json").read_text(encoding="utf-8")) if (research / "experiments.json").is_file() else None
        entry = (saved or {}).get("variants", {}).get(args.name or "")
        if not entry:
            print("Run 'experiment' first and name one of its variants.")
            return 1
        if not entry["accepted"]:
            print(f"'{args.name}' was not accepted: " + "; ".join(entry["problems"]) + "\nOnly an accepted configuration can be frozen.")
            return 1
        if saved["data_fingerprint"] != data.fingerprint():
            print("The experiments were run on different data. Re-run 'experiment' on the current export.")
            return 1
        (research / "frozen.json").write_text(json.dumps({"config": entry["config"], "config_hash": entry["config_hash"],
                                                          "data_fingerprint": data.fingerprint(), "development": entry["development"],
                                                          "validation": entry["validation"]}, indent=2, default=str), encoding="utf-8")
        print(f"Frozen '{args.name}' ({entry['config_hash']}). Do not change it now. Next: research_scalp.py oos")
        return 0

    if args.command == "oos":
        frozen_path = research / "frozen.json"
        if not frozen_path.is_file():
            print("Nothing is frozen. Run 'experiment', then 'freeze NAME'.")
            return 1
        frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
        if frozen["data_fingerprint"] != data.fingerprint():
            print("The frozen configuration was validated on different data. Re-run 'experiment' on this export.")
            return 1
        params = ScalpParams.from_dict(frozen["config"])
        try:
            entry = evaluate_out_of_sample(params, data, costs, OosLedger(research), {"development": frozen["development"], "validation": frozen["validation"]})
        except PermissionError as error:
            print(f"BLOCKED: {error}")
            return 1
        print_oos(entry)
        return 0

    saved = research / "experiments.json"
    if saved.is_file():
        payload = json.loads(saved.read_text(encoding="utf-8"))
        print(f"Experiments on data {payload['data_fingerprint']} ({payload['candidates_tested']} candidates):")
        for name, v in payload["variants"].items():
            print(f"  {name:<34}{'ACCEPT' if v['accepted'] else 'reject'}  dev {fmt(v['development']['exp_r'], 3)} R  val {fmt(v['validation']['exp_r'], 3)} R")
    for entry in OosLedger(research).entries():
        print_oos(entry)
    return 0


def print_oos(entry: dict) -> None:
    print(f"OUT-OF-SAMPLE (evaluated once, {entry['recorded_at']}, data {entry['data_fingerprint']}), frozen '{entry['config_name']}' {entry['config_hash']}")
    for label, key in (("Original baseline", "baseline"), ("Frozen improved ", "frozen")):
        s = entry[key]["summary"]
        period = entry[key].get("period")
        print(f"  {label}: {s['n']} trades | win {fmt(s['win_pct'], 1)}% | expectancy {fmt(s['exp_r'], 3)} R "
              f"(95% CI {fmt(s['ci95'][0], 2)} to {fmt(s['ci95'][1], 2)}) | PF {fmt(s['pf'], 2)} | max DD {fmt(s['max_dd_pct'], 1)}% at 1% risk"
              + (f" | {period[0][:10]} to {period[1][:10]}" if period else ""))
    s = entry["frozen"]["summary"]
    passed = s["n"] > 0 and (s["exp_r"] or 0) > 0 and (s["pf"] or 0) > 1.0
    print("  " + ("Positive after costs on untouched data. That is encouraging, not proof: forward demo testing comes next."
                  if passed else "Not positive after costs on untouched data. The improvement did NOT generalise."))
    if s["n"] < 100:
        print(f"  CAUTION: only {s['n']} out-of-sample trades; the interval above is wide.")


if __name__ == "__main__":
    raise SystemExit(main())
