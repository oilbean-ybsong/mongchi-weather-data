# mongchi-weather-data

몽치날씨 앱의 날씨·미세먼지·바람 데이터를 만들어 GitHub Pages로 올립니다.

- 20분마다 확인하고, 기상청 새 발표가 있을 때만 받습니다(하루 최대 24번, API 한도 때문).
- 기상청에 접속하지 못하면 이전 자료를 유지하고 새 서버에서 최대 3번 다시 시도하며, 실행 결과는 실패로 표시됩니다.
- 바람은 6시간마다 만듭니다.

- `wind.json`: NOAA GFS 0.25° 10m 바람 (공공 데이터)
- `cams.json`: Copernicus CAMS PM10/PM2.5 예보. 저장소 Secret `ADS_KEY` 가 있을 때만 생성.
  Generated using Copernicus Atmosphere Monitoring Service information. Neither the European Commission nor ECMWF is responsible for any use that may be made of the information it contains.
