import secrets

import bcrypt
import pytest

from helpers import PASSWORD, run_sql


def _create_user():
    name = f"test_{secrets.token_hex(4)}"
    password_hash = bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt()).decode()
    run_sql(
        "INSERT INTO users (username, name, password_hash) VALUES (%s, %s, %s)",
        (name, name, password_hash),
    )
    return name


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def username():
    name = _create_user()
    yield name
    run_sql("DELETE FROM users WHERE username = %s", (name,))


@pytest.fixture
def other_username():
    name = _create_user()
    yield name
    run_sql("DELETE FROM users WHERE username = %s", (name,))
