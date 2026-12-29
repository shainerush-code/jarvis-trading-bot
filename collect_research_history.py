"""Export closed Deriv demo bars and contract evidence. Never sends orders."""
from __future__ import annotations
import csv
import argparse
from datetime import datetime,timedelta,timezone
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys
import time
import traceback

HERE=Path(__file__).resolve().parent
TARGET=HERE
BASELINE=["Volatility 10 Index","Boom 500 Index","Range Break 100 Index"]
# Declared before inspecting returns; no instrument is selected for a good backtest.
CANDIDATES=BASELINE+[
    "Volatility 25 Index","Volatility 50 Index","Volatility 75 Index","Volatility 100 Index",
    "Volatility 10 (1s) Index","Volatility 25 (1s) Index","Volatility 50 (1s) Index","Volatility 75 (1s) Index","Volatility 100 (1s) Index",
    "Boom 300 Index","Boom 1000 Index","Crash 300 Index","Crash 500 Index","Crash 1000 Index",
    "Range Break 200 Index","Step Index","Step Index 200","Step Index 500",
    "Jump 10 Index","Jump 50 Index","Jump 100 Index",
    "Drift Switch Index 10","Drift Switch Index 20","Drift Switch Index 30",
    "DEX 900 UP Index","DEX 900 DOWN Index","Trek Up Index","Trek Down Index",
    "US Tech 100","Wall Street 30","Germany 40"]
FRAMES={"H1":(3600,8000),"M15":(900,20000),"M5":(300,40000)}


