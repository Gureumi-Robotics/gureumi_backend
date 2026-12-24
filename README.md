# Gureumi Backend

로봇 상태신호를 수신하고 웹에 전달하기 위한 FastAPI 백엔드입니다.

## 프로젝트 구조

```text
gureumi_backend/
├── src/app/
│   ├── auth/          # 로그인·로그아웃·세션
│   ├── users/         # 사용자 관리
│   ├── robot/         # Jetson 신호 수신
│   ├── web/           # 웹에 로봇 상태 전달
│   ├── delivery/      # 배송
│   ├── maps/          # 지도 이미지·메타데이터 제공
│   ├── config.py      # 환경 변수와 공통 설정
│   ├── database.py    # DB 연결
│   └── main.py        # FastAPI 앱 생성
├── sql/
│   ├── schema.sql     # 테이블 생성 SQL (DB 최초 실행 시 자동 적용)
│   └── migrations/    # 기존 DB용 변경 SQL
├── maps/              # 지도 데이터
├── scripts/
│   ├── dev.sh         # 로컬 실행·계정 생성
│   ├── create_user.py # 계정 생성
│   └── reset_password.py # 비밀번호 초기화 (비상용)
├── tests/             # pytest 테스트
├── Makefile           # make dev
├── docker-compose.yml # 로컬 PostgreSQL
└── pyproject.toml     # 의존성 설정 (잠금: uv.lock)
```

## 실행

`make`, `uv`, Docker Compose가 필요합니다. Docker를 실행한 뒤 BE 폴더에서 실행합니다.

```bash
make dev
```

- 서버: http://localhost:8000 · API 문서: http://localhost:8000/docs
- DB 기본 주소는 `127.0.0.1:5432`이고, 최초 실행 시 `sql/schema.sql`이 적용됩니다.
- 기본 DB 포트가 사용 중이면 `DB_PORT=15432 make dev`처럼 다른 포트를 지정합니다.
- DB 종료: `docker compose down` / 데이터 초기화: `docker compose down -v` (데이터 삭제)

## 계정 생성

회원가입 기능 없으므로 첫 관리자는 스크립트로 생성 (이후 사용자는 사용자 관리 화면에서 추가)

```bash
./scripts/dev.sh create-user local_admin "로컬 관리자"                      # 관리자
./scripts/dev.sh create-user local_operator "로컬 운영자" --role operator  # 역할 지정
```

- 역할: `admin`(관리자), `operator`(운영자), `viewer`(조회자), 기본값 `admin`
- 실행 후 비밀번호 입력 (화면에 표시되지 않음)
- 다른 DB 포트로 서버를 실행했다면 계정 생성에도 같은 포트를 지정합니다. 예를 들어 `DB_PORT=15432 ./scripts/dev.sh create-user local_admin "로컬 관리자"`로 실행합니다.

## 비밀번호 초기화 (비상용)

관리자가 잠기거나 비밀번호를 잊어 사용자 관리 화면을 쓸 수 없을 때 사용합니다.
`<DB_PORT>`를 `make dev` 실행 시 출력된 DB 포트로 바꾸고 계정 아이디를 지정합니다.

```bash
DATABASE_URL="postgresql://gureumi:gureumi@127.0.0.1:<DB_PORT>/gureumi" \
  PYTHONPATH=src uv run --locked python scripts/reset_password.py local_admin
```

- 실행 후 새 비밀번호 입력 (화면에 표시되지 않음)
- 잠금 해제, 기존 세션 종료, 로그인 시 비밀번호 변경 안내

## 테스트

배송 테스트에서 데이터를 삭제하므로, 별도의 임시 PostgreSQL 컨테이너에서 테스트합니다.
BE 폴더에서 아래 블록을 실행하면 테스트가 끝날 때 컨테이너와 데이터가 정리됩니다.

```bash
(
  set -e
  test_db="$(docker run -d --rm \
    -e POSTGRES_USER=gureumi -e POSTGRES_PASSWORD=gureumi -e POSTGRES_DB=gureumi \
    -p 127.0.0.1::5432 -v "$PWD/sql:/docker-entrypoint-initdb.d:ro" postgres:17)"
  trap 'docker stop "$test_db" >/dev/null 2>&1 || true' EXIT

  deadline=$((SECONDS + 30))
  until docker exec "$test_db" pg_isready -t 1 -h 127.0.0.1 -U gureumi -d gureumi >/dev/null 2>&1; do
    if (( SECONDS >= deadline )); then
      echo "테스트 PostgreSQL이 준비되지 않았습니다." >&2
      exit 1
    fi
    sleep 1
  done

  db_address="$(docker port "$test_db" 5432/tcp)"
  DATABASE_URL="postgresql://gureumi:gureumi@${db_address}/gureumi" uv run --locked pytest
)
```
