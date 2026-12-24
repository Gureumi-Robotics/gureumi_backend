# 지도 파일

## SVG 생성

백엔드 루트에서 `MAP_ID`를 `maps/` 아래의 지도 폴더 이름으로 바꿔 실행합니다.

```bash
PYTHONPATH=src uv run --locked --group map-tools python scripts/generate_map_svg.py MAP_ID
```

결과는 `maps/MAP_ID/map.svg`에 저장됩니다.

### 예시

`room` 지도를 변환하면 `maps/room/map.svg`가 생성됩니다.

```bash
PYTHONPATH=src uv run --locked --group map-tools python scripts/generate_map_svg.py room
```