def save(path: Path,data: dict) -> None:
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+".tmp")
    temp.write_text(json.dumps(data,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    temp.replace(path)


def settings() -> dict:
    config=json.loads((TARGET/"config.json").read_text(encoding="utf-8"))
    if not (config.get("broker_name")=="deriv" and config.get("research_only") is True
            and config.get("trading_enabled") is False and config.get("live_enabled") is False
            and config.get("expected_server")=="Deriv-Demo" and config.get("expected_login")==32477226
            and config.get("mt5_server_utc_offset_hours",0)==0):
        raise RuntimeError("Pinned Deriv demo, UTC timestamps and orders OFF must be confirmed. Nothing was changed.")
    return config


def identity(mt5) -> dict:
    terminal=mt5.terminal_info();account=mt5.account_info()
    if not (terminal and account and getattr(terminal,"connected",False)
            and "deriv" in str(getattr(terminal,"company","")).casefold()
            and account.server=="Deriv-Demo" and account.login==32477226
            and account.trade_mode==mt5.ACCOUNT_TRADE_MODE_DEMO):
        raise RuntimeError("The signed-in terminal does not match the pinned Deriv demo identity. Collection stopped.")
    return {"broker":"deriv","server":account.server,"login":account.login,"account_type":"DEMO",
            "identity_verified":True,"read_only":True,"account_currency":account.currency,
            "account_equity":float(account.equity)}


def contract(mt5,symbol: str,info) -> dict:
    fields={"contract_size":"trade_contract_size","tick_size":"trade_tick_size","tick_value":"trade_tick_value",
        "tick_value_profit":"trade_tick_value_profit","tick_value_loss":"trade_tick_value_loss",
        "volume_min":"volume_min","volume_max":"volume_max","volume_step":"volume_step","digits":"digits",
        "point":"point","stops_level":"trade_stops_level","freeze_level":"trade_freeze_level",
        "swap_long":"swap_long","swap_short":"swap_short","swap_mode":"swap_mode",
        "currency_profit":"currency_profit","currency_margin":"currency_margin","trade_mode":"trade_mode","chart_mode":"chart_mode"}
    result={name:getattr(info,field,None) for name,field in fields.items()}
    result["broker_symbol"]=symbol
    # Raw tick fields remain exactly as supplied, including zero and None.
    tick=mt5.symbol_info_tick(symbol)
    if tick:
        result["quote"]={key:getattr(tick,key,None) for key in ("time","time_msc","bid","ask")}
        result["current_spread_price"]=float(tick.ask)-float(tick.bid)
    minimum=float(info.volume_min);step=float(info.volume_step)
    if minimum>0 and step>0:
        volume=min(float(info.volume_max),minimum+math.ceil(max(0,1-minimum)/step)*step)
        price=float(getattr(info,"ask",0) or getattr(info,"bid",0))
        if price>1:
            buy=mt5.order_calc_profit(mt5.ORDER_TYPE_BUY,symbol,volume,price,price+1)
            sell=mt5.order_calc_profit(mt5.ORDER_TYPE_SELL,symbol,volume,price,price-1)
            result["profit_calculation"]={"volume":volume,"price_open":price,"move_price_units":1,
                                          "raw_buy_profit":buy,"raw_sell_profit":sell}
            if buy is not None and math.isfinite(float(buy)) and float(buy)>0:
                result["calc_profit_1lot_1unit_move"]=float(buy)/volume
            if sell is not None and math.isfinite(float(sell)) and float(sell)>0:
                result["calc_sell_profit_1lot_1unit_move"]=float(sell)/volume
    return result


def export_frame(mt5,symbol: str,tf: str,seconds: int,count: int,info,start,cutoff,path: Path) -> dict:
    requested_count=count
    chart_limit=getattr(mt5.terminal_info(),"maxbars",None)
    if chart_limit is not None and int(chart_limit)>10 and count>=int(chart_limit):
        count=int(chart_limit)-10
        print(f"  {tf}: terminal chart limit {chart_limit}; requesting {count} available bars, retaining the original requested window in metadata.",flush=True)
    rates=None;attempts=[]
    for attempt in range(3):
        rates=mt5.copy_rates_from_pos(symbol,getattr(mt5,"TIMEFRAME_"+tf),1,count)
        attempts.append({"attempt":attempt+1,"returned":0 if rates is None else len(rates),"error":list(mt5.last_error())})
        if rates is not None and len(rates):break
        time.sleep(2)
    if rates is None or not len(rates):raise RuntimeError(f"{tf}: MT5 returned no history: {mt5.last_error()}")
    path.parent.mkdir(parents=True,exist_ok=True)
    stamps=[];spreads=[];invalid=zero_spread=non_increasing=gaps=missing=0
    with path.open("w",newline="",encoding="utf-8") as stream:
        writer=csv.DictWriter(stream,fieldnames=["timestamp","open","high","low","close","volume","spread","spread_points"])
        writer.writeheader()
        for row in rates:
            closed=datetime.fromtimestamp(int(row["time"])+seconds,timezone.utc)
            if not start<=closed<=cutoff:continue
            prices=[float(row[key]) for key in ("open","high","low","close")]
            invalid+=int(not all(math.isfinite(p) and p>0 for p in prices) or not prices[2]<=min(prices[0],prices[3])<=max(prices[0],prices[3])<=prices[1])
            if stamps:
                delta=(closed-stamps[-1]).total_seconds();non_increasing+=int(delta<=0)
                gaps+=int(delta>seconds);missing+=max(0,int(delta/seconds)-1)
            stamps.append(closed);spread_points=int(row["spread"])
            if spread_points>0:spreads.append(spread_points*float(info.point))
            else:zero_spread+=1
            writer.writerow(dict(timestamp=closed.isoformat(),open=prices[0],high=prices[1],low=prices[2],close=prices[3],
                                 volume=float(row["tick_volume"]),spread=spread_points*float(info.point),spread_points=spread_points))
    if not stamps:raise RuntimeError(f"{tf}: no closed bars fall inside the requested window.")
    ordered=sorted(spreads)
    return {"bars":len(stamps),"first_close_utc":stamps[0].isoformat(),"last_close_utc":stamps[-1].isoformat(),
            "invalid_ohlc":invalid,"non_increasing_timestamps":non_increasing,"gaps":gaps,"missing_intervals":missing,
            "zero_or_missing_spread_bars":zero_spread,"positive_spread_bars":len(spreads),
            "median_positive_spread_price":statistics.median(spreads) if spreads else None,
            "p90_positive_spread_price":ordered[min(len(ordered)-1,int(.9*len(ordered)))] if ordered else None,
            "requested_count":requested_count,"submitted_count":count,"terminal_maxbars":chart_limit,"attempts":attempts}


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days",type=int,default=365,help="Requested evaluation days plus separate 300-hour warm-up")
    parser.add_argument("--all-synthetics",action="store_true",help="Predeclared 31-index universe; default is the original three")
    parser.add_argument("--out",type=Path,default=TARGET/"data"/"research_history")
    args=parser.parse_args()
    if not 30<=args.days<=1095:parser.error("--days must be between 30 and 1095")
    global CANDIDATES,FRAMES
    CANDIDATES=CANDIDATES[:-3] if args.all_synthetics else list(BASELINE)
    FRAMES={tf:(seconds,math.ceil((args.days*86400+300*3600)/seconds)+10) for tf,(seconds,_) in FRAMES.items()}
    config=settings()
    import MetaTrader5 as mt5
    stamp=datetime.now(timezone.utc);cutoff=datetime.fromtimestamp(int(stamp.timestamp()//300)*300,timezone.utc)
    evaluation_start=cutoff-timedelta(days=args.days);warmup_start=evaluation_start-timedelta(hours=300)
    run=args.out/stamp.strftime("%Y%m%d-%H%M%S-%f")
    report={"started_at_utc":stamp.isoformat(),"state":"COLLECTING","orders":"OFF",
            "evaluation_start_utc":evaluation_start.isoformat(),"evaluation_end_utc":cutoff.isoformat(),
            "warmup_start_utc":warmup_start.isoformat(),"declared_candidates":CANDIDATES,"symbols":{}}
    save(args.out/"collection_status.json",dict(report,run_folder=str(run)))
    selected_keys=("broker_name","research_only","trading_enabled","live_enabled","expected_server","expected_login",
                   "assumed_slippage_points","commission_per_lot_round_turn","risk_budget_pct","max_spread_risk_fraction")
    save(run/"settings_snapshot.json",{key:config.get(key) for key in selected_keys})
    print("Deriv research collection: closed candles and contract data only. Orders OFF.",flush=True)
    print(f"Requested evaluation: {evaluation_start.isoformat()} to {cutoff.isoformat()}; extra H1 warm-up retained.",flush=True)
    if not mt5.initialize(path=config["mt5_terminal_path"],timeout=60000):raise RuntimeError(f"MT5 could not connect: {mt5.last_error()}")
    try:
        source=identity(mt5);report["source"]=source
        inventory=mt5.symbols_get()
        if inventory is None:raise RuntimeError(f"MT5 symbol inventory is unavailable: {mt5.last_error()}")
        available={row.name:row for row in inventory}
        save(run/"symbol_inventory.json",{"source":source,"timestamp_utc":stamp.isoformat(),"symbols":[
            {"symbol":row.name,"description":row.description,"path":getattr(row,"path",None),"trade_mode":row.trade_mode} for row in inventory]})
        for i,symbol in enumerate(CANDIDATES,1):
            print(f"[{i}/{len(CANDIDATES)}] {symbol}",flush=True)
            row={"state":"COLLECTING"};report["symbols"][symbol]=row
            info=available.get(symbol);was_visible=bool(getattr(info,"visible",False))
            try:
                settings();identity(mt5)
                if info is None:raise RuntimeError("Exact symbol is absent from this Deriv demo account.")
                if not mt5.symbol_select(symbol,True):raise RuntimeError("MT5 could not select this symbol for history access.")
                info=mt5.symbol_info(symbol)
                folder=run/"history"/symbol
                audits={tf:export_frame(mt5,symbol,tf,seconds,count,info,warmup_start,cutoff,folder/f"{tf}.csv")
                        for tf,(seconds,count) in FRAMES.items()}
                # History requests allow a newly selected symbol to receive its first quote.
                fresh_info=mt5.symbol_info(symbol)
                if fresh_info is None or fresh_info.point!=info.point:raise RuntimeError("Symbol point size changed or became unavailable during export.")
                spec=contract(mt5,symbol,fresh_info)
                settings();identity(mt5)
                meta={"instrument":symbol,"broker_symbol":symbol,"source":dict(source,exported_at_utc=datetime.now(timezone.utc).isoformat()),
                      "contract":spec,"point":float(info.point),"audit":audits,
                      "evaluation_start_utc":evaluation_start.isoformat(),"evaluation_end_utc":cutoff.isoformat(),
                      "median_spread_price":audits["M5"]["median_positive_spread_price"],
                      "p90_spread_price":audits["M5"]["p90_positive_spread_price"],
                      "spread_source":"positive MT5 M5 bar-spread observations; zeros preserved as unresolved",
                      "file_sha256":{tf+".csv":hashlib.sha256((folder/f"{tf}.csv").read_bytes()).hexdigest() for tf in FRAMES}}
                save(folder/"meta.json",meta);row.update(state="EXPORTED",folder=str(folder),audit=audits)
                print("  Closed H1/M15/M5 export saved and fingerprinted.",flush=True)
            except Exception as error:
                row.update(state="UNAVAILABLE",error=f"{type(error).__name__}: {error}");print("  "+row["error"],flush=True)
            finally:
                if info is not None and not was_visible:
                    try:mt5.symbol_select(symbol,False)
                    except Exception:pass
                save(args.out/"collection_status.json",dict(report,run_folder=str(run)))
        settings();identity(mt5)
    finally:mt5.shutdown()
    report["state"]="COLLECTED";report["finished_at_utc"]=datetime.now(timezone.utc).isoformat()
    save(run/"collection_report.json",report);save(args.out/"collection_status.json",dict(report,run_folder=str(run)))
    ready=sum(row["state"]=="EXPORTED" for row in report["symbols"].values())
    print(f"COLLECTION FINISHED: {ready}/{len(CANDIDATES)} exports. Orders OFF. Return to the chat for audited backtests.",flush=True)
    return 0 if all(report["symbols"][symbol]["state"]=="EXPORTED" for symbol in BASELINE) else 1


if __name__=="__main__":
    try:raise SystemExit(main())
    except Exception:
        print(traceback.format_exc(),flush=True)
        raise SystemExit(1)
