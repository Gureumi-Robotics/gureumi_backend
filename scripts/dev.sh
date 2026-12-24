#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname -- "${BASH_SOURCE[0]}")/.."

usage() {
  cat <<'EOF'
사용법:
  ./scripts/dev.sh
  ./scripts/dev.sh create-user <아이디> <이름> [--role 역할]
EOF
}

case "${1:-}" in
  ''|create-user) ;;
  -h|--help) usage; exit 0 ;;
  *) usage >&2; exit 2 ;;
esac

# 기본 호스트 포트는 5432이고, 사용 중이면 DB_PORT로 변경한다.
compose() {
  docker compose -f docker-compose.yml -f - "$@" <<'YAML'
services:
  db:
    ports: !override
      - "127.0.0.1:${DB_PORT:-5432}:5432"
YAML
}

compose up -d db
for ((attempt = 1; attempt <= 30; attempt++)); do
  if compose exec -T db pg_isready -h 127.0.0.1 -U gureumi -d gureumi >/dev/null 2>&1; then
    break
  fi
  if [[ "$attempt" == 30 ]]; then
    echo "로컬 PostgreSQL이 준비되지 않았습니다." >&2
    exit 1
  fi
  sleep 1
done
db_port="$(compose port db 5432)"
db_port="${db_port##*:}"

export DATABASE_URL="postgresql://gureumi:gureumi@127.0.0.1:$db_port/gureumi"
export COOKIE_SECURE="${COOKIE_SECURE:-false}"
export CORS_ORIGINS="${CORS_ORIGINS:-[\"http://localhost:5173\",\"http://127.0.0.1:5173\"]}"

if [[ "${1:-}" == create-user ]]; then
  shift
  export PYTHONPATH=src
  exec uv run --locked python scripts/create_user.py "$@"
fi

echo "DB: 127.0.0.1:$db_port"
exec uv run --locked python -m uvicorn app.main:app --app-dir src --reload --host 127.0.0.1 --port "${PORT:-8000}"
