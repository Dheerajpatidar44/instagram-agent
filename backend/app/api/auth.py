"""Login-only admin authentication endpoints using signed HttpOnly session cookies."""

import base64
import hashlib
import hmac
import json
import threading
import time
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel

from app.config import Settings, get_settings

router = APIRouter(prefix="/api/auth", tags=["auth"])

COOKIE_NAME = "ig_auto_session"


class LoginRequest(BaseModel):
    username: str
    password: str


class AuthStatusResponse(BaseModel):
    authenticated: bool
    username: Optional[str] = None
    configured: bool = True


def _get_signing_secret(settings: Settings) -> bytes:
    secret = (settings.admin_session_secret or "").strip()
    if not secret:
        # Derive a deterministic fallback only from configured credentials so restarts stay valid.
        seed = f"{settings.admin_username}:{settings.admin_password}:ig-automation-local"
        secret = hashlib.sha256(seed.encode("utf-8")).hexdigest()
    return secret.encode("utf-8")


def _sign_token(username: str, ttl_hours: int, secret: bytes) -> str:
    payload = {
        "u": username,
        "exp": int(time.time()) + ttl_hours * 3600,
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(secret, b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def _verify_token(token: str, secret: bytes) -> Optional[str]:
    if not token or "." not in token:
        return None
    parts = token.split(".", 1)
    if len(parts) != 2:
        return None
    b64, sig = parts
    expected = hmac.new(secret, b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    padding = "=" * (-len(b64) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode((b64 + padding).encode("ascii")))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        username = payload.get("u")
        return str(username) if username else None
    except Exception:
        return None


def get_current_admin(request: Request) -> Optional[str]:
    settings = get_settings()
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    return _verify_token(token, _get_signing_secret(settings))


def require_admin_auth(request: Request) -> str:
    username = get_current_admin(request)
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return username


def _is_https_request(request: Request) -> bool:
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return proto == "https" or request.url.scheme == "https"


# Lightweight in-memory brute-force protection for single-replica deployment.
_LOGIN_MAX_FAILURES = 5
_LOGIN_WINDOW_SECONDS = 300
_login_lock = threading.Lock()
_login_failures: dict[str, list[float]] = {}


def _get_client_ip(request: Request) -> str:
    fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if fwd:
        return fwd
    return request.client.host if request.client else "unknown"


def _check_login_rate_limit(ip: str) -> int | None:
    now = time.time()
    cutoff = now - _LOGIN_WINDOW_SECONDS
    with _login_lock:
        recent = [ts for ts in _login_failures.get(ip, []) if ts > cutoff]
        if recent:
            _login_failures[ip] = recent
        else:
            _login_failures.pop(ip, None)
        if len(recent) >= _LOGIN_MAX_FAILURES:
            oldest = recent[0]
            return max(1, int((oldest + _LOGIN_WINDOW_SECONDS) - now))
    return None


def _record_login_failure(ip: str) -> None:
    now = time.time()
    cutoff = now - _LOGIN_WINDOW_SECONDS
    with _login_lock:
        recent = [ts for ts in _login_failures.get(ip, []) if ts > cutoff]
        recent.append(now)
        _login_failures[ip] = recent


def _clear_login_failures(ip: str) -> None:
    with _login_lock:
        _login_failures.pop(ip, None)


@router.post("/login", response_model=AuthStatusResponse)
async def login(
    body: LoginRequest, request: Request, response: Response
) -> AuthStatusResponse:
    settings = get_settings()
    expected_user = (settings.admin_username or "").strip()
    expected_pass = (settings.admin_password or "").strip()

    if not expected_user or not expected_pass:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin credentials are not configured in backend .env (ADMIN_USERNAME, ADMIN_PASSWORD).",
        )

    client_ip = _get_client_ip(request)
    retry_after = _check_login_rate_limit(client_ip)
    if retry_after is not None:
        mins = max(1, (retry_after + 59) // 60)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed login attempts. Please wait {mins} minute(s).",
            headers={"Retry-After": str(retry_after)},
        )

    user_ok = hmac.compare_digest(body.username.strip(), expected_user)
    pass_ok = hmac.compare_digest(body.password, expected_pass)
    if not (user_ok and pass_ok):
        _record_login_failure(client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    _clear_login_failures(client_ip)

    token = _sign_token(
        expected_user,
        settings.admin_session_ttl_hours,
        _get_signing_secret(settings),
    )
    is_https = _is_https_request(request)
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="none" if is_https else "lax",
        secure=is_https,
        max_age=settings.admin_session_ttl_hours * 3600,
        path="/",
    )
    return AuthStatusResponse(authenticated=True, username=expected_user, configured=True)


@router.post("/logout", response_model=AuthStatusResponse)
async def logout(request: Request, response: Response) -> AuthStatusResponse:
    is_https = _is_https_request(request)
    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        samesite="none" if is_https else "lax",
        secure=is_https,
    )
    settings = get_settings()
    configured = bool((settings.admin_username or "").strip() and (settings.admin_password or "").strip())
    return AuthStatusResponse(authenticated=False, username=None, configured=configured)


@router.get("/me", response_model=AuthStatusResponse)
async def me(request: Request) -> AuthStatusResponse:
    settings = get_settings()
    configured = bool((settings.admin_username or "").strip() and (settings.admin_password or "").strip())
    username = get_current_admin(request)
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
        )
    return AuthStatusResponse(authenticated=True, username=username, configured=configured)
