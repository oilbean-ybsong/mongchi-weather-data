import json, os
from datetime import datetime, timezone
from pathlib import Path
OUT = Path(os.environ.get("OUT_DIR", "site"))
p = OUT / "meta.json"
try:
    meta = json.loads(p.read_text(encoding="utf-8"))
except Exception:
    meta = {}
meta["wind_built"] = datetime.now(timezone.utc).isoformat()
p.parent.mkdir(parents=True, exist_ok=True)
p.write_text(json.dumps(meta), encoding="utf-8")
