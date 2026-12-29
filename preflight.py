"""Run: py -3.12 preflight.py   (read-only; safe to run any time, even while the engine is running)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from jarvis.orchestrator import Orchestrator
from jarvis.preflight import render, run_preflight, verdict


def main() -> int:
    app = Orchestrator(ROOT)
    checks = run_preflight(app)
    print(render(checks))
    return 1 if verdict(checks) == "NOT READY" else 0


if __name__ == "__main__":
    raise SystemExit(main())
