"""共用登入與登出。保留其他模組使用的兩個權限函式。"""
import secrets

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError
from starlette.concurrency import run_in_threadpool

from db import getDB

router = APIRouter()
templates = Jinja2Templates(directory="templates")
password_hasher = PasswordHash.recommended()
# 帳號不存在時也進行密碼檢查，避免直接跳過驗證。
dummy_hash = password_hasher.hash(secrets.token_urlsafe(32))


def get_current_user(request: Request):
    return request.session.get("user")


def require_login(request: Request, roles: tuple = ()):
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="請先登入")
    if roles and user.get("role") not in roles:
        raise HTTPException(status_code=403, detail="權限不足")
    return user


def csrf_token(request: Request):
    # 每個瀏覽器的 session 各有自己的表單驗證碼。
    if "csrf_token" not in request.session:
        request.session["csrf_token"] = secrets.token_urlsafe(32)
    return request.session["csrf_token"]


def check_csrf(request: Request, token: str):
    expected = request.session.get("csrf_token")
    if not isinstance(expected, str) or not secrets.compare_digest(expected, token):
        raise HTTPException(status_code=403, detail="表單已失效，請重新開啟頁面")


def verify_password(password: str, stored_hash: str):
    try:
        return password_hasher.verify(password, stored_hash)
    except (ValueError, UnknownHashError):
        return False


def login_response(request: Request, error="", status_code=200):
    return templates.TemplateResponse(
        request,
        "auth/login.html",
        {
            "user": get_current_user(request),
            "csrf_token": csrf_token(request),
            "error": error,
        },
        status_code=status_code,
    )


@router.get("/login")
async def login_page(request: Request):
    if get_current_user(request):
        return RedirectResponse("/", status_code=303)
    return login_response(request)


@router.post("/login")
async def login(
    request: Request,
    username: str = Form(..., min_length=1, max_length=50),
    password: str = Form(..., min_length=1, max_length=1024),
    token: str = Form(...),
    conn=Depends(getDB),
):
    check_csrf(request, token)
    cursor = await conn.execute(
        "SELECT id, username, password_hash, role, status FROM users WHERE username = %s",
        (username.strip(),),
    )
    user = await cursor.fetchone()
    stored_hash = user["password_hash"] if user else dummy_hash
    valid = await run_in_threadpool(verify_password, password, stored_hash)

    if not user or not valid:
        return login_response(request, "帳號或密碼不正確。", status_code=401)
    if user["status"] != "approved":
        return login_response(request, "帳號尚未通過審核。", status_code=403)
    if user["role"] not in ("admin", "teacher", "user"):
        return login_response(request, "帳號角色設定有誤。", status_code=403)

    # session 只記錄必要資訊，不放入密碼或雜湊。
    request.session.clear()
    request.session["user"] = {
        "id": user["id"],
        "username": user["username"],
        "role": user["role"],
    }
    destination = "/space/admin/rooms" if user["role"] == "admin" else "/"
    return RedirectResponse(destination, status_code=303)


@router.get("/logout")
async def logout_page(request: Request):
    # 原本共用導覽列使用 GET 連結；這裡先顯示確認頁。
    if not get_current_user(request):
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(
        request,
        "auth/logout.html",
        {"user": get_current_user(request), "csrf_token": csrf_token(request)},
    )


@router.post("/logout")
async def logout(request: Request, token: str = Form(...)):
    check_csrf(request, token)
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


# 下一階段：公開註冊（pending）與管理員帳號審核。
