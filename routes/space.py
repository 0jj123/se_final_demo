from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.templating import Jinja2Templates

from db import getDB
from routes.auth import get_current_user, require_login

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/")
async def index(
    request: Request,
    q: str = "",
    conn=Depends(getDB),
):
    # q 是使用者輸入的搜尋文字
    q = q.strip()

    if q:
        # 使用參數傳入搜尋條件，避免直接拼接 SQL
        keyword = f"%{q}%"

        cursor = await conn.execute(
            """
            SELECT id, code, name, floor, capacity, description
            FROM rooms
            WHERE code ILIKE %s OR name ILIKE %s
            ORDER BY code
            """,
            (keyword, keyword),
        )
    else:
        # 沒有搜尋文字時，列出所有教室
        cursor = await conn.execute(
            """
            SELECT id, code, name, floor, capacity, description
            FROM rooms
            ORDER BY code
            """
        )

    rooms = await cursor.fetchall()

    return templates.TemplateResponse(
        request,
        "space/index.html",
        {
            "user": get_current_user(request),
            "rooms": rooms,
            "q": q,
        },
    )



@router.get("/{room_id}")
async def detail(
    request: Request,
    room_id: int,
    conn=Depends(getDB),
):
    cursor = await conn.execute(
        """
        SELECT id, code, name, floor, capacity,
               description, pano_url
        FROM rooms
        WHERE id = %s
        """,
        (room_id,),
    )

    room = await cursor.fetchone()

    if room is None:
        raise HTTPException(
            status_code=404,
            detail="找不到這間教室",
        )

    return templates.TemplateResponse(
        request,
        "space/detail.html",
        {
            "user": get_current_user(request),
            "room": room,
        },
    )

@router.get("/admin/rooms")
async def admin_rooms(
    request: Request,
    conn=Depends(getDB),
):
    # 後端檢查：只有管理員可以使用
    user = require_login(request, roles=("admin",))

    cursor = await conn.execute(
        """
        SELECT id, code, name, floor, capacity
        FROM rooms
        ORDER BY code
        """
    )
    rooms = await cursor.fetchall()

    return templates.TemplateResponse(
        request,
        "space/admin.html",
        {
            "user": user,
            "rooms": rooms,
        },
    )