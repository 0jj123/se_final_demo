"""共用登入與登出。保留其他模組使用的兩個權限函式。"""
import secrets
import logging

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError
from psycopg import sql
from psycopg.errors import ForeignKeyViolation
from starlette.concurrency import run_in_threadpool

from db import getDB
from demo_accounts import DEMO_ACCOUNTS, demo_enabled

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


class RefreshUserSessionMiddleware:
    """每次請求重新確認帳號，讓已刪除帳號的舊登入狀態立即失效。"""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            session = scope.get("session", {})
            user = session.get("user")
            if user:
                async with scope["app"].state.pool.connection() as conn:
                    cursor = await conn.execute(
                        "SELECT id, username, role, status FROM users WHERE id = %s",
                        (user.get("id"),),
                    )
                    current = await cursor.fetchone()
                if not current or current["status"] != "approved" or current["role"] not in ("admin", "teacher", "user"):
                    session.clear()
                else:
                    session["user"] = {
                        "id": current["id"],
                        "username": current["username"],
                        "role": current["role"],
                    }
        await self.app(scope, receive, send)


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


def safe_next(url: str) -> str:
    """登入後要回去的頁面：只接受站內路徑，避免被導到外部網站。"""
    url = (url or "").strip()
    if url.startswith("/") and not url.startswith("//") and "\\" not in url and not url.startswith("/login"):
        return url
    return ""


def login_response(request: Request, error="", status_code=200, next_url=""):
    next_url = safe_next(next_url)
    return templates.TemplateResponse(
        request,
        "auth/login.html",
        {
            "user": get_current_user(request),
            "csrf_token": csrf_token(request),
            "error": error,
            # 從需要登入的頁面被導過來時，登入後回到原本頁面
            "next_url": next_url,
            # demo 帳號表格；.env 設 DEMO_ACCOUNTS=false 時不顯示
            "demo_accounts": DEMO_ACCOUNTS if demo_enabled() else [],
        },
        status_code=status_code,
    )


@router.get("/login")
async def login_page(request: Request, next: str = ""):
    if get_current_user(request):
        return RedirectResponse(safe_next(next) or "/", status_code=303)
    return login_response(request, next_url=next)


