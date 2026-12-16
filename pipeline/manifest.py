"""배포할 파일 목록(manifest.json). 다음 실행의 mirror.py 가 이것을 보고 이전 파일을 받는다."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

OUT = Path(os.environ.get("OUT_DIR", "site"))
files = sorted(str(p.relative_to(OUT)) for p in OUT.rglob("*") if p.is_file() and not p.name.endswith(".tmp") and p.name != "manifest.json")
(OUT / "manifest.json").write_text(json.dumps({"built": datetime.now(timezone.utc).isoformat(), "files": files}), encoding="utf-8")
print(len(files), "files")
