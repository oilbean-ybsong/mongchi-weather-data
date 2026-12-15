"""
몽치날씨 데이터 파이프라인.
 - NOAA GFS 0.25° 10m 바람(u,v) → site/wind.json
 - Copernicus CAMS 전지구 PM10/PM2.5 예보 → site/cams.json
GitHub Actions 에서 6시간마다 실행하고 site/ 를 GitHub Pages 로 배포한다.
앱 설정의 '데이터 서버' 에 Pages 주소(https://<계정>.github.io/<저장소>)를 넣으면 된다.
"""
import datetime as dt
import json
import os
import sys
import tempfile
import urllib.request

import numpy as np

# CAMS: 한반도 주변 범위
NORTH, SOUTH, WEST, EAST = 44.0, 30.0, 120.0, 135.0
# 바람 지도: 동아시아·북서태평양 (중국 동부, 일본, 대만, 러시아 연해주 포함), 0.5° 격자
W_NORTH, W_SOUTH, W_WEST, W_EAST, W_RES = 55.0, 15.0, 100.0, 160.0, 0.5
OUT = os.environ.get("OUT_DIR", "site")
UA = {"User-Agent": "mongchi-weather-pipeline/1.0"}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def http_get(url, path):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as f:
        f.write(r.read())


# ---------------- GFS ----------------
def gfs_url(day, cycle, fh):
    return (
        "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p50.pl"
        f"?dir=%2Fgfs.{day}%2F{cycle:02d}%2Fatmos&file=gfs.t{cycle:02d}z.pgrb2full.0p50.f{fh:03d}"
        "&var_UGRD=on&var_VGRD=on&lev_10_m_above_ground=on&subregion="
        f"&toplat={W_NORTH}&leftlon={W_WEST}&rightlon={W_EAST}&bottomlat={W_SOUTH}"
    )


