"""管院官方樓層圖、公開教室標記，以及管理員位置設定。"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from db import getDB
from routes.auth import get_current_user, require_login, csrf_token, check_csrf

router = APIRouter()
templates = Jinja2Templates(directory="templates")
MAP_SOURCE = "https://cm.ncnu.edu.tw/p/406-1066-39100,r1554.php?Lang=zh-tw"
FLOOR_MAPS = {
    -1: {"label": "B1 地下一樓", "image": "/static/floorplans/cm-b1.png"},
    1: {"label": "1F 一樓", "image": "/static/floorplans/cm-1f.png"},
    2: {"label": "2F 二樓", "image": "/static/floorplans/cm-2f.png"},
    3: {"label": "3F 三樓", "image": "/static/floorplans/cm-3f.png"},
    4: {"label": "4F 四樓", "image": "/static/floorplans/cm-4f.png"},
    5: {"label": "5F 五樓", "image": "/static/floorplans/cm-5f.png"},
}


def has_position(room):
    return (
        room["floor"] in FLOOR_MAPS
        and room["map_floor"] == room["floor"]
        and room["map_x"] is not None and room["map_y"] is not None
        and 0 <= room["map_x"] <= 100 and 0 <= room["map_y"] <= 100
    )


@router.get("/map")
async def public_map(
    request: Request,
    floor: int = 1,
    selected_room: int | None = Query(default=None, alias="room"),
    conn=Depends(getDB),
):
    if floor not in FLOOR_MAPS:
        raise HTTPException(status_code=404, detail="此樓層尚未提供平面圖")
    cursor = await conn.execute(
        """
        SELECT id, code, name, floor, capacity, map_x, map_y, map_floor
        FROM rooms WHERE floor = %s ORDER BY code
        """,
        (floor,),
    )
    rooms = await cursor.fetchall()
    placed = [room for room in rooms if has_position(room)]
    unplaced = [room for room in rooms if not has_position(room)]
    return templates.TemplateResponse(
        request, "space/map.html",
        {
            "user": get_current_user(request), "floor": floor,
            "floor_maps": FLOOR_MAPS, "map": FLOOR_MAPS[floor],
            "rooms": rooms, "placed": placed, "unplaced": unplaced,
            "selected_room": selected_room, "map_source": MAP_SOURCE,
        },
    )


@router.get("/admin/rooms/{room_id}/position")
async def position_page(request: Request, room_id: int, conn=Depends(getDB)):
    user = require_login(request, roles=("admin",))
    cursor = await conn.execute(
        """
        SELECT id, code, name, floor, map_x, map_y, map_floor
        FROM rooms WHERE id = %s
        """, (room_id,),
    )
    room = await cursor.fetchone()
    if room is None:
        raise HTTPException(status_code=404, detail="找不到這間教室")
    return templates.TemplateResponse(
        request, "space/position.html",
        {
            "user": user, "room": room, "map": FLOOR_MAPS.get(room["floor"]),
            "has_position": has_position(room), "map_source": MAP_SOURCE,
            "csrf_token": csrf_token(request),
        },
    )


class PositionData(BaseModel):
    floor: Literal[-1, 1, 2, 3, 4, 5]
    x: float = Field(ge=0, le=100, allow_inf_nan=False)
    y: float = Field(ge=0, le=100, allow_inf_nan=False)
    token: str = Field(min_length=1, max_length=200)


@router.post("/admin/rooms/{room_id}/position")
async def save_position(request: Request, room_id: int, data: PositionData, conn=Depends(getDB)):
    require_login(request, roles=("admin",))
    check_csrf(request, data.token)
    cursor = await conn.execute(
        """
        UPDATE rooms SET map_x = %s, map_y = %s, map_floor = %s
        WHERE id = %s AND floor = %s RETURNING id
        """, (data.x, data.y, data.floor, room_id, data.floor),
    )
    updated = await cursor.fetchone()
    if updated is None:
        raise HTTPException(status_code=409, detail="教室不存在或樓層已變更，請重新開啟設定頁")
    await conn.commit()
    return {"id": updated["id"], "message": "教室位置已儲存"}


class ClearPositionData(BaseModel):
    token: str = Field(min_length=1, max_length=200)


@router.post("/admin/rooms/{room_id}/position/clear")
async def clear_position(request: Request, room_id: int, data: ClearPositionData, conn=Depends(getDB)):
    require_login(request, roles=("admin",))
    check_csrf(request, data.token)
    cursor = await conn.execute(
        "UPDATE rooms SET map_x = NULL, map_y = NULL, map_floor = NULL WHERE id = %s RETURNING id",
        (room_id,),
    )
    if await cursor.fetchone() is None:
        raise HTTPException(status_code=404, detail="找不到這間教室")
    await conn.commit()
    return {"message": "已清除位置，教室基本資料仍保留"}
