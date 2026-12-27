import secrets
from unittest.mock import MagicMock

import psycopg
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from jwt.exceptions import ExpiredSignatureError, InvalidSignatureError
from pydantic import ValidationError

from app import auth, security


@pytest.fixture(autouse=True)
def isolate_auth(monkeypatch):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        secrets.token_hex(32),
    )

    monkeypatch.setattr(
        "app.auth.connect_db",
        MagicMock(),
    )


@pytest.fixture
def cursor():
    conn = auth.connect_db.return_value.__enter__.return_value

    return conn.cursor.return_value.__enter__.return_value


def bearer(token):
    return HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=token,
    )


def test_password_verification():
    password = secrets.token_urlsafe(20)

    stored = security.hash_password(password)

    assert stored != password

    assert security.verify_password(
        password,
        stored,
    )

    assert not security.verify_password(
        password + "x",
        stored,
    )


@pytest.mark.parametrize(
    "password",
    ["", None, 123],
)
def test_invalid_password(password):
    with pytest.raises(ValueError):
        security.hash_password(password)


def test_signup_rejects_admin_role():
    with pytest.raises(ValidationError) as exc:
        auth.SignupRequest(
            username="test_user",
            password=secrets.token_urlsafe(20),
            role="admin",
        )

    assert exc.value.errors()[0]["loc"] == ("role",)


def test_token_round_trip():
    token = security.create_access_token(42)

    payload = security.decode_access_token(token)

    assert payload["sub"] == "42"
    assert "exp" in payload


@pytest.mark.parametrize(
    "user_id",
    [0, -1, True, "42", None],
)
def test_invalid_user_id(user_id):
    with pytest.raises(ValueError):
        security.create_access_token(user_id)


def test_expired_token(monkeypatch):
    monkeypatch.setattr(
        security,
        "ACCESS_TOKEN_EXPIRE_MINUTES",
        -1,
    )

    token = security.create_access_token(42)

    with pytest.raises(ExpiredSignatureError):
        security.decode_access_token(token)

    with pytest.raises(HTTPException) as exc:
        auth.get_current_user(bearer(token))

    assert exc.value.status_code == 401

    auth.connect_db.assert_not_called()


def test_wrong_signature(monkeypatch):
    token = security.create_access_token(42)

    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        secrets.token_hex(32),
    )

    with pytest.raises(InvalidSignatureError):
        security.decode_access_token(token)

    with pytest.raises(HTTPException) as exc:
        auth.get_current_user(bearer(token))

    assert exc.value.status_code == 401

    auth.connect_db.assert_not_called()


@pytest.mark.parametrize(
    "credentials",
    [None, bearer("invalid")],
)
def test_missing_or_invalid_credentials(credentials):
    with pytest.raises(HTTPException) as exc:
        auth.get_current_user(credentials)

    assert exc.value.status_code == 401

    assert exc.value.headers["WWW-Authenticate"] == "Bearer"

    auth.connect_db.assert_not_called()


def test_login_and_current_user(cursor):
    password = secrets.token_urlsafe(20)

    cursor.fetchone.side_effect = [
        {
            "id": 42,
            "password_hash": security.hash_password(password),
        },
        {
            "id": 42,
            "username": "test_user",
            "role": "student",
        },
    ]

    request = auth.LoginRequest(
        username="test_user",
        password=password,
    )

    result = auth.login(request)

    assert result.token_type == "bearer"

    assert security.decode_access_token(
        result.access_token
    )["sub"] == "42"

    user = auth.get_current_user(
        bearer(result.access_token)
    )

    assert user.id == 42
    assert user.role == "student"


@pytest.mark.parametrize(
    "exists",
    [True, False],
)
def test_failed_login(cursor, exists):
    cursor.fetchone.return_value = (
        {
            "id": 42,
            "password_hash": security.hash_password(
                secrets.token_urlsafe(20)
            ),
        }
        if exists
        else None
    )

    request = auth.LoginRequest(
        username="test_user",
        password=secrets.token_urlsafe(20),
    )

    with pytest.raises(HTTPException) as exc:
        auth.login(request)

    assert exc.value.status_code == 401

    assert exc.value.detail == "Incorrect username or password."


def test_deleted_user(cursor):
    cursor.fetchone.return_value = None

    token = security.create_access_token(42)

    with pytest.raises(HTTPException) as exc:
        auth.get_current_user(bearer(token))

    assert exc.value.status_code == 401


def test_database_unavailable():
    auth.connect_db.side_effect = psycopg.OperationalError()

    token = security.create_access_token(42)

    with pytest.raises(HTTPException) as exc:
        auth.get_current_user(bearer(token))

    assert exc.value.status_code == 503


@pytest.mark.parametrize(
    "role",
    ["student", "professor"],
)
def test_non_admin_forbidden(role):
    user = auth.UserResponse(
        id=42,
        username="test_user",
        role=role,
    )

    with pytest.raises(HTTPException) as exc:
        auth.require_admin(user)

    assert exc.value.status_code == 403


def test_admin_allowed():
    user = auth.UserResponse(
        id=42,
        username="test_user",
        role="admin",
    )

    assert auth.require_admin(user) == user