# 지도 연동

## 지도 파일

`maps/{map_id}/`에 PGM과 `map.yaml`을 함께 둡니다.

| 파일 | 출처 | 용도 |
| --- | --- | --- |
| PGM | 로봇 팀 제공 | 원본 흑백 지도 이미지 |
| `map.yaml` | 로봇 팀 제공 | PGM 파일명, 해상도, 원점 |
| `display.yaml` | 백엔드에서 직접 작성 | 기본 회전과 수평 보정 설정 |
| `map.svg` | 백엔드 스크립트로 생성 | 화면에 표시할 보정 도면 |
| `nodes.json` | 로봇 팀 제공 | 고정 체크포인트의 ID·이름·미터 좌표. 선택 파일 |

백엔드 루트에서 아래 명령으로 SVG를 생성합니다. 원본 지도나 회전 설정이 바뀌면 다시 실행합니다. 원본 지도 버전은 생성한 SVG에 기록됩니다.

```bash
PYTHONPATH=src uv run --locked --group map-tools python scripts/generate_map_svg.py room
```

## 지도 표시

| 항목 | 하는 일 | 예시 |
| --- | --- | --- |
| `base_rotation_deg` | 기본 각도 보정. 생략하면 0°. | 세로로 긴 `room`을 90° 돌려 가로로 길게 표시합니다. |
| `rotation_deg` | 벽을 수평으로 맞추는 추가 보정 | `room`에 −6.2°를 더해 기울어진 벽을 수평으로 맞춥니다. |
| SVG `viewBox` | 원본 픽셀 기준의 SVG 표시 범위 지정 | `room`의 `-1 0 81 95`는 왼쪽으로 1픽셀 넓혀 벽이 잘리지 않게 합니다. |
| `display.matrix` | 지도·노드·주행 경로를 함께 회전하고 배치 | FE에서 `room` 지도와 그 위의 노드·주행 경로에 같은 83.8° 회전을 적용합니다. |

## SVG 지도 생성 로직

| 순서 | 함수 | 하는 일 |
| --- | --- | --- |
| 1 | `MapStore.load()` | PGM과 `map.yaml`을 읽어 원본 PNG와 지도 버전을 만듭니다. |
| 2 | `MapStore.load_display()` | `display.yaml`에서 기본 회전각과 수평 보정각을 읽습니다. |
| 3 | `generate_svg()` | 픽셀 밝기로 벽과 빈 공간을 구분합니다. |
| 4 | `rotated_display()` | 두 각도를 합쳐 회전 행렬을 만들고, `generate_svg()`가 그 기준으로 벽과 외곽 좌표를 돌립니다. |
| 5 | `orthogonal_path()` | 돌린 좌표에서 외곽과 실내 벽을 수평·수직 선으로 정리합니다. |
| 6 | `generate_svg()` | 정리한 좌표를 원본 픽셀 기준으로 되돌리고, 도면이 잘리지 않도록 필요하면 `viewBox`를 넓힙니다. |
| 7 | `validate_svg()` → `main()` | SVG를 검증한 뒤 스크립트가 `map.svg`로 저장합니다. |

## 지도와 노드 조회

| API | 응답 |
| --- | --- |
| `GET /maps/{map_id}` | 지도 버전 `version`, 이미지 URL, 표시 행렬 `display.matrix` |
| `GET /maps/{map_id}?include=nodes` | 지도 정보와 고정 노드 `nodes` 배열 |

호기 관제는 `include=nodes`로 지도 정보와 노드를 한 번에 조회합니다. 고정 노드는 지도 폴더의 `nodes.json`에서 읽습니다. 파일이 없으면 빈 노드 목록을 반환합니다. 파일을 읽을 수 없으면 지도 정보에 빈 노드 목록과 `MAP_NODES_LOAD_FAILED` 경고를 함께 반환합니다.

## Jetson 예정 경로 중계

공유받은 `routes.json`은 Jetson 경로 메시지의 형식 예시입니다. Jetson이 경로의 전체 좌표 목록을 보내면 BE가 원본 지도 픽셀 좌표로 변환해 중계합니다.

| 방향 | WebSocket | 메시지 |
| --- | --- | --- |
| Jetson → BE | `/ws/robot?robot_id=101` | `planned_routes`의 `data.map_id`, `data.frame_id`, `data.routes[].points` |
| BE → FE | `/maps/{map_id}/routes` | `planned_routes`의 `map_id`, `map_version`, `routes[].points` |

Jetson 입력 예시. `frame_id: "map"`을 기준으로 하는 미터 좌표입니다.

```json
{
  "type": "planned_routes",
  "data": {
    "map_id": "room",
    "frame_id": "map",
    "routes": [
      {"points": [{"x": -0.049, "y": -0.939}, {"x": 0.386279, "y": -0.924048}]}
    ]
  }
}
```

BE 출력 예시. 좌표는 원본 지도 픽셀 단위이며, `map_version`은 지도 조회 응답의 `version`과 같은 값입니다.

```json
{
  "type": "planned_routes",
  "map_id": "room",
  "map_version": "6ae138b4279fb3c361eb2a6e17bc9fe19b448881eb4da3a3a0dcf8b35a441266",
  "routes": [
    {"points": [{"x": 8.31, "y": 40.01}, {"x": 17.01, "y": 39.71}]}
  ]
}
```

- FE가 연결되면 최신 경로를 한 번 보내고, Jetson에서 새 경로를 받으면 전체 목록을 갱신합니다.
- 경로를 아직 받지 않았거나 Jetson 연결이 끊기면 빈 경로 목록을 보냅니다.
- `planned_routes`는 Jetson 팀과 맞출 메시지 이름입니다. FE 경로 표시는 목데이터로 먼저 검증한 뒤 소켓에 연결합니다.
