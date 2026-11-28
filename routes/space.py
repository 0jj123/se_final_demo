from pydantic import BaseModel, Field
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

# 新增教室時接受的資料格式
class RoomCreate(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=100)
    floor: int
    capacity: int = Field(ge=0)
    description: str = Field(default="", max_length=5000)


# 顯示新增表單
@router.get("/admin/new")
async def new_room_page(request: Request):
    user = require_login(request, roles=("admin",))

    return templates.TemplateResponse(
        request,
        "space/new.html",
        {"user": user},
    )


# 接收表單資料並存入 PostgreSQL
@router.post("/admin/new", status_code=201)
async def create_room(
    request: Request,
    data: RoomCreate,
    conn=Depends(getDB),
):
    require_login(request, roles=("admin",))

    code = data.code.strip()
    name = data.name.strip()

    if not code or not name:
        raise HTTPException(
            status_code=400,
            detail="教室編號與名稱不能只填空白",
        )

    # 編號重複時不新增，避免覆蓋原本資料
    cursor = await conn.execute(
        """
        INSERT INTO rooms
            (code, name, floor, capacity, description)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (code) DO NOTHING
        RETURNING id
        """,
        (
            code,
            name,
            data.floor,
            data.capacity,
            data.description.strip(),
        ),
    )

    room = await cursor.fetchone()

    if room is None:
        raise HTTPException(
            status_code=409,
            detail="這個教室編號已存在，請使用其他編號",
        )

    await conn.commit()

    return {"id": room["id"], "message": "教室新增成功"}