"""
기상청(단기·초단기·중기)과 에어코리아(실측·예보)를 매시간 받아 정적 JSON 으로 올린다.
앱은 공공데이터포털을 직접 부르지 않고 이 파일만 읽는다(사용자가 늘어도 API 호출 수는 그대로).

출력(OUT_DIR 아래):
  kma/points.json                 예보 지점 목록(약 280곳, 20km 간격 + 주요 도시)
  kma/v|u|n/{nx}_{ny}.json        단기예보 / 초단기예보 / 초단기실황 (공공데이터포털 응답 형식 그대로)
  kma/mid/index.json              중기예보 발표시각
  kma/mid/ta_{id}.json, land_{id}.json, out_{stn}.json
  air/stations.json               측정소 목록(이름·위경도·파일 id)
  air/st/{id}.json                측정소별 최근 25시간 실측(공공데이터포털 응답 형식)
  air/frcst_PM10.json, air/frcst_PM25.json   미세먼지 일 예보
  meta.json                       마지막으로 받은 발표시각들

이전 배포본은 mirror.py 가 먼저 OUT_DIR 로 받아 두므로, 실패한 항목은 이전 파일이 그대로 남는다.
"""
import hashlib
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

KEY = os.environ.get("DATA_GO_KR_KEY", "").strip()
OUT = Path(os.environ.get("OUT_DIR", "site"))
HERE = Path(__file__).parent
KST = timezone(timedelta(hours=9))
BASE = "https://apis.data.go.kr"
S = requests.Session()
S.headers["User-Agent"] = "MongchiWeatherPipeline/1.0"
STATS = {"ok": 0, "fail": 0}


def redact(s):
    """오류 문구에 들어 있는 요청 주소에서 키를 지운다(실행 기록은 누구나 볼 수 있음)."""
    return re.sub(r"(serviceKey=)[^&\s\"')]*", r"\1***", str(s))


def log(*a):
    print(*(redact(x) for x in a), flush=True)


def call(path, params, tries=2):
    """공공데이터포털 호출. 정상(resultCode 00/03)이면 JSON dict, 아니면 None."""
    p = dict(params)
    p["serviceKey"] = KEY
    last = None
    for i in range(tries):
        try:
            r = S.get(f"{BASE}{path}", params=p, timeout=12)
            txt = r.text.strip()
            if r.status_code != 200 or txt.startswith("<"):
                last = f"HTTP {r.status_code} {txt[:120]!r}"
            else:
                j = r.json()
                code = j.get("response", {}).get("header", {}).get("resultCode")
                if code in ("00", "03"):
                    STATS["ok"] += 1
                    return j
                last = f"resultCode {code} {j.get('response', {}).get('header', {}).get('resultMsg')}"
        except Exception as e:  # noqa
            last = redact(repr(e))[:160]
        time.sleep(1.5 * (i + 1))
    STATS["fail"] += 1
    log("실패", path, {k: v for k, v in params.items()}, last)
    return None


def items_of(j):
    it = (j or {}).get("response", {}).get("body", {}).get("items")
    if isinstance(it, dict):
        it = it.get("item")
    if isinstance(it, dict):
        it = [it]
    return it or []


def wrap(items):
    return {"response": {"header": {"resultCode": "00", "resultMsg": "NORMAL_SERVICE"}, "body": {"items": {"item": items}}}}


def write(rel, obj):
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(p)


def read(rel):
    try:
        return json.loads((OUT / rel).read_text(encoding="utf-8"))
    except Exception:
        return None


# ---------------- 발표 시각 (앱 KmaTime 과 같은 규칙) ----------------
def vilage_base(now):
    t = now - timedelta(minutes=15)
    hours = [h for h in (2, 5, 8, 11, 14, 17, 20, 23) if h <= t.hour]
    if not hours:
        b = (t - timedelta(days=1)).replace(hour=23)
    else:
        b = t.replace(hour=hours[-1])
    return b.strftime("%Y%m%d"), b.strftime("%H00")


def ncst_base(now):
    t = now - timedelta(minutes=40)
    return t.strftime("%Y%m%d"), t.strftime("%H00")


def ufcst_base(now):
    # 매시 30분 발표, 약 45분부터 제공. 그 전이면 한 시간 앞 발표분
    t = now - timedelta(minutes=45)
    return t.strftime("%Y%m%d"), t.strftime("%H30")


def latest_base(now):
    """실황과 초단기예보가 모두 나와 있는 가장 최신 발표시각(시 단위)."""
    return (now - timedelta(minutes=45)).strftime("%Y%m%d%H00")


