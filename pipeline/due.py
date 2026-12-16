"""바람(GFS)을 다시 만들 때인지: meta.json 의 wind_built 가 없거나 N시간 지났으면 yes"""
import json
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

OUT = Path(os.environ.get("OUT_DIR", "site"))
hours = float(sys.argv[1]) if len(sys.argv) > 1 else 6
try:
    meta = json.loads((OUT / "meta.json").read_text(encoding="utf-8"))
    built = datetime.fromisoformat(meta["wind_built"])
    due = datetime.now(timezone.utc) - built > timedelta(hours=hours) or not (OUT / "wind/index.json").exists()
except Exception:
    due = True
print("yes" if due else "no")