@router.post("/login")
async def login(
    request: Request,
    username: str = Form(..., min_length=1, max_length=50),
    password: str = Form(..., min_length=1, max_length=1024),
    token: str = Form(...),
    next: str = Form("", max_length=2000),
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
        return login_response(request, "帳號或密碼不正確。", status_code=401, next_url=next)
    if user["status"] != "approved":
        return login_response(request, "帳號尚未通過審核。", status_code=403, next_url=next)
    if user["role"] not in ("admin", "teacher", "user"):
        return login_response(request, "帳號角色設定有誤。", status_code=403, next_url=next)

    # session 只記錄必要資訊，不放入密碼或雜湊。
    request.session.clear()
    request.session["user"] = {
        "id": user["id"],
        "username": user["username"],
        "role": user["role"],
    }
    destination = safe_next(next) or ("/space/admin/rooms" if user["role"] == "admin" else "/")
    return RedirectResponse(destination, status_code=303)


@router.get("/logout/confirm-token")
async def logout_confirm_token(request: Request):
    """供共用導覽列的登出確認視窗取得 CSRF token。"""
    if not get_current_user(request):
        raise HTTPException(status_code=401, detail="請先登入")
    from fastapi.responses import JSONResponse
    return JSONResponse(
        {"token": csrf_token(request)},
        headers={"Cache-Control": "no-store"},
    )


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


def register_response(request: Request, error="", status_code=200, username="", role="user"):
    return templates.TemplateResponse(
        request,
        "auth/register.html",
        {
            "user": get_current_user(request),
            "csrf_token": csrf_token(request),
            "error": error,
            "username": username,
            "selected_role": role,
            "success": False,
        },
        status_code=status_code,
    )


@router.get("/register")
async def register_page(request: Request):
    return register_response(request)


@router.post("/register")
async def register(
    request: Request,
    username: str = Form(..., min_length=1, max_length=50),
    password: str = Form(..., min_length=12, max_length=1024),
    confirm_password: str = Form(..., min_length=1, max_length=1024),
    role: str = Form("user"),
    token: str = Form(...),
    conn=Depends(getDB),
):
    check_csrf(request, token)
    username = username.strip()
    # 註冊者只能申請一般使用者或老師，不能自行建立管理員。
    if role not in ("user", "teacher"):
        raise HTTPException(status_code=400, detail="無效的申請身分")
    if not username:
        return register_response(request, "帳號不能只填空白。", 400, username, role)
    if password != confirm_password:
        return register_response(request, "兩次輸入的密碼不一致。", 400, username, role)

    hashed = await run_in_threadpool(password_hasher.hash, password)
    cursor = await conn.execute(
        """
        INSERT INTO users (username, password_hash, role, status)
        VALUES (%s, %s, %s, 'pending')
        ON CONFLICT (username) DO NOTHING
        RETURNING id
        """,
        (username, hashed, role),
    )
    created = await cursor.fetchone()
    if created is None:
        return register_response(request, "這個帳號已被使用，請換一個。", 409, username, role)
    await conn.commit()
    return RedirectResponse("/register/complete", status_code=303)


@router.get("/register/complete")
async def register_complete(request: Request):
    return templates.TemplateResponse(
        request,
        "auth/register.html",
        {"user": get_current_user(request), "success": True},
    )


async def checked_admin(request: Request, conn):
    user = require_login(request, roles=("admin",))
    # 審核帳號前，重新確認資料庫中的管理員角色與狀態。
    cursor = await conn.execute(
        "SELECT id, role, status FROM users WHERE id = %s", (user["id"],)
    )
    current = await cursor.fetchone()
    if not current or current["role"] != "admin" or current["status"] != "approved":
        request.session.clear()
        raise HTTPException(status_code=403, detail="管理員權限已失效，請重新登入")
    return user


@router.get("/admin/users")
async def review_users(request: Request, conn=Depends(getDB)):
    user = await checked_admin(request, conn)
    cursor = await conn.execute(
        """
        SELECT id, username, role, status FROM users
        ORDER BY CASE WHEN status = 'pending' THEN 0 ELSE 1 END, id
        """
    )
    users = await cursor.fetchall()
    return templates.TemplateResponse(
        request,
        "auth/users.html",
        {
            "user": user,
            "users": users,
            "csrf_token": csrf_token(request),
            "notice": request.session.pop("account_notice", None),
        },
    )


@router.post("/admin/users/{user_id}/approve")
async def approve_user(
    request: Request,
    user_id: int,
    token: str = Form(...),
    conn=Depends(getDB),
):
    await checked_admin(request, conn)
    check_csrf(request, token)
    cursor = await conn.execute(
        """
        UPDATE users SET status = 'approved'
        WHERE id = %s AND status = 'pending' AND role IN ('user', 'teacher')
        RETURNING username
        """,
        (user_id,),
    )
    updated = await cursor.fetchone()
    if updated is None:
        raise HTTPException(status_code=409, detail="此帳號不存在或已處理，請回審核頁重新確認")
    await conn.commit()
    request.session["account_notice"] = "已核准帳號：" + updated["username"]
    return RedirectResponse("/admin/users", status_code=303)


async def account_has_records(conn, user_id: int):
    """依資料庫外鍵檢查使用紀錄，連 CASCADE / SET NULL 關聯也不會刪。"""
    cursor = await conn.execute(
        """
        SELECT n.nspname AS schema_name, t.relname AS table_name,
          ARRAY(
            SELECT a.attname
            FROM unnest(c.conkey) WITH ORDINALITY AS k(attnum, position)
            JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum
            ORDER BY k.position
          ) AS child_columns,
          ARRAY(
            SELECT a.attname
            FROM unnest(c.confkey) WITH ORDINALITY AS k(attnum, position)
            JOIN pg_attribute a ON a.attrelid = c.confrelid AND a.attnum = k.attnum
            ORDER BY k.position
          ) AS parent_columns
        FROM pg_constraint c
        JOIN pg_class t ON t.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE c.contype = 'f' AND c.confrelid = 'users'::regclass
        """
    )
    constraints = await cursor.fetchall()
    for constraint in constraints:
        conditions = [
            sql.SQL("linked.{} = target.{}").format(sql.Identifier(child), sql.Identifier(parent))
            for child, parent in zip(constraint["child_columns"], constraint["parent_columns"], strict=True)
        ]
        if not conditions:
            raise HTTPException(status_code=409, detail="無法確認帳號的資料關聯，已停止刪除")
        query = sql.SQL(
            "SELECT 1 FROM {}.{} AS linked JOIN users AS target ON {} WHERE target.id = %s LIMIT 1"
        ).format(
            sql.Identifier(constraint["schema_name"]),
            sql.Identifier(constraint["table_name"]),
            sql.SQL(" AND ").join(conditions),
        )
        related = await conn.execute(query, (user_id,))
        if await related.fetchone():
            return True
    return False


@router.get("/admin/users/{user_id}/delete")
async def delete_user_page(request: Request, user_id: int, conn=Depends(getDB)):
    user = await checked_admin(request, conn)
    cursor = await conn.execute(
        "SELECT id, username, role, status FROM users WHERE id = %s", (user_id,)
    )
    account = await cursor.fetchone()
    if account is None:
        raise HTTPException(status_code=404, detail="帳號不存在")
    if account["role"] == "admin" or account["id"] == user["id"]:
        raise HTTPException(status_code=403, detail="不能刪除管理員或目前登入的帳號")
    return templates.TemplateResponse(
        request,
        "auth/delete_user.html",
        {"user": user, "account": account, "csrf_token": csrf_token(request)},
    )


@router.post("/admin/users/{user_id}/delete")
async def delete_user(
    request: Request,
    user_id: int,
    token: str = Form(...),
    delete_reason: str = Form(..., min_length=1, max_length=300),
    conn=Depends(getDB),
):
    user = await checked_admin(request, conn)
    check_csrf(request, token)
    # 不再要求重新輸入帳號名稱，改成必填的刪除原因。
    # 後端也驗證，避免繞過前端 required / minlength。
    reason = " ".join(delete_reason.split())
    if len(reason) < 5:
        cursor = await conn.execute(
            "SELECT id, username, role, status FROM users WHERE id = %s", (user_id,)
        )
        target = await cursor.fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="帳號不存在")
        if target["role"] == "admin" or target["id"] == user["id"]:
            raise HTTPException(status_code=403, detail="不能刪除管理員或目前登入的帳號")
        return templates.TemplateResponse(
            request,
            "auth/delete_user.html",
            {
                "user": user,
                "account": target,
                "csrf_token": csrf_token(request),
                "error": "請填寫至少 5 個字的刪除原因。",
                "delete_reason": delete_reason,
            },
            status_code=400,
        )
    try:
        # 鎖住目標帳號後檢查紀錄，確認無關聯資料才刪除。
        async with conn.transaction():
            cursor = await conn.execute(
                "SELECT id, username, role, status FROM users WHERE id = %s FOR UPDATE", (user_id,)
            )
            account = await cursor.fetchone()
            if account is None:
                raise HTTPException(status_code=404, detail="帳號不存在或已刪除")
            if account["role"] == "admin" or account["id"] == user["id"]:
                raise HTTPException(status_code=403, detail="不能刪除管理員或目前登入的帳號")
            if await account_has_records(conn, user_id):
                raise HTTPException(status_code=409, detail="此帳號已有使用紀錄，不能刪除")
            await conn.execute("DELETE FROM users WHERE id = %s", (user_id,))
        await conn.commit()
    except ForeignKeyViolation:
        await conn.rollback()
        raise HTTPException(status_code=409, detail="此帳號仍有關聯資料，不能刪除")
    # 記下操作人、目標及原因；不需要為此新增資料表。
    # 日誌是否長期保留，取決於部署環境的日誌保存設定。
    logging.getLogger("se_final.account_audit").warning(
        "admin_id=%s deleted user_id=%s username=%r reason=%r",
        user["id"], account["id"], account["username"], reason,
    )
    request.session["account_notice"] = "已刪除帳號：" + account["username"] + "（原因：" + reason + "）"
    return RedirectResponse("/admin/users", status_code=303)