def mid_candidates(now):
    t = (now - timedelta(minutes=30)).replace(tzinfo=None)
    d = t.date()
    c = [datetime.combine(d, datetime.min.time()).replace(hour=18), datetime.combine(d, datetime.min.time()).replace(hour=6),
         datetime.combine(d - timedelta(days=1), datetime.min.time()).replace(hour=18),
         datetime.combine(d - timedelta(days=1), datetime.min.time()).replace(hour=6)]
    return [x.strftime("%Y%m%d%H%M") for x in sorted([x for x in c if x <= t], reverse=True)]


def outlook_station(land):
    for pre, stn in (("11B", "109"), ("11D", "105"), ("11C2", "133"), ("11C1", "131"), ("11F2", "156"),
                     ("11F1", "146"), ("11H1", "143"), ("11H2", "159"), ("11G", "184")):
        if land.startswith(pre):
            return stn
    return "108"


# ---------------- 기상청 ----------------
def kma_point(kind, op, rows, base, p):
    j = call(f"/1360000/VilageFcstInfoService_2.0/{op}", {
        "pageNo": 1, "numOfRows": rows, "dataType": "JSON",
        "base_date": base[0], "base_time": base[1], "nx": p["nx"], "ny": p["ny"]})
    its = items_of(j)
    if j is None or not its:
        return False
    write(f"kma/{kind}/{p['nx']}_{p['ny']}.json", wrap(its))
    return True


def build_kma(now, meta, pool):
    pts = json.loads((HERE / "points.json").read_text(encoding="utf-8"))["points"]
    write("kma/points.json", {"points": pts})
    vb = vilage_base(now)
    jobs = []
    need_vilage = meta.get("vilage_base") != "".join(vb) or not (OUT / "kma/v").exists()
    for p in pts:
        if need_vilage:
            jobs.append(("v", "getVilageFcst", 1500, vb, p))
        jobs.append(("u", "getUltraSrtFcst", 100, ufcst_base(now), p))
        jobs.append(("n", "getUltraSrtNcst", 20, ncst_base(now), p))
    res = list(pool.map(lambda a: (a[0], kma_point(*a)), jobs))
    for kind in ("v", "u", "n"):
        r = [ok for k, ok in res if k == kind]
        if r:
            log(f"기상청 {kind}: {sum(r)}/{len(r)}")
    vr = [ok for k, ok in res if k == "v"]
    if vr and sum(vr) >= len(vr) * 0.9:
        meta["vilage_base"] = "".join(vb)
    # 접속은 됐으니 이 발표분은 시도한 것으로 남긴다(일부 실패가 계속돼도 다시 받느라 하루 한도를 쓰지 않도록)
    meta["ncst_base"] = latest_base(now)
    nr = [ok for k, ok in res if k in ("u", "n")]
    if sum(nr) < len(nr) * 0.9:
        log("기상청 자료를 충분히 받지 못함")
        return False
    meta["kma_updated"] = now.isoformat()
    return True


def build_mid(now, meta, pool):
    regs = json.loads((HERE / "mid_regions.json").read_text(encoding="utf-8"))["mid"]
    tm = None
    for cand in mid_candidates(now):
        if meta.get("mid_tmfc") == cand and (OUT / "kma/mid/index.json").exists():
            log("중기예보: 같은 발표분", cand)
            return
        j = call("/1360000/MidFcstInfoService/getMidTa", {"pageNo": 1, "numOfRows": 10, "dataType": "JSON", "regId": regs[0]["ta"], "tmFc": cand})
        if items_of(j):
            tm = cand
            break
    if tm is None:
        log("중기예보: 자료 있는 발표분 없음")
        return

    def one(kind, op, param, val):
        j = call(f"/1360000/MidFcstInfoService/{op}", {"pageNo": 1, "numOfRows": 10, "dataType": "JSON", param: val, "tmFc": tm})
        its = items_of(j)
        if its:
            write(f"kma/mid/{kind}_{val}.json", wrap(its))
        return bool(its)

    jobs = {("ta", "getMidTa", "regId", r["ta"]) for r in regs}
    jobs |= {("land", "getMidLandFcst", "regId", r["land"]) for r in regs}
    jobs |= {("out", "getMidFcst", "stnId", outlook_station(r["land"])) for r in regs}
    res = list(pool.map(lambda a: one(*a), sorted(jobs)))
    log(f"중기예보 {tm}: {sum(res)}/{len(res)}")
    if sum(res) >= len(res) * 0.9:
        write("kma/mid/index.json", {"tmFc": tm})
        meta["mid_tmfc"] = tm


# ---------------- 에어코리아 ----------------
def station_id(name):
    return hashlib.sha1(name.encode("utf-8")).hexdigest()[:10]


