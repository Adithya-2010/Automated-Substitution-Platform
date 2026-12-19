import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

SECRET_KEY = os.environ.get("AUTH_SECRET_KEY", "dev-secret-change-in-production")
TOKEN_TTL_SECONDS = 60 * 60 * 24  # 24 hours

_bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(plain_password: str) -> str:
    """Create a salted SHA-256 password hash (`salt$digest`)."""
    salt = secrets.token_hex(16)
    digest = hashlib.sha256(f"{salt}:{plain_password}".encode("utf-8")).hexdigest()
    return f"{salt}${digest}"


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a salted SHA-256 hash (`salt$digest`)."""
    parts = stored_hash.split("$", 1)
    if len(parts) != 2:
        return False
    salt, expected_digest = parts
    actual_digest = hashlib.sha256(
        f"{salt}:{plain_password}".encode("utf-8")
    ).hexdigest()
    return hmac.compare_digest(actual_digest, expected_digest)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_access_token(
    user_id: int, role: str, expires_in: int = TOKEN_TTL_SECONDS
) -> str:
    """Create an HMAC-SHA256 signed bearer token with an expiration timestamp."""
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "role": role,
        "exp": int(time.time()) + expires_in,
    }
    header_b64 = _b64url_encode(
        json.dumps(header, separators=(",", ":")).encode("utf-8")
    )
    payload_b64 = _b64url_encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    )
    signing_input = f"{header_b64}.{payload_b64}"
    signature = hmac.new(
        SECRET_KEY.encode("utf-8"),
        signing_input.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    sig_b64 = _b64url_encode(signature)
    return f"{signing_input}.{sig_b64}"


def decode_access_token(token: str) -> dict[str, Any] | None:
    """Verify signature and expiration of a signed bearer token."""
    parts = token.split(".")
    if len(parts) != 3:
        return None

    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}"
    expected_sig = hmac.new(
        SECRET_KEY.encode("utf-8"),
        signing_input.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    expected_sig_b64 = _b64url_encode(expected_sig)

    if not hmac.compare_digest(sig_b64, expected_sig_b64):
        return None

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None

    if not isinstance(payload, dict):
        return None

    exp = payload.get("exp")
    sub = payload.get("sub")
    if not isinstance(exp, (int, float)) or not isinstance(sub, int):
        return None

    if time.time() >= exp:
        return None

    return payload


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def make_auth_dependencies(get_db):
    """Build reusable FastAPI auth and role-guard dependencies bound to get_db."""

    def get_current_user(
        credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
        db: sqlite3.Connection = Depends(get_db),
    ) -> dict[str, Any]:
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise _unauthorized("Missing or invalid authorization header")

        payload = decode_access_token(credentials.credentials)
        if payload is None:
            raise _unauthorized("Invalid or expired token")

        row = db.execute(
            "SELECT id, email, full_name, role, COALESCE(is_super_admin, 0) AS is_super_admin FROM users WHERE id = ?;",
            (payload["sub"],),
        ).fetchone()
        if row is None:
            raise _unauthorized("User not found")

        return {
            "id": row["id"],
            "name": row["full_name"],
            "email": row["email"],
            "role": row["role"],
            "is_super_admin": bool(row["is_super_admin"]),
        }

    def require_admin(
        current_user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if current_user["role"] != "ADMIN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Admin access required",
            )
        return current_user

    def require_super_admin(
        current_user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if current_user["role"] != "ADMIN" or not current_user.get("is_super_admin"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Super Admin access required.",
            )
        return current_user

    def require_teacher(
        current_user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if current_user["role"] != "TEACHER":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Teacher access required",
            )
        return current_user

    return get_current_user, require_admin, require_super_admin, require_teacher
