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

# 平面圖只顯示主要區域（樓層標題＋平面圖），右側圖例、空間一覽與下方註記不顯示。
# 圖檔本身不裁切：教室座標仍是「整張圖」的百分比，網頁用外框把主要區域放大顯示。
MAP_CROP = {"left": 2.0, "top": 6.7, "right": 69.5, "bottom": 95.2}  # 單位：整張圖的 %
MAP_IMAGE_RATIO = (7680, 4320)  # 官方平面圖原始尺寸（寬, 高）


def _crop_style():
    width = MAP_CROP["right"] - MAP_CROP["left"]
    height = MAP_CROP["bottom"] - MAP_CROP["top"]
    img_w, img_h = MAP_IMAGE_RATIO
    return {
        # 外框的寬高比 = 主要區域的實際寬高比
        "ratio": f"{img_w * width / 100:.1f} / {img_h * height / 100:.1f}",
        # 整張圖相對外框的大小與位移
        "width": round(10000 / width, 4),
        "left": round(-MAP_CROP["left"] / width * 100, 4),
        "top": round(-MAP_CROP["top"] / height * 100, 4),
    }


MAP_CROP_STYLE = _crop_style()
for _floor_map in FLOOR_MAPS.values():
    _floor_map["crop"] = MAP_CROP_STYLE

# 各教室在平面圖上的範圍：(樓層, 左, 上, 寬, 高)，單位是圖片寬高的百分比。
# 對應目前的 static/floorplans 圖檔，換圖時要一起更新。
# 管理員在設定位置頁拖曳出的框（rooms.map_w / map_h）優先；都沒有時用預設大小的框。
ROOM_BOXES = {
    "管B11": (-1, 62.98, 27.48, 5.38, 16.55),
    "管B15": (-1, 62.98, 66.62, 5.38, 11.69),
    "管112": (1, 62.98, 46.69, 5.38, 7.69),
    "管113": (1, 62.98, 54.65, 5.38, 7.69),
    "管115": (1, 62.98, 62.64, 5.38, 7.69),
    "管203": (2, 53.70, 46.69, 4.43, 7.69),
    "管204": (2, 48.57, 46.69, 4.96, 7.69),
    "管206": (2, 48.57, 35.46, 4.96, 8.56),
    "管207": (2, 53.70, 35.46, 4.43, 8.56),
    "管210": (2, 62.98, 35.46, 5.38, 7.69),
    "管212": (2, 62.98, 46.69, 5.38, 7.69),
    "管213": (2, 62.98, 54.65, 5.38, 7.69),
    "管215": (2, 62.98, 62.64, 5.38, 15.65),
    "管217": (2, 62.98, 78.61, 5.38, 5.21),
    "管226": (2, 52.15, 84.12, 6.24, 10.09),
    "管228": (2, 45.81, 84.12, 6.17, 10.09),
    "管241": (2, 10.81, 84.12, 8.82, 10.09),
    "管255": (2, 3.41, 54.65, 5.79, 7.69),
    "管260": (2, 3.41, 23.24, 5.79, 15.65),
    "管268": (2, 13.95, 23.24, 13.27, 21.81),
    "管305": (3, 48.57, 46.69, 3.48, 7.69),
    "管312": (3, 62.98, 35.46, 5.38, 7.69),
    "管316": (3, 62.97, 54.63, 5.42, 2.78),
    "管320": (3, 62.98, 78.61, 5.38, 5.21),
    "管328": (3, 56.64, 84.12, 4.32, 10.09),
    "管329": (3, 52.15, 84.12, 4.32, 10.09),
    "管331": (3, 47.66, 84.12, 4.32, 10.09),
    "管350": (3, 3.41, 78.61, 5.79, 5.21),
    "管371": (3, 13.95, 23.24, 13.27, 21.81),
    "管427": (4, 56.64, 84.12, 4.32, 10.09),
    "管432": (4, 43.18, 84.12, 2.04, 10.09),
    "管443": (4, 10.81, 84.12, 4.32, 10.09),
    "管451": (4, 3.41, 78.61, 5.79, 5.21),
    "管457": (4, 3.41, 46.69, 5.79, 7.69),
}


def has_position(room):
    return (
        room["floor"] in FLOOR_MAPS
        and room["map_floor"] == room["floor"]
        and room["map_x"] is not None and room["map_y"] is not None
        and 0 <= room["map_x"] <= 100 and 0 <= room["map_y"] <= 100
    )


# 沒有自訂框的新教室，用一般教室的大小，讓每間教室在平面圖上看起來一致
DEFAULT_BOX_W = 5.38
DEFAULT_BOX_H = 7.69


