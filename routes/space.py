import re
from pathlib import Path
from pydantic import BaseModel, Field
from fastapi import APIRouter, Request, Depends, HTTPException, Form, UploadFile, File
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from psycopg import sql
from psycopg.errors import UniqueViolation, ForeignKeyViolation
from urllib.parse import urlsplit, quote
from datetime import date, datetime, timedelta

from db import getDB
from routes.auth import get_current_user, require_login, csrf_token, check_csrf
from routes.space_map import router as map_router, has_position, room_box, FLOOR_MAPS

router = APIRouter()
templates = Jinja2Templates(directory="templates")
# 固定的 /map 路由需先註冊，避免被 /{room_id} 當成教室編號。
router.include_router(map_router)

WEEKDAY_NAMES = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]


def booking_url(user, room_id: int, week: date | None = None) -> str:
    """預約這間教室的網址；訪客先登入，登入後直接回到該教室的預約頁。"""
    target = f"/booking/?room_id={room_id}"
    if week:
        target += f"&week_date={week.isoformat()}"
    if user:
        return target
    return "/login?next=" + quote(target, safe="")


CAPACITY_OPTIONS = [30, 50, 80, 100]
AVAILABILITY_OPTIONS = {"now": "現在有空", "today": "今天整天有空"}


async def fetch_occupancy(conn, start: date, end: date, room_id: int | None = None):
    """讀取教室在 start～end 之間已被佔用的時段（只讀）。

    來源有兩個：模組二的預約（待審核、已核准都算佔用）與模組三的排課。
    回傳依日期、開始時間排序的清單，每筆含 room_id、day、start_time、end_time、
    kind（approved／pending／course）與 label（課程名稱，預約則為 None）。
    """
    params = {"start": start, "end": end, "room_id": room_id}
    cursor = await conn.execute(
        """
        SELECT room_id, booking_date AS day, start_time, end_time,
               status AS kind, NULL::text AS label
        FROM bookings
        WHERE booking_date BETWEEN %(start)s AND %(end)s
          AND status IN ('pending', 'approved')
          AND (%(room_id)s::int IS NULL OR room_id = %(room_id)s::int)
        UNION ALL
        SELECT s.room_id, s.schedule_date, s.start_time, s.end_time,
               'course', c.name
        FROM course_schedules s
        JOIN courses c ON c.id = s.course_id
        WHERE s.schedule_date BETWEEN %(start)s AND %(end)s
          AND (%(room_id)s::int IS NULL OR s.room_id = %(room_id)s::int)
        ORDER BY day, start_time
        """,
        params,
    )
    return await cursor.fetchall()


def today_status(slots, now: datetime):
    """依今天的佔用時段，算出教室現在是否有空、使用到幾點。"""
    current = now.time()
    busy = [s for s in slots if s["start_time"] <= current < s["end_time"]]
    upcoming = [s for s in slots if s["start_time"] > current]
    return {
        "slots": slots,
        "busy_now": busy[0] if busy else None,
        "free_today": not slots,
        "next_busy": upcoming[0] if upcoming else None,
    }


EQUIPMENT_SPLIT = re.compile(r"[、,，;；\n]+")


def parse_equipment(text: str) -> list[str]:
    """把「投影機、白板」這類文字拆成設備清單，去掉空白與重複。"""
    items = []
    for part in EQUIPMENT_SPLIT.split(text or ""):
        part = part.strip()
        if part and part not in items:
            items.append(part[:30])
    if len(items) > 30:
        raise HTTPException(status_code=400, detail="設備最多 30 項")
    return items


# 教室管理頁的「待處理」項目
TODO_LABELS = {"map": "未標記平面圖", "photo": "沒有照片", "equipment": "沒有設備"}
ROOM_PHOTOS_JS = Path(__file__).resolve().parent.parent / "static" / "js" / "room-photos.js"


