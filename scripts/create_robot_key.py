"""호기별 Jetson 접속 키 발급 (다시 실행하면 새 키로 바뀌고 예전 키는 바로 못 씀)

사용법: PYTHONPATH=src uv run python scripts/create_robot_key.py <호기 번호>
"""

import argparse
import secrets
import sys

import psycopg

from app.auth.service import hash_token
from app.config import settings


def main() -> None:
    parser = argparse.ArgumentParser(description="호기 접속 키 발급")
    parser.add_argument("robot_id", type=int, help="호기 번호")
    args = parser.parse_args()

    key = secrets.token_urlsafe(32)

    try:
        with psycopg.connect(settings.DATABASE_URL.get_secret_value()) as conn:
            conn.execute(
                """
                INSERT INTO robot_keys (robot_id, key_hash)
                VALUES (%s, %s)
                ON CONFLICT (robot_id)
                DO UPDATE SET key_hash = EXCLUDED.key_hash, created_at = now()
                """,
                (args.robot_id, hash_token(key)),
            )
    except psycopg.errors.ForeignKeyViolation:
        sys.exit(f"없는 호기예요: {args.robot_id}")

    print(f"{args.robot_id}호기 키를 발급했어요. 지금 한 번만 보여 줘요.")
    print(key)


if __name__ == "__main__":
    main()
