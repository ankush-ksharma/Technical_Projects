"""Tiny JSON file store.

The files in data/ are the seed. The server works on a copy in data/runtime/
so a demo can be reset without touching the original mock data.
"""
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED_DIR = ROOT / "data"


def run_dir():
    return Path(os.getenv("HOSTEL_RUN_DIR", SEED_DIR / "runtime"))


def load(name):
    path = run_dir() / name
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(SEED_DIR / name, path)
    return json.loads(path.read_text())


def save(name, data):
    path = run_dir() / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))


def reset():
    shutil.rmtree(run_dir(), ignore_errors=True)


def now():
    # HOSTEL_NOW lets us pin the clock for demos and tests
    fixed = os.getenv("HOSTEL_NOW")
    if fixed:
        return datetime.fromisoformat(fixed)
    return datetime.now().replace(second=0, microsecond=0)