def default_photo_codes() -> set[str]:
    """room-photos.js 裡有預設照片的教室編號（沒有上傳照片時用這些）。"""
    try:
        text = ROOM_PHOTOS_JS.read_text(encoding="utf-8")
    except OSError:
        return set()
    return set(re.findall(r"['\"]([^'\"]+)['\"]\s*:\s*\{", text))


# 上傳照片：只接受常見圖片格式，依檔案開頭判斷真正格式，不相信副檔名
MAX_PHOTO_BYTES = 5 * 1024 * 1024
PHOTO_SIGNATURES = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"GIF87a": "image/gif",
    b"GIF89a": "image/gif",
}


def detect_photo_type(data: bytes) -> str | None:
    for signature, mime in PHOTO_SIGNATURES.items():
        if data.startswith(signature):
            return mime
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def photo_url(room) -> str:
    """有上傳照片時回傳照片網址；版本號讓換照片後瀏覽器不會顯示舊圖。"""
    if room.get("has_photo"):
        return f"/space/{room['id']}/photo?v={room.get('photo_version') or 0}"
    return ""


def add_links(room, user):
    """替教室加上清單與詳細頁共用的按鈕網址。"""
    room = dict(room)
    room["map_url"] = (
        f"/space/map?floor={room['floor']}&room={room['id']}"
        if room.get("floor") in FLOOR_MAPS else None
    )
    room["on_map"] = has_position(room) if "map_x" in room else False
    room["booking_url"] = booking_url(user, room["id"])
    room["photo_url"] = photo_url(room)
    return room


@router.get("/")
async def index(
    request: Request,
    q: str = "",
    avail: str = "",
    min_cap: str = "",
    floor: str = "",
    conn=Depends(getDB),
):
    # q 是使用者輸入的搜尋文字（教室編號、名稱、說明、設備）；avail、min_cap 是可用時間與容量篩選
    q = q.strip()
    avail = avail if avail in AVAILABILITY_OPTIONS else ""
    min_capacity = int(min_cap) if min_cap.isdigit() else None
    floor_value = int(floor) if floor.lstrip("-").isdigit() else None

    if q:
        # 使用參數傳入搜尋條件，避免直接拼接 SQL
        keyword = f"%{q}%"

        cursor = await conn.execute(
            """
            SELECT id, code, name, floor, capacity, description,
                   map_x, map_y, map_floor, equipment,
                   photo_type IS NOT NULL AS has_photo, photo_version
            FROM rooms
            WHERE code ILIKE %s OR name ILIKE %s OR description ILIKE %s
               OR EXISTS (SELECT 1 FROM unnest(equipment) AS e WHERE e ILIKE %s)
            ORDER BY code
            """,
            (keyword, keyword, keyword, keyword),
        )
    else:
        # 沒有搜尋文字時，列出所有教室
        cursor = await conn.execute(
            """
            SELECT id, code, name, floor, capacity, description,
                   map_x, map_y, map_floor, equipment,
                   photo_type IS NOT NULL AS has_photo, photo_version
            FROM rooms
            ORDER BY code
            """
        )

    user = get_current_user(request)
    rooms = [add_links(room, user) for room in await cursor.fetchall()]

    # 今天各教室的佔用狀況（預約＋排課），用來顯示狀態標籤與篩選
    now = datetime.now()
    occupancy = await fetch_occupancy(conn, now.date(), now.date())
    for room in rooms:
        room["today"] = today_status(
            [s for s in occupancy if s["room_id"] == room["id"]], now
        )

    # 樓層按鈕只列出目前搜尋結果裡有的樓層
    floor_options = sorted({r["floor"] for r in rooms if r["floor"] is not None})
    if floor_value is not None:
        rooms = [r for r in rooms if r["floor"] == floor_value]
    if min_capacity:
        rooms = [r for r in rooms if (r["capacity"] or 0) >= min_capacity]
    if avail == "now":
        rooms = [r for r in rooms if not r["today"]["busy_now"]]
    elif avail == "today":
        rooms = [r for r in rooms if r["today"]["free_today"]]

    return templates.TemplateResponse(
        request,
        "space/index.html",
        {
            "user": user,
            "rooms": rooms,
            "q": q,
            "avail": avail,
            "min_cap": min_capacity,
            "floor": floor_value,
            "floor_options": floor_options,
            "capacity_options": CAPACITY_OPTIONS,
            "availability_options": AVAILABILITY_OPTIONS,
            "now": now,
            "filtered": bool(q or avail or min_capacity or floor_value is not None),
        },
    )



