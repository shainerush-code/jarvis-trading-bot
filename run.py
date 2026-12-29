from pathlib import Path
import argparse
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from jarvis.server import serve  # noqa: E402


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Jarvis local signal-only dashboard")
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    serve(ROOT, port=args.port)
