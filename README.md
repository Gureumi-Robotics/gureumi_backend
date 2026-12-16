# Gureumi Backend

로봇 상태신호를 수신하고 웹에 전달하기 위한 FastAPI 백엔드입니다.

## 프로젝트 구조

```text
gureumi_backend_new/
├── src/
│   └── app/
│       ├── auth/             # 로그인·로그아웃·세션
│       ├── robot/            # Jetson 신호 수신
│       ├── web/              # 웹에 로봇 상태 전달
│       ├── config.py         # 환경 변수와 공통 설정
│       ├── database.py       # DB 연결
│       └── main.py           # FastAPI 앱 생성
├── sql/
│   └── schema.sql            # 테이블 생성 SQL (DB 최초 실행 시 자동 적용)
├── scripts/
│   ├── create_user.py        # 계정 생성 스크립트
│   └── reset_password.py     # 비밀번호 초기화 스크립트 (비상용)
├── tests/                    # pytest 테스트
├── docker-compose.yml        # 로컬 PostgreSQL
├── .env.example              # 환경 변수 견본
├── pyproject.toml            # 프로젝트 정보와 의존성 설정
├── uv.lock                   # 의존성 버전 잠금 파일
└── README.md
```

## 설치 및 실행

```bash
cp .env.example .env          # 최초 1회
docker compose up -d          # PostgreSQL 실행
uv sync --locked
uv run uvicorn app.main:app --app-dir src --reload
```

- 서버: http://localhost:8000
- API 문서(Swagger): http://localhost:8000/docs
- DB 최초 실행 시 `sql/schema.sql` 자동 적용
- `sql/schema.sql` 변경 시 `docker compose down -v && docker compose up -d`로 DB 재생성 (기존 데이터 삭제)

## 계정 생성

회원가입 기능 없으므로 첫 관리자는 스크립트로 생성 (이후 사용자는 사용자 관리 화면에서 추가)

```bash
PYTHONPATH=src uv run python scripts/create_user.py <아이디> <이름>                  # 관리자
PYTHONPATH=src uv run python scripts/create_user.py <아이디> <이름> --role operator  # 역할 지정
```

- 역할: `admin`(관리자), `operator`(운영자), `viewer`(조회자), 기본값 `admin`
- 실행 후 비밀번호 입력 (화면에 표시되지 않음)

## 비밀번호 초기화 (비상용)

관리자가 잠기거나 비밀번호를 잊어 사용자 관리 화면을 쓸 수 없을 때 사용

```bash
PYTHONPATH=src uv run python scripts/reset_password.py <아이디>
```

- 실행 후 새 비밀번호 입력 (화면에 표시되지 않음)
- 잠금 해제, 기존 세션 종료, 로그인 시 비밀번호 변경 안내

## 테스트

DB 실행 중인 상태에서 실행

```bash
uv run pytest
```
