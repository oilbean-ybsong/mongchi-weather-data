"""새 자료를 받을 때인지 확인한다(20분마다 실행).

기상청 실황·초단기예보는 1시간에 한 번 나오므로, 배포본의 실황 발표시각(meta.json 의 ncst_base)이
지금 받을 수 있는 최신 발표시각과 같으면 건너뛴다. 하루에 받는 횟수가 최대 24번이라 API 한도 안에 머문다.
"""
import json
import os
import urllib.request
from datetime import datetime

from build_kma import KST, latest_base


def load_meta():
    url = os.environ.get("PAGES_URL", "").rstrip("/")
    try:
        with urllib.request.urlopen(f"{url}/meta.json", timeout=20) as r:
            return json.load(r)
    except Exception as e:  # noqa
        print("배포본 meta.json 을 못 읽음:", e)
        return {}


def is_due(meta, now):
    return meta.get("ncst_base") != latest_base(now)


if __name__ == "__main__":
    now = datetime.now(KST)
    meta = load_meta()
    due = os.environ.get("FORCE") == "true" or is_due(meta, now)
    print(f"배포본 {meta.get('ncst_base')}, 최신 {latest_base(now)} → {'받기' if due else '건너뜀'}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"due={'yes' if due else 'no'}\n")