def latest_gfs_cycle(now):
    """발표 후 약 4.5시간이 지나야 f048 까지 올라온다."""
    t = now - dt.timedelta(hours=5)
    cycle = (t.hour // 6) * 6
    return t.strftime("%Y%m%d"), cycle, dt.datetime(t.year, t.month, t.day, cycle, tzinfo=dt.timezone.utc)


def build_wind(now, hours=range(0, 49, 3)):
    import pygrib  # eccodes 포함 wheel

    day, cycle, ref = latest_gfs_cycle(now)
    log("GFS cycle", day, cycle)
    steps = []
    lat0 = lon0 = nx = ny = None
    with tempfile.TemporaryDirectory() as td:
        for fh in hours:
            p = os.path.join(td, f"f{fh:03d}.grb2")
            http_get(gfs_url(day, cycle, fh), p)
            grbs = pygrib.open(p)
            u = grbs.select(shortName="10u")[0]
            v = grbs.select(shortName="10v")[0]
            uv, lats, lons = u.data()
            vv = v.data()[0]
            # 북→남 정렬
            if lats[0, 0] < lats[-1, 0]:
                uv, vv, lats = uv[::-1], vv[::-1], lats[::-1]
            ny, nx = uv.shape
            lat0, lon0 = float(lats[0, 0]), float(lons[0, 0])
            t = ref + dt.timedelta(hours=fh)
            steps.append({
                "t": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "u": np.round(np.asarray(uv) * 10).astype(int).ravel().tolist(),
                "v": np.round(np.asarray(vv) * 10).astype(int).ravel().tolist(),
            })
            grbs.close()
            log("  f%03d ok" % fh)
    return {
        "source": "NOAA GFS 0.5deg 10m wind",
        "ref": ref.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "lat0": lat0, "lon0": lon0, "dlat": W_RES, "dlon": W_RES, "nx": nx, "ny": ny,
        "scale": 10, "steps": steps,
    }


def gfs_global_url(day, cycle, fh):
    return (
        "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_1p00.pl"
        f"?dir=%2Fgfs.{day}%2F{cycle:02d}%2Fatmos&file=gfs.t{cycle:02d}z.pgrb2.1p00.f{fh:03d}"
        "&var_UGRD=on&var_VGRD=on&lev_10_m_above_ground=on"
    )


def build_global_wind(now, out_dir, hours=range(0, 49, 3)):
    """전지구 1° 바람. 시간별 파일 = int8 u[ny*nx] + int8 v[ny*nx] (0.5 m/s 단위)."""
    import pygrib

    day, cycle, ref = latest_gfs_cycle(now)
    os.makedirs(out_dir, exist_ok=True)
    steps = []
    meta = {}
    with tempfile.TemporaryDirectory() as td:
        for fh in hours:
            p = os.path.join(td, f"g{fh:03d}.grb2")
            http_get(gfs_global_url(day, cycle, fh), p)
            grbs = pygrib.open(p)
            u, lats, lons = grbs.select(shortName="10u")[0].data()
            v = grbs.select(shortName="10v")[0].data()[0]
            grbs.close()
            if lats[0, 0] < lats[-1, 0]:
                u, v, lats = u[::-1], v[::-1], lats[::-1]
            ny, nx = u.shape
            meta = {"lat0": float(lats[0, 0]), "lon0": float(lons[0, 0]), "nx": nx, "ny": ny}
            q = lambda a: np.clip(np.round(np.asarray(a) * 2), -127, 127).astype(np.int8)
            name = f"f{fh:03d}.bin"
            with open(os.path.join(out_dir, name), "wb") as f:
                f.write(q(u).tobytes() + q(v).tobytes())
            t = ref + dt.timedelta(hours=fh)
            steps.append({"t": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "file": name})
            log("  global f%03d ok" % fh)
    index = {"source": "NOAA GFS 1.0deg 10m wind", "ref": ref.strftime("%Y-%m-%dT%H:%M:%SZ"),
             "dlat": 1.0, "dlon": 1.0, "scale": 2, "steps": steps, **meta}
    with open(os.path.join(out_dir, "index.json"), "w") as f:
        json.dump(index, f, separators=(",", ":"))


# ---------------- CAMS ----------------
def build_cams(now):
    import cdsapi
    import xarray as xr

    # 00UTC 예보는 보통 10UTC 무렵 공개 → 그 전이면 전날 12UTC
    if now.hour >= 11:
        base, run = now.date(), "00:00"
    elif now.hour >= 0 and now.hour < 11:
        base, run = (now - dt.timedelta(days=1)).date(), "12:00"
    c = cdsapi.Client(url=os.environ.get("ADS_URL", "https://ads.atmosphere.copernicus.eu/api"), key=os.environ["ADS_KEY"])
    leads = [str(h) for h in range(0, 121, 3)]
    with tempfile.TemporaryDirectory() as td:
        target = os.path.join(td, "cams.nc")
        c.retrieve(
            "cams-global-atmospheric-composition-forecasts",
            {
                "variable": ["particulate_matter_10um", "particulate_matter_2.5um"],
                "date": [f"{base}/{base}"],
                "time": [run],
                "leadtime_hour": leads,
                "type": ["forecast"],
                "area": [NORTH, WEST, SOUTH, EAST],
                "data_format": "netcdf",
            },
            target,
        )
        ds = xr.open_dataset(target)
        log(ds)
        pm10 = ds["pm10"]
        pm25 = ds["pm2p5"]
        lat = ds["latitude"].values
        lon = ds["longitude"].values
        # 시간 축 이름은 버전에 따라 다름(valid_time / time / step)
        tdim = [d for d in pm10.dims if d not in ("latitude", "longitude")]
        p10 = pm10.squeeze().values * 1e9  # kg/m3 → ㎍/㎥
        p25 = pm25.squeeze().values * 1e9
        if "valid_time" in ds:
            times = np.asarray(ds["valid_time"].values).ravel()
        else:
            ref = np.datetime64(f"{base}T{run}")
            times = np.array([ref + np.timedelta64(int(h), "h") for h in leads])
        if lat[0] < lat[-1]:
            lat = lat[::-1]
            p10 = p10[:, ::-1, :]
            p25 = p25[:, ::-1, :]
    def iso(t):
        return np.datetime_as_string(np.datetime64(t, "s"), unit="s") + "Z"
    return {
        "source": "Copernicus CAMS global forecast",
        "attribution": f"Generated using Copernicus Atmosphere Monitoring Service information {now.year}",
        "ref": f"{base}T{run}:00Z",
        "lat0": float(lat[0]), "lon0": float(lon[0]),
        "dlat": float(abs(lat[1] - lat[0])), "dlon": float(abs(lon[1] - lon[0])),
        "nx": int(len(lon)), "ny": int(len(lat)),
        "times": [iso(t) for t in times],
        "pm10": [np.round(p10[i], 1).ravel().tolist() for i in range(p10.shape[0])],
        "pm25": [np.round(p25[i], 1).ravel().tolist() for i in range(p25.shape[0])],
    }


def main():
    now = dt.datetime.now(dt.timezone.utc)
    os.makedirs(OUT, exist_ok=True)
    ok = True
    try:
        wind = build_wind(now)
        with open(os.path.join(OUT, "wind.json"), "w") as f:
            json.dump(wind, f, separators=(",", ":"))
    except Exception as e:  # 한쪽이 실패해도 다른 쪽은 올린다
        log("wind failed:", repr(e)); ok = False
    try:
        build_global_wind(now, os.path.join(OUT, "wind"))
    except Exception as e:
        log("global wind failed:", repr(e)); ok = False
    if os.environ.get("ADS_KEY"):
        try:
            cams = build_cams(now)
            with open(os.path.join(OUT, "cams.json"), "w") as f:
                json.dump(cams, f, separators=(",", ":"))
        except Exception as e:
            log("cams failed:", repr(e)); ok = False
    else:
        log("ADS_KEY 없음: CAMS 건너뜀")
    with open(os.path.join(OUT, "index.html"), "w") as f:
        f.write("<meta charset=utf-8>몽치날씨 데이터 · NOAA GFS · Copernicus CAMS")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
