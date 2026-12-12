# errors.py（共用）：統一處理錯誤畫面
# 瀏覽器直接開的頁面：沒登入 → 導向登入頁；其他錯誤 → 顯示友善的錯誤頁。
# 前端程式（fetch）呼叫的 API：維持原本的 JSON 格式，現有的錯誤提示不受影響。
from urllib.parse import quote, urlsplit

from fastapi import FastAPI, Request
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

templates = Jinja2Templates(directory="templates")

TITLES = {
    400: "資料有誤",
    401: "請先登入",
    403: "權限不足",
    404: "找不到頁面",
    409: "無法完成操作",
    422: "資料格式不正確",
}


def wants_html(request: Request) -> bool:
    """瀏覽器開頁面或送出一般表單時，Accept 會包含 text/html；fetch 呼叫不會。"""
    return "text/html" in request.headers.get("accept", "")


def back_path(request: Request) -> str:
    """登入後要回去的頁面：GET 回到同一頁；表單送出則回到送出前的頁面。"""
    if request.method == "GET":
        path = request.url.path
        return path + ("?" + request.url.query if request.url.query else "")
    referer = urlsplit(request.headers.get("referer", ""))
    if referer.netloc == request.url.netloc and referer.path.startswith("/"):
        return referer.path + ("?" + referer.query if referer.query else "")
    return "/"


def error_page(request: Request, status_code: int, message: str, title: str = ""):
    return templates.TemplateResponse(
        request,
        "error.html",
        {
            "status_code": status_code,
            "title": title or TITLES.get(status_code, "發生錯誤"),
            "message": message,
        },
        status_code=status_code,
    )


def register_error_pages(app: FastAPI):
    @app.exception_handler(StarletteHTTPException)
    async def friendly_http_error(request: Request, exc: StarletteHTTPException):
        if not wants_html(request):
            return await http_exception_handler(request, exc)
        if exc.status_code == 401:
            return RedirectResponse("/login?next=" + quote(back_path(request), safe=""), status_code=303)
        message = exc.detail if isinstance(exc.detail, str) else ""
        title = ""
        if exc.status_code == 404:
            if message in ("", "Not Found"):
                message = "這個網址不存在，可能已被移除或輸入錯誤。"
            else:
                title = "找不到資料"   # 網址正確，但要找的預約、課程、教室不存在
        if exc.status_code == 403 and message in ("", "權限不足", "Forbidden"):
            message = "你的帳號沒有使用這個頁面的權限；如果需要，請聯絡管理員。"
        return error_page(request, exc.status_code, message or "請回上一頁再試一次。", title)

    @app.exception_handler(RequestValidationError)
    async def friendly_validation_error(request: Request, exc: RequestValidationError):
        if not wants_html(request):
            return await request_validation_exception_handler(request, exc)
        return error_page(request, 422, "送出的資料不完整或格式不正確，請回上一頁檢查後再試一次。")