def box_around(x, y, width, height):
    """以 (x, y) 為中心的框，超出平面圖時往內收。"""
    left = min(max(x - width / 2, 0), 100 - width)
    top = min(max(y - height / 2, 0), 100 - height)
    return {"left": round(left, 2), "top": round(top, 2), "width": round(width, 2), "height": round(height, 2)}


def room_box(room):
    """回傳已標記教室的範圍框：自訂框 → 內建框 → 預設大小的框。"""
    if room.get("map_w") and room.get("map_h"):
        return box_around(room["map_x"], room["map_y"], room["map_w"], room["map_h"])
    box = ROOM_BOXES.get(room["code"])
    if box is not None and box[0] == room["floor"]:
        _, left, top, width, height = box
        # 標記還在內建框裡才用內建框；被管理員移走就改用新位置的預設框
        if left <= room["map_x"] <= left + width and top <= room["map_y"] <= top + height:
            return {"left": left, "top": top, "width": width, "height": height}
    return box_around(room["map_x"], room["map_y"], DEFAULT_BOX_W, DEFAULT_BOX_H)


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
        SELECT id, code, name, floor, capacity, map_x, map_y, map_floor, map_w, map_h,
               photo_type IS NOT NULL AS has_photo, photo_version
        FROM rooms WHERE floor = %s ORDER BY code
        """,
        (floor,),
    )
    rooms = [dict(room) for room in await cursor.fetchall()]
    placed = [room for room in rooms if has_position(room)]
    unplaced = [room for room in rooms if not has_position(room)]
    boxes = {room["id"]: box for room in placed if (box := room_box(room))}

    # 本層教室卡片也顯示即時狀態（跟空間查詢頁同一套算法；在函式內匯入避免循環匯入）
    from datetime import datetime
    from routes.space import fetch_occupancy, today_status
    now = datetime.now()
    occupancy = await fetch_occupancy(conn, now.date(), now.date())
    for room in rooms:
        room["today"] = today_status([s for s in occupancy if s["room_id"] == room["id"]], now)
        room["on_map"] = has_position(room)
    return templates.TemplateResponse(
        request, "space/map.html",
        {
            "user": get_current_user(request), "floor": floor,
            "floor_maps": FLOOR_MAPS, "map": FLOOR_MAPS[floor],
            "rooms": rooms, "placed": placed, "unplaced": unplaced, "boxes": boxes,
            "selected_room": selected_room, "map_source": MAP_SOURCE,
        },
    )


@router.get("/admin/rooms/{room_id}/position")
async def position_page(request: Request, room_id: int, conn=Depends(getDB)):
    user = require_login(request, roles=("admin",))
    cursor = await conn.execute(
        """
        SELECT id, code, name, floor, map_x, map_y, map_floor, map_w, map_h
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
            "box": room_box(room) if has_position(room) else None,
            "default_box": {"width": DEFAULT_BOX_W, "height": DEFAULT_BOX_H},
            "csrf_token": csrf_token(request),
        },
    )


class PositionData(BaseModel):
    floor: Literal[-1, 1, 2, 3, 4, 5]
    x: float = Field(ge=0, le=100, allow_inf_nan=False)
    y: float = Field(ge=0, le=100, allow_inf_nan=False)
    # 框的寬高（%）；沒給就用預設大小
    w: float | None = Field(default=None, ge=0.5, le=50, allow_inf_nan=False)
    h: float | None = Field(default=None, ge=0.5, le=50, allow_inf_nan=False)
    token: str = Field(min_length=1, max_length=200)


@router.post("/admin/rooms/{room_id}/position")
async def save_position(request: Request, room_id: int, data: PositionData, conn=Depends(getDB)):
    require_login(request, roles=("admin",))
    check_csrf(request, data.token)
    cursor = await conn.execute(
        """
        UPDATE rooms SET map_x = %s, map_y = %s, map_floor = %s, map_w = %s, map_h = %s
        WHERE id = %s AND floor = %s RETURNING id
        """, (data.x, data.y, data.floor, data.w, data.h, room_id, data.floor),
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
        "UPDATE rooms SET map_x = NULL, map_y = NULL, map_floor = NULL, map_w = NULL, map_h = NULL WHERE id = %s RETURNING id",
        (room_id,),
    )
    if await cursor.fetchone() is None:
        raise HTTPException(status_code=404, detail="找不到這間教室")
    await conn.commit()
    return {"message": "已清除位置，教室基本資料仍保留"}
