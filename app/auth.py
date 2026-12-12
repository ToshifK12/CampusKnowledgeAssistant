import logging
from typing import Literal
from jwt.exceptions import InvalidTokenError

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field


from app.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from ingest import connect_db


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication"])
bearer_scheme = HTTPBearer(auto_error=False)

DUMMY_PASSWORD_HASH = hash_password("dummy-password-not-an-account")


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(
        min_length=3,
        max_length=50,
        pattern=r"^[a-z0-9_]+$",
    )
    password: str = Field(
        min_length=12,
        max_length=128,
        repr=False,
    )


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128, repr=False)


class UserResponse(BaseModel):
    id: int
    username: str
    role: Literal["student", "professor", "admin"]


class TokenResponse(BaseModel):
    access_token: str = Field(repr=False)
    token_type: Literal["bearer"] = "bearer"

def authentication_error():
    return HTTPException(
        status_code=401,
        detail="Invalid or expired authentication credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )

def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> UserResponse:
    if credentials is None:
        raise authentication_error()

    try:
        payload = decode_access_token(credentials.credentials)
        subject = payload["sub"]

        if not isinstance(subject, str):
            raise InvalidTokenError("Invalid subject.")

        if not subject.isascii() or not subject.isdecimal():
            raise InvalidTokenError("Invalid subject.")

        user_id = int(subject)

        if not 1 <= user_id <= 9223372036854775807:
            raise InvalidTokenError("Invalid user ID.")

    except InvalidTokenError as exc:
        raise authentication_error() from exc

    try:
        with connect_db() as conn:
            with conn.cursor(row_factory=dict_row) as cursor:
                cursor.execute(
                    """
                    SELECT id, username, role
                    FROM users
                    WHERE id = %s;
                    """,
                    (user_id,),
                )
                user = cursor.fetchone()

    except psycopg.Error as exc:
        logger.error(
            "User lookup failed (%s).",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Account service is unavailable.",
        ) from exc

    if user is None:
        raise authentication_error()

    return UserResponse(**user)

def require_admin(
    current_user: UserResponse = Depends(get_current_user),
) -> UserResponse:
    if current_user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Admin access is required.",
        )

    return current_user

@router.post("/signup", response_model=UserResponse, status_code=201)
def signup(request: SignupRequest):
    hashed_password = hash_password(request.password)

    try:
        with connect_db() as conn:
            with conn.cursor(row_factory=dict_row) as cursor:
                cursor.execute(
                    """
                    INSERT INTO users (username, password_hash, role)
                    VALUES (%s, %s, 'student')
                    RETURNING id, username, role;
                    """,
                    (request.username, hashed_password),
                )
                user = cursor.fetchone()

    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(
            status_code=409,
            detail="Username is already in use.",
        ) from exc

    except psycopg.Error as exc:
        logger.error(
            "Signup database request failed (%s).",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Account service is unavailable. Try again later.",
        ) from exc

    return UserResponse(**user)


@router.post("/login", response_model=TokenResponse)
def login(request: LoginRequest):
    try:
        with connect_db() as conn:
            with conn.cursor(row_factory=dict_row) as cursor:
                cursor.execute(
                    """
                    SELECT id, password_hash
                    FROM users
                    WHERE username = %s;
                    """,
                    (request.username,),
                )
                user = cursor.fetchone()

    except psycopg.Error as exc:
        logger.error(
            "Login database request failed (%s).",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Account service is unavailable. Try again later.",
        ) from exc

    stored_hash = (
        user["password_hash"]
        if user is not None
        else DUMMY_PASSWORD_HASH
    )

    try:
        password_valid = verify_password(request.password, stored_hash)

    except Exception as exc:
        logger.error(
            "Password verification failed (%s).",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=500,
            detail="Login could not be completed.",
        ) from exc

    if user is None or not password_valid:
        raise HTTPException(
            status_code=401,
            detail="Incorrect username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        token = create_access_token(user["id"])

    except (KeyError, ValueError) as exc:
        logger.error(
            "Token configuration failed (%s).",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Login service is unavailable. Try again later.",
        ) from exc

    return TokenResponse(access_token=token)

@router.get("/me", response_model=UserResponse)
def read_current_user(
    current_user: UserResponse = Depends(get_current_user),
):
    return current_user