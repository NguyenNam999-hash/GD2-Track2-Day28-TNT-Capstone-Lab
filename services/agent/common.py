import hmac
import os
from dataclasses import dataclass

import httpx
import jwt
from fastapi import HTTPException

ISSUER = "vin-day28"
READERS = frozenset({"viewer", "analyst", "admin"})
WRITERS = frozenset({"analyst", "admin"})
ALL_ROLES = READERS | {"research"}
TOOLS = {
    "describe_dataset": ("data", ALL_ROLES),
    "read_crm": ("data", READERS),
    "read_erp": ("data", WRITERS),
    "query_gold": ("data", READERS),
    "get_lineage": ("data", READERS),
    "search_documents": ("knowledge", ALL_ROLES),
    "get_document": ("knowledge", ALL_ROLES),
    "create_credit_request": ("actions", WRITERS),
    "run_python": ("sandbox", READERS),
    "ask_research_agent": ("research", WRITERS),
}


@dataclass(frozen=True)
class Identity:
    sub: str
    role: str
    token: str


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def issue(sub, role, ttl=3600, **extra):
    import time

    now = int(time.time())
    return jwt.encode(
        dict(iss=ISSUER, sub=sub, role=role, iat=now, exp=now + ttl, **extra),
        os.environ["JWT_SECRET"],
        algorithm="HS256",
    )


def token_from(header):
    scheme, _, token = (header or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Thiếu bearer token")
    return token


def identity(header):
    token = token_from(header)
    try:
        claims = jwt.decode(
            token, os.environ["JWT_SECRET"], algorithms=["HS256"], issuer=ISSUER,
            options={"require": ["sub", "role", "iat", "exp"]},
        )
    except jwt.InvalidTokenError as exc:
        raise HTTPException(401, "JWT không hợp lệ") from exc
    role = claims["role"]
    if not isinstance(role, str) or role not in ALL_ROLES or not claims["sub"]:
        raise HTTPException(403, "Danh tính hoặc vai trò không hợp lệ")
    return Identity(claims["sub"], role, token)


def authorize(user, name):
    if name not in TOOLS:
        raise HTTPException(404, "Công cụ không tồn tại")
    if user.role not in TOOLS[name][1]:
        raise HTTPException(403, "Vai trò không có quyền gọi công cụ")


def check_secret(header, variable):
    if not hmac.compare_digest(token_from(header).encode(), os.environ[variable].encode()):
        raise HTTPException(401, "Bearer token không hợp lệ")


async def request(method, url, *, headers=None, **kwargs):
    try:
        async with httpx.AsyncClient(timeout=30, headers=headers) as client:
            response = await client.request(method, url, **kwargs)
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "Dịch vụ phụ thuộc trả lỗi") from exc
