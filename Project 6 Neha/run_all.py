"""Run the whole analysis from data/raw/ in order: cleaning, then requirements 5-11.  Offline; about 15 seconds.
    python run_all.py
Every table (CSV) and figure (PNG) in the report is written to output/.  Cleaned data go to data/clean/.
"""
import subprocess, sys, time
from pathlib import Path

STEPS = ["01_download_clean.py", "02_hedge.py", "03_smoothing.py", "04_factors.py", "05_lifecycle_leverage.py", "06_sensitivity.py"]
root = Path(__file__).resolve().parent
for s in STEPS:
    t0 = time.time()
    print(f"\n######## {s}", flush=True)
    r = subprocess.run([sys.executable, str(root / s)], cwd=root, stdout=subprocess.DEVNULL if "-q" in sys.argv else None)
    if r.returncode:
        sys.exit(f"{s} failed (exit {r.returncode})")
    print(f"   done in {time.time() - t0:.0f}s", flush=True)
print("\nAll steps finished. See output/ and data/clean/.")
