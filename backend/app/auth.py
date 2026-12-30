"""配置式账户认证与角色校验（管理员 / 员工）。

使用 HMAC 签名的 HttpOnly Cookie 保存登录态，不依赖额外第三方包。
"""
import base64
import hashlib
import hmac
import json
import time
from typing import Optional

from fastapi import Depends, HTTPException, Request, Response, status
from pydantic import BaseModel

from .config import settings

COOKIE_NAME = "ecom_session"


class AuthUser(BaseModel):
    username: str
    role: str
    display_name: str


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _sign(body: str) -> str:
    digest = hmac.new(settings.auth_secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return _b64encode(digest)


def create_session_token(user: AuthUser) -> str:
    payload = {
        "sub": user.username,
        "role": user.role,
        "name": user.display_name,
        "exp": int(time.time()) + settings.session_ttl_days * 86400,
    }
    body = _b64encode(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    return f"{body}.{_sign(body)}"


def verify_session_token(token: str) -> Optional[AuthUser]:
    try:
        body, signature = token.split(".", 1)
        if not hmac.compare_digest(signature, _sign(body)):
            return None
        payload = json.loads(_b64decode(body).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        username = str(payload.get("sub", ""))
        role = str(payload.get("role", ""))
        name = str(payload.get("name", username))
        if not username or role not in ("admin", "employee"):
            return None
        # 与当前配置账户保持一致，避免删除/改名后旧令牌继续生效
        accounts = _accounts()
        account = accounts.get(username)
        if not account or account["role"] != role:
            return None
        return AuthUser(username=username, role=role, display_name=name or account["display_name"])
    except Exception:
        return None


def _accounts() -> dict:
    return {
        settings.admin_username: {
            "password": settings.admin_password,
            "role": "admin",
            "display_name": settings.admin_display_name,
        },
        settings.employee_username: {
            "password": settings.employee_password,
            "role": "employee",
            "display_name": settings.employee_display_name,
        },
    }


def authenticate(username: str, password: str) -> Optional[AuthUser]:
    account = _accounts().get(username)
    if not account:
        return None
    if not hmac.compare_digest(account["password"], password):
        return None
    return AuthUser(username=username, role=account["role"], display_name=account["display_name"])


def get_current_user(request: Request) -> Optional[AuthUser]:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    return verify_session_token(token)


def require_user(user: Optional[AuthUser] = Depends(get_current_user)) -> AuthUser:
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="请先登录")
    return user


def require_admin(user: AuthUser = Depends(require_user)) -> AuthUser:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可执行此操作")
    return user


def set_session_cookie(response: Response, user: AuthUser) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=create_session_token(user),
        max_age=settings.session_ttl_days * 86400,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=COOKIE_NAME, path="/", samesite="lax", secure=settings.cookie_secure)
