"""계정 생성 (첫 관리자 생성·비상용, 평소에는 사용자 관리 화면에서 추가)

사용법: PYTHONPATH=src uv run python scripts/create_user.py <아이디> <이름> [--role 역할]
"""

import argparse
import sys
from getpass import getpass
from typing import get_args

import psycopg

from app.auth.schemas import PASSWORD_MAX_BYTES, Role
from app.auth.service import hash_password
from app.config import settings


def main() -> None:
    parser = argparse.ArgumentParser(description="계정 생성")
    parser.add_argument("username", help="아이디")
    parser.add_argument("name", help="이름")
    parser.add_argument(
        "--role", choices=get_args(Role), default="admin", help="역할 (기본값: admin)"
    )
    args = parser.parse_args()

    password = getpass("비밀번호: ")
    if not password:
        sys.exit("비밀번호를 입력해 주세요.")
    if len(password.encode()) > PASSWORD_MAX_BYTES:
        sys.exit(f"비밀번호는 {PASSWORD_MAX_BYTES}바이트 이하로 입력해 주세요.")

    password_hash = hash_password(password)

    try:
        with psycopg.connect(settings.DATABASE_URL.get_secret_value()) as conn:
            conn.execute(
                """
                INSERT INTO users (username, name, role, password_hash)
                VALUES (%s, %s, %s, %s)
                """,
                (args.username, args.name, args.role, password_hash),
            )
    except psycopg.errors.UniqueViolation:
        sys.exit(f"이미 있는 아이디예요: {args.username}")

    print(f"계정을 만들었어요: {args.username} ({args.role})")


if __name__ == "__main__":
    main()
