"""직전 배포본을 OUT_DIR 로 내려받는다(이번에 새로 못 받은 파일은 그대로 다시 올리도록)."""
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

URL = os.environ.get("PAGES_URL", "").rstrip("/")
OUT = Path(os.environ.get("OUT_DIR", "site"))
S = requests.Session()


def get(rel):
    try:
        r = S.get(f"{URL}/{rel}", timeout=30)
        if r.status_code == 200:
            p = OUT / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(r.content)
            return True
    except Exception:
        pass
    return False


def main():
    if not URL:
        return
    try:
        files = S.get(f"{URL}/manifest.json", timeout=30).json()["files"]
    except Exception as e:
        print("이전 배포본 없음:", e)
        return
    with ThreadPoolExecutor(32) as pool:
        ok = sum(pool.map(get, files))
    print(f"이전 배포본 {ok}/{len(files)}개 받음")


if __name__ == "__main__":
    main()