def build_air(now, meta):
    today = now.strftime("%Y-%m-%d")
    if meta.get("stations_day") != today or not (OUT / "air/stations.json").exists():
        j = call("/B552584/MsrstnInfoInqireSvc/getMsrstnList", {"returnType": "json", "numOfRows": 1000, "pageNo": 1})
        sts = []
        for it in items_of(j):
            try:
                a, b = float(it.get("dmX")), float(it.get("dmY"))
            except (TypeError, ValueError):
                continue
            lat, lon = (a, b) if 30 < a < 40 else (b, a)
            sts.append({"name": it["stationName"], "lat": round(lat, 5), "lon": round(lon, 5), "f": station_id(it["stationName"])})
        if len(sts) > 100:
            write("air/stations.json", {"stations": sts})
            meta["stations_day"] = today
        log(f"측정소 목록: {len(sts)}곳")

    rows = items_of(call("/B552584/ArpltnInforInqireSvc/getCtprvnRltmMesureDnsty", {
        "returnType": "json", "numOfRows": 1000, "pageNo": 1, "sidoName": "전국", "ver": "1.3"}))
    if not rows:  # '전국' 이 안 되면 시도별로
        for sido in ("서울", "부산", "대구", "인천", "광주", "대전", "울산", "경기", "강원", "충북", "충남",
                     "전북", "전남", "경북", "경남", "제주", "세종"):
            rows += items_of(call("/B552584/ArpltnInforInqireSvc/getCtprvnRltmMesureDnsty", {
                "returnType": "json", "numOfRows": 200, "pageNo": 1, "sidoName": sido, "ver": "1.3"}))
    keep = ("dataTime", "stationName", "pm10Value", "pm25Value", "o3Value", "no2Value", "coValue", "so2Value")
    n = 0
    for it in rows:
        name, t = it.get("stationName"), it.get("dataTime")
        if not name or not t:
            continue
        rel = f"air/st/{station_id(name)}.json"
        old = items_of(read(rel))
        merged = {o["dataTime"]: o for o in old if o.get("dataTime")}
        merged[t] = {k: it.get(k) for k in keep}
        latest = sorted(merged.values(), key=lambda o: o["dataTime"].replace("24:00", "23:99"), reverse=True)[:25]
        write(rel, wrap(latest))
        n += 1
    log(f"에어코리아 실측: {n}곳")

    for code in ("PM10", "PM25"):
        its = items_of(call("/B552584/ArpltnInforInqireSvc/getMinuDustFrcstDspth", {
            "returnType": "json", "numOfRows": 100, "pageNo": 1, "searchDate": today, "InformCode": code}))
        if its:
            keep_f = ("informCode", "informData", "informGrade", "dataTime")
            write(f"air/frcst_{code}.json", wrap([{k: i.get(k) for k in keep_f} for i in its]))
    meta["air_updated"] = now.isoformat()


def preflight(now):
    """먼저 한 건만 불러 보고 접속·키 상태를 로그에 남긴다. 안 되면 나머지는 건너뛴다(이전 파일 유지)."""
    b = ncst_base(now)
    p = {"serviceKey": KEY, "pageNo": 1, "numOfRows": 10, "dataType": "JSON", "base_date": b[0], "base_time": b[1], "nx": 60, "ny": 127}
    for i in range(3):
        t0 = time.time()
        try:
            r = S.get(f"{BASE}/1360000/VilageFcstInfoService_2.0/getUltraSrtNcst", params=p, timeout=15)
            log(f"사전 점검: HTTP {r.status_code}, {time.time() - t0:.1f}초, {r.text[:200]!r}")
            if r.status_code == 200 and r.text.strip().startswith("{"):
                return True
        except Exception as e:  # noqa
            log(f"사전 점검 실패({time.time() - t0:.1f}초):", redact(repr(e))[:200])
        time.sleep(3)
    return False


def main():
    if not KEY:
        log("DATA_GO_KR_KEY 없음: 기상청·에어코리아 건너뜀")
        return 0
    now = datetime.now(KST)
    if not preflight(now):
        log("공공데이터포털에 접속할 수 없어 이번 회차는 건너뜀")
        return 1
    meta = read("meta.json") or {}
    only = sys.argv[1:] or ["kma", "mid", "air"]
    ok = True
    with ThreadPoolExecutor(int(os.environ.get("WORKERS", "8"))) as pool:
        if "air" in only:
            build_air(now, meta)
        if "mid" in only:
            build_mid(now, meta, pool)
        if "kma" in only:
            ok = build_kma(now, meta, pool)
    write("meta.json", meta)
    log("호출", STATS)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
