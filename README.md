# mongchi-weather-data

몽치날씨 앱의 바람 지도와 미세먼지 예보에 쓰는 데이터를 6시간마다 만들어 GitHub Pages로 올립니다.

- `wind.json`: NOAA GFS 0.25° 10m 바람 (공공 데이터)
- `cams.json`: Copernicus CAMS PM10/PM2.5 예보. 저장소 Secret `ADS_KEY` 가 있을 때만 생성.
  Generated using Copernicus Atmosphere Monitoring Service information. Neither the European Commission nor ECMWF is responsible for any use that may be made of the information it contains.
