"""비밀번호 초기화 및 잠금 해제 (비상용, 평소에는 사용자 관리 화면에서 처리)

사용법: PYTHONPATH=src uv run python scripts/reset_password.py <아이디>
"""

import argparse
import sys
from getpass import getpass

import psycopg

from app.auth.schemas import PASSWORD_MAX_BYTES
from app.auth.service import hash_password
from app.config import settings


def main() -> None:
    parser = argparse.ArgumentParser(description="비밀번호 초기화 및 잠금 해제")
    parser.add_argument("username", help="아이디")
    args = parser.parse_args()

    password = getpass("비밀번호: ")
    if not password:
        sys.exit("비밀번호를 입력해 주세요.")
    if len(password.encode()) > PASSWORD_MAX_BYTES:
        sys.exit(f"비밀번호는 {PASSWORD_MAX_BYTES}바이트 이하로 입력해 주세요.")

    password_hash = hash_password(password)

    with psycopg.connect(settings.DATABASE_URL.get_secret_value()) as conn:
        row = conn.execute(
            """
            UPDATE users
            SET password_hash = %s,
                must_change_password = true,
                failed_login_count = 0, locked_at = NULL, locked_reason = NULL
            WHERE username = %s
            RETURNING id
            """,
            (password_hash, args.username),
        ).fetchone()
        if row is None:
            sys.exit(f"없는 아이디예요: {args.username}")

        conn.execute("DELETE FROM sessions WHERE user_id = %s", (row[0],))

    print(f"비밀번호를 초기화하고 잠금을 해제했어요: {args.username}")


if __name__ == "__main__":
    main()