@router.get("/{room_id}")
async def detail(
    request: Request,
    room_id: int,
    week: date | None = None,
    conn=Depends(getDB),
):
    cursor = await conn.execute(
        """
        SELECT id, code, name, floor, capacity,
               description, pano_url, map_x, map_y, map_floor, map_w, map_h, equipment,
               photo_type IS NOT NULL AS has_photo, photo_version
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

    user = get_current_user(request)
    room = add_links(room, user)

    # 本週佔用狀況：讀取模組二的預約與模組三的排課（只讀）
    monday = (week or date.today())
    monday = monday - timedelta(days=monday.weekday())
    sunday = monday + timedelta(days=6)
    bookings = await fetch_occupancy(conn, monday, sunday, room_id)
    week_days = []
    for i in range(7):
        day = monday + timedelta(days=i)
        week_days.append({
            "date": day,
            "weekday": WEEKDAY_NAMES[i],
            "is_today": day == date.today(),
            "is_past": day < date.today(),
            "slots": [b for b in bookings if b["day"] == day],
            # 點這一天就帶著教室和日期到預約頁（訪客會先登入）
            "booking_url": booking_url(user, room["id"], day),
        })

    return templates.TemplateResponse(
        request,
        "space/detail.html",
        {
            "user": user,
            "room": room,
            "week_days": week_days,
            "monday": monday,
            "sunday": sunday,
            "prev_week": (monday - timedelta(days=7)).isoformat(),
            "next_week": (monday + timedelta(days=7)).isoformat(),
            "is_this_week": monday <= date.today() <= sunday,
            "week_booking_url": booking_url(user, room["id"], monday),
            # 詳細頁直接顯示這間教室在平面圖上的位置
            "location": (
                {"map": FLOOR_MAPS[room["floor"]], "box": room_box(room)}
                if room["on_map"] else None
            ),
        },
    )


@router.get("/admin/rooms")
async def admin_rooms(
    request: Request,
    q: str = "",
    floor: str = "",
    todo: str = "",
    status: str = "",
    conn=Depends(getDB),
):
    # 後端檢查：只有管理員可以使用
    user = require_login(request, roles=("admin",))

    # q：搜尋教室編號、名稱、說明、設備；floor：只看某一層（-1 代表 B1）
    q = q.strip()
    floor_value = int(floor) if floor.lstrip("-").isdigit() else None

    cursor = await conn.execute(
        """
        SELECT id, code, name, floor, capacity, map_x, map_y, map_floor, equipment,
               photo_type IS NOT NULL AS has_photo, photo_version
        FROM rooms
        WHERE (%(q)s = '' OR code ILIKE %(kw)s OR name ILIKE %(kw)s OR description ILIKE %(kw)s
               OR EXISTS (SELECT 1 FROM unnest(equipment) AS e WHERE e ILIKE %(kw)s))
        ORDER BY floor NULLS LAST, code
        """,
        {"q": q, "kw": f"%{q}%"},
    )
    default_photos = default_photo_codes()
    rooms = []
    for row in await cursor.fetchall():
        room = add_links(row, user)
        # 每間教室還缺什麼：平面圖位置、照片（上傳的或 room-photos.js 的）、設備
        room["missing"] = {
            "map": not room["on_map"],
            "photo": not room["photo_url"] and room["code"] not in default_photos,
            "equipment": not room["equipment"],
        }
        rooms.append(room)

    # 即時借用狀況：跟空間查詢頁同一套算法（今天的排課＋待審核／已核准預約）
    now = datetime.now()
    occupancy = await fetch_occupancy(conn, now.date(), now.date())
    cursor = await conn.execute(
        """
        SELECT room_id, COUNT(*) AS n FROM bookings
        WHERE status = 'pending' AND booking_date >= %s
        GROUP BY room_id
        """,
        (now.date(),),
    )
    pending = {row["room_id"]: row["n"] for row in await cursor.fetchall()}
    for room in rooms:
        room["today"] = today_status([s for s in occupancy if s["room_id"] == room["id"]], now)
        room["pending"] = pending.get(room["id"], 0)

    # 樓層按鈕只列出目前搜尋結果裡有的樓層
    floor_options = sorted({r["floor"] for r in rooms if r["floor"] is not None})
    if floor_value is not None:
        rooms = [r for r in rooms if r["floor"] == floor_value]

    # 上方統計都依目前的搜尋與樓層計算；點了只顯示那些教室
    status_counts = {
        "free": sum(1 for r in rooms if not r["today"]["busy_now"]),
        "busy": sum(1 for r in rooms if r["today"]["busy_now"]),
        "pending": sum(r["pending"] for r in rooms),
    }
    todo = todo if todo in TODO_LABELS else ""
    todo_counts = {key: sum(r["missing"][key] for r in rooms) for key in TODO_LABELS}
    status = status if status in ("free", "busy", "pending") else ""
    if status == "free":
        rooms = [r for r in rooms if not r["today"]["busy_now"]]
    elif status == "busy":
        rooms = [r for r in rooms if r["today"]["busy_now"]]
    elif status == "pending":
        rooms = [r for r in rooms if r["pending"]]
    if todo:
        rooms = [r for r in rooms if r["missing"][todo]]

    return templates.TemplateResponse(
        request,
        "space/admin.html",
        {
            "user": user,
            "rooms": rooms,
            "q": q,
            "floor": floor_value,
            "floor_options": floor_options,
            "todo": todo,
            "todo_counts": todo_counts,
            "status": status,
            "status_counts": status_counts,
            "now": now,
            "todo_labels": TODO_LABELS,
            "notice": request.session.pop("room_notice", None),
        },
    )


# 新增教室時接受的資料格式
class RoomCreate(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=100)
    floor: int
    capacity: int = Field(ge=0)
    description: str = Field(default="", max_length=5000)
    equipment: str = Field(default="", max_length=2000)


# 顯示新增表單
@router.get("/admin/new")
async def new_room_page(request: Request):
    user = require_login(request, roles=("admin",))

    return templates.TemplateResponse(
        request,
        "space/new.html",
        {"user": user, "csrf_token": csrf_token(request)},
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
            (code, name, floor, capacity, description, equipment)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (code) DO NOTHING
        RETURNING id
        """,
        (
            code,
            name,
            data.floor,
            data.capacity,
            data.description.strip(),
            parse_equipment(data.equipment),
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


# 修改時保留資料庫的 id，供借用與排課模組繼續引用同一間教室。
class RoomUpdate(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=100)
    floor: int | None = Field(default=None, ge=-2147483648, le=2147483647, strict=True)
    capacity: int | None = Field(default=None, ge=0, le=2147483647, strict=True)
    description: str = Field(default="", max_length=5000)
    equipment: str = Field(default="", max_length=2000)
    pano_url: str = Field(default="", max_length=255)
    token: str = Field(min_length=1, max_length=200)


# 顯示管理員上傳的教室照片
@router.get("/{room_id}/photo")
async def room_photo(room_id: int, conn=Depends(getDB)):
    cursor = await conn.execute(
        "SELECT photo, photo_type FROM rooms WHERE id = %s AND photo IS NOT NULL",
        (room_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="這間教室沒有上傳照片")
    return Response(
        content=bytes(row["photo"]),
        media_type=row["photo_type"],
        headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )


# 管理員上傳或更換教室照片
@router.post("/admin/rooms/{room_id}/photo")
async def upload_room_photo(
    request: Request,
    room_id: int,
    token: str = Form(...),
    file: UploadFile = File(...),
    conn=Depends(getDB),
):
    require_login(request, roles=("admin",))
    check_csrf(request, token)
    data = await file.read(MAX_PHOTO_BYTES + 1)
    if not data:
        raise HTTPException(status_code=400, detail="請選擇照片檔案")
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=400, detail="照片不能超過 5 MB")
    mime = detect_photo_type(data)
    if mime is None:
        raise HTTPException(status_code=400, detail="只接受 JPG、PNG、WebP、GIF 圖片")
    cursor = await conn.execute(
        """
        UPDATE rooms
        SET photo = %s, photo_type = %s, photo_version = photo_version + 1
        WHERE id = %s
        RETURNING id, photo_version
        """,
        (data, mime, room_id),
    )
    row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="教室不存在或已被刪除")
    await conn.commit()
    return {
        "message": "照片已上傳",
        "photo_url": f"/space/{row['id']}/photo?v={row['photo_version']}",
    }


# 管理員移除上傳的照片（之後改回顯示 room-photos.js 的預設照片）
@router.post("/admin/rooms/{room_id}/photo/delete")
async def delete_room_photo(
    request: Request,
    room_id: int,
    token: str = Form(...),
    conn=Depends(getDB),
):
    require_login(request, roles=("admin",))
    check_csrf(request, token)
    cursor = await conn.execute(
        """
        UPDATE rooms
        SET photo = NULL, photo_type = NULL, photo_version = photo_version + 1
        WHERE id = %s
        RETURNING id
        """,
        (room_id,),
    )
    if await cursor.fetchone() is None:
        raise HTTPException(status_code=404, detail="教室不存在或已被刪除")
    await conn.commit()
    return {"message": "已移除上傳的照片"}


@router.get("/admin/rooms/{room_id}/edit")
async def edit_room_page(request: Request, room_id: int, conn=Depends(getDB)):
    user = require_login(request, roles=("admin",))
    cursor = await conn.execute(
        """
        SELECT id, code, name, floor, capacity, description, pano_url, equipment,
               photo_type IS NOT NULL AS has_photo, photo_version
        FROM rooms WHERE id = %s
        """,
        (room_id,),
    )
    room = await cursor.fetchone()
    if room is None:
        raise HTTPException(status_code=404, detail="找不到這間教室")
    return templates.TemplateResponse(
        request,
        "space/edit.html",
        {"user": user, "room": room, "photo_url": photo_url(room), "csrf_token": csrf_token(request)},
    )


@router.post("/admin/rooms/{room_id}/edit")
async def update_room(
    request: Request,
    room_id: int,
    data: RoomUpdate,
    conn=Depends(getDB),
):
    require_login(request, roles=("admin",))
    check_csrf(request, data.token)
    code = data.code.strip()
    name = data.name.strip()
    pano_url = data.pano_url.strip()
    if not code or not name:
        raise HTTPException(status_code=400, detail="教室編號與名稱不能只填空白")
    if pano_url:
        try:
            parsed = urlsplit(pano_url)
            valid_url = (
                pano_url.startswith("/static/")
                or (parsed.scheme in ("http", "https") and bool(parsed.hostname))
            )
        except ValueError:
            valid_url = False
        if not valid_url or "\\" in pano_url or any(ord(char) < 32 for char in pano_url):
            raise HTTPException(status_code=400, detail="全景圖片請使用 http(s) 網址或 /static/ 開頭的圖片路徑")

    try:
        async with conn.transaction():
            cursor = await conn.execute(
                """
                UPDATE rooms
                SET code = %s, name = %s, floor = %s, capacity = %s,
                    description = %s, equipment = %s, pano_url = %s
                WHERE id = %s
                RETURNING id
                """,
                (code, name, data.floor, data.capacity, data.description.strip(),
                 parse_equipment(data.equipment), pano_url or None, room_id),
            )
            updated = await cursor.fetchone()
            if updated is None:
                raise HTTPException(status_code=404, detail="教室不存在或已被刪除")
        await conn.commit()
    except UniqueViolation:
        await conn.rollback()
        raise HTTPException(status_code=409, detail="這個教室編號已存在，請使用其他編號")

    return {"id": updated["id"], "message": "教室修改成功"}


async def room_has_records(conn, room_id: int):
    """檢查指向 rooms 的外鍵紀錄，包括會連帶刪除的關聯。"""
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
        WHERE c.contype = 'f' AND c.confrelid = 'rooms'::regclass
        """
    )
    constraints = await cursor.fetchall()
    for constraint in constraints:
        conditions = [
            sql.SQL("linked.{} = target.{}").format(sql.Identifier(child), sql.Identifier(parent))
            for child, parent in zip(constraint["child_columns"], constraint["parent_columns"], strict=True)
        ]
        if not conditions:
            raise HTTPException(status_code=409, detail="無法確認教室的資料關聯，已停止刪除")
        query = sql.SQL(
            "SELECT 1 FROM {}.{} AS linked JOIN rooms AS target ON {} WHERE target.id = %s LIMIT 1"
        ).format(
            sql.Identifier(constraint["schema_name"]),
            sql.Identifier(constraint["table_name"]),
            sql.SQL(" AND ").join(conditions),
        )
        related = await conn.execute(query, (room_id,))
        if await related.fetchone():
            return True
    return False


def room_delete_response(request: Request, room, error="", status_code=200):
    return templates.TemplateResponse(
        request,
        "space/delete.html",
        {
            "user": get_current_user(request),
            "room": room,
            "csrf_token": csrf_token(request),
            "error": error,
        },
        status_code=status_code,
    )


@router.get("/admin/rooms/{room_id}/delete")
async def delete_room_page(request: Request, room_id: int, conn=Depends(getDB)):
    require_login(request, roles=("admin",))
    cursor = await conn.execute(
        "SELECT id, code, name FROM rooms WHERE id = %s", (room_id,)
    )
    room = await cursor.fetchone()
    if room is None:
        raise HTTPException(status_code=404, detail="找不到這間教室")
    return room_delete_response(request, room)


@router.post("/admin/rooms/{room_id}/delete")
async def delete_room(
    request: Request,
    room_id: int,
    token: str = Form(...),
    confirm_code: str = Form(..., min_length=1, max_length=20),
    conn=Depends(getDB),
):
    require_login(request, roles=("admin",))
    check_csrf(request, token)
    try:
        async with conn.transaction():
            cursor = await conn.execute(
                "SELECT id, code, name FROM rooms WHERE id = %s FOR UPDATE", (room_id,)
            )
            room = await cursor.fetchone()
            if room is None:
                raise HTTPException(status_code=404, detail="教室不存在或已被刪除")
            if confirm_code != room["code"]:
                return room_delete_response(request, room, "確認編號不一致，尚未刪除教室。", 400)
            if await room_has_records(conn, room_id):
                return room_delete_response(
                    request, room, "這間教室已有借用、排課或其他關聯紀錄，不能刪除。", 409
                )
            await conn.execute("DELETE FROM rooms WHERE id = %s", (room_id,))
        await conn.commit()
    except ForeignKeyViolation:
        await conn.rollback()
        return room_delete_response(request, room, "這間教室仍有關聯紀錄，不能刪除。", 409)

    request.session["room_notice"] = "已刪除教室：" + room["code"] + "｜" + room["name"]
    return RedirectResponse("/space/admin/rooms", status_code=303)
