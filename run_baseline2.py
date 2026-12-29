"""Read-only second-baseline CLI. No order APIs or settings updates."""
from pathlib import Path
import argparse,json,sys
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'src'))
from jarvis.config import Settings
from jarvis.baseline2_api import run_verified

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--instrument',default='Volatility 10 Index')
    parser.add_argument('--scenario',choices=('base','wider'),default='base')
    args=parser.parse_args()
    result=run_verified(ROOT,Settings.load(ROOT/'config.json'),instrument=args.instrument,scenario=args.scenario)
    print(json.dumps(result,indent=2,allow_nan=False))
if __name__=='__main__':main()
