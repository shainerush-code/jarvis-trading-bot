"""Collect broker-tagged Deriv histories and audit their basic quality. No strategy replay or orders."""
from __future__ import annotations

import csv
import json
import math
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from jarvis.config import Settings
from jarvis.deriv_provenance import validate_deriv_export


def audit_csv(path: Path, seconds: int) -> dict:
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    stamps = [datetime.fromisoformat(row["timestamp"]) for row in rows]
    deltas = [(b-a).total_seconds() for a,b in zip(stamps, stamps[1:])]
    bad_prices = sum(not all(math.isfinite(float(row[key])) for key in ("open", "high", "low", "close"))
                     or not (float(row["low"]) <= min(float(row["open"]), float(row["close"]))
                             <= max(float(row["open"]), float(row["close"])) <= float(row["high"])) for row in rows)
    return {"bars": len(rows), "start_close_utc": rows[0]["timestamp"] if rows else None,
            "end_close_utc": rows[-1]["timestamp"] if rows else None,
            "non_increasing_timestamps": sum(delta <= 0 for delta in deltas),
            "gaps": sum(delta > seconds for delta in deltas),
            "missing_intervals": sum(max(0, int(delta // seconds)-1) for delta in deltas),
            "invalid_ohlc": bad_prices,
            "invalid_spreads": sum(not math.isfinite(float(row.get("spread", 0))) or float(row.get("spread", 0)) < 0 for row in rows)}


def main() -> int:
    settings = Settings.load(ROOT / "config.json")
    if settings.validate() or settings.broker_name != "deriv" or settings.trading_enabled or settings.live_enabled:
        raise RuntimeError("A pinned Deriv research-only configuration with orders OFF is required.")
    report = {"broker": "deriv", "server": settings.expected_server, "order_execution": "OFF", "symbols": {}}
    for symbol in settings.watchlist:
        subprocess.run([sys.executable, str(ROOT / "export_history.py"), "--instrument", symbol], cwd=ROOT, check=True)
        folder = ROOT / "data" / "history" / symbol
        meta = json.loads((folder / "meta.json").read_text())
        validate_deriv_export(folder, meta, settings)
        report["symbols"][symbol] = {tf:audit_csv(folder / f"{tf}.csv", seconds)
                                      for tf,seconds in {"M1":60,"M5":300,"M15":900,"H1":3600}.items()
                                      if (folder / f"{tf}.csv").exists()}
    out = ROOT / "data" / "deriv_history_audit.json"
    out.write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

