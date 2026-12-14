# 模組二：空間／物品預約借用

from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import quote

from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from db import getDB
from routes.auth import get_current_user, require_login, csrf_token, check_csrf
from routes.schedule import find_course_in_room, list_room_courses

router = APIRouter()
templates = Jinja2Templates(directory="templates")
TAIPEI_TZ = timezone(timedelta(hours=8))
REGULAR_BOOKING_HOURS = 24
URGENT_BOOKING_HOURS = 3
APPROVED_CANCEL_HOURS = 12


def taipei_now():
    return datetime.now(TAIPEI_TZ)


def is_booking_start_past(booking_date: date, start_time: time) -> bool:
    start_at = datetime.combine(booking_date, start_time, tzinfo=TAIPEI_TZ)
    return start_at <= taipei_now()


def ensure_future_booking_start(booking_date: date, start_time: time):
    if is_booking_start_past(booking_date, start_time):
        raise HTTPException(status_code=400, detail="預約開始時間必須晚於現在，不能預約已開始或過去的時段")


async def ensure_no_course(conn, room_id: int, booking_date: date, start_time: time, end_time: time):
    """教室在此時段有課就不能預約（上課優先）。"""
    course = await find_course_in_room(conn, room_id, booking_date, start_time, end_time)
    if course:
        raise HTTPException(status_code=409, detail=f"這間教室在此時段有課：{course}，請改選其他時段或教室")


def booking_start_at(booking_date: date, start_time: time) -> datetime:
    return datetime.combine(booking_date, start_time, tzinfo=TAIPEI_TZ)


def hours_until_booking(booking_date: date, start_time: time) -> float:
    return (booking_start_at(booking_date, start_time) - taipei_now()).total_seconds() / 3600


def ensure_online_booking_window(booking_date: date, start_time: time) -> None:
    """線上預約至少提前三小時；未滿二十四小時需另行聯絡系辦。"""
    if hours_until_booking(booking_date, start_time) < URGENT_BOOKING_HOURS:
        raise HTTPException(status_code=400, detail="距離使用開始不足 3 小時，線上無法預約。若有急需，請直接聯絡系辦。")


def can_user_cancel(booking) -> bool:
    if booking["checked_out_at"] is not None or booking["returned_at"] is not None:
        return False
    hours_left = hours_until_booking(booking["booking_date"], booking["start_time"])
    if booking["status"] == "pending":
        return hours_left > 0
    if booking["status"] == "approved":
        return hours_left >= APPROVED_CANCEL_HOURS
    return False


def _booking_calendar_visible_status(actual_status, owner_id, viewer):
    """依登入者顯示週曆狀態。只影響畫面，不修改資料庫審核狀態。"""
    if actual_status != "pending":
        return "approved"
    if viewer is None:
        return "approved"
    if viewer.get("role") in ("teacher", "admin"):
        return "pending"
    if viewer.get("id") is not None and owner_id is not None:
        if str(viewer["id"]) == str(owner_id):
            return "pending"
    return "approved"


# 1. 預約首頁與每週借用查詢
@router.get("/")
async def index(
    request: Request,
    room_id: int | None = None,
    week_date: date | None = None,
    conn=Depends(getDB),
):
    viewer = get_current_user(request)
    if viewer is None:
        next_path = request.url.path
        if request.url.query:
            next_path += "?" + request.url.query
        return RedirectResponse(url="/login?next=" + quote(next_path, safe=""), status_code=303)

    async with conn.cursor() as cur:
        await cur.execute("SELECT id, code, name, capacity FROM rooms ORDER BY code")
        rooms = await cur.fetchall()
        await cur.execute("SELECT id, name, total_quantity FROM items ORDER BY id")
        items = await cur.fetchall()

    selected_room = next((room for room in rooms if room["id"] == room_id), None)
    today = taipei_now().date()
    chosen_date = max(week_date or today, today)
    monday = chosen_date - timedelta(days=chosen_date.weekday())
    weekdays = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
    week_days = [
        {"date": (monday + timedelta(days=i)).isoformat(), "weekday": weekdays[i]}
        for i in range(7)
    ]
    bookings = []
    course_slots = []
    if selected_room:
        sunday = monday + timedelta(days=6)
        course_slots = await list_room_courses(conn, room_id, monday, sunday)
        async with conn.cursor() as cur:
            await cur.execute("""
                SELECT booking_date, start_time, end_time, status, user_id
                FROM bookings
                WHERE room_id = %s
                  AND booking_date BETWEEN %s AND %s
                  AND status IN ('pending', 'approved')
                ORDER BY booking_date, start_time
            """, (room_id, monday, sunday))
            # 每次切換帳號或重新整理都由後端重新判斷本人及角色。
            for row in await cur.fetchall():
                booking = dict(row)
                booking["visible_status"] = _booking_calendar_visible_status(
                    booking["status"], booking.pop("user_id"), viewer
                )
                bookings.append(booking)

    return templates.TemplateResponse(request, "booking/index.html", {
        "user": viewer,
        "csrf_token": csrf_token(request),
        "rooms": rooms,
        "items": items,
        "selected_room": selected_room,
        "week_date": chosen_date.isoformat(),
        "week_days": week_days,
        "prev_week": (monday - timedelta(days=7)).isoformat() if monday > today else None,
        "next_week": (monday + timedelta(days=7)).isoformat(),
        "today": today.isoformat(),
        "bookings": bookings,
        "course_slots": course_slots,
    })


# 查詢指定日期、時段的物品剩餘數量
@router.get("/availability")
async def booking_item_availability(
    booking_date: date,
    start_time: time,
    end_time: time,
    conn=Depends(getDB),
):
    ensure_online_booking_window(booking_date, start_time)
    if start_time >= end_time:
        raise HTTPException(status_code=400, detail="結束時間必須晚於開始時間")
    async with conn.cursor() as cur:
        await cur.execute("""
            SELECT i.id, i.name, i.total_quantity,
                   GREATEST(i.total_quantity - COALESCE(res.reserved, 0), 0) AS available
            FROM items AS i
            LEFT JOIN (
                SELECT bi.item_id, SUM(bi.quantity) AS reserved
                FROM booking_items AS bi
                JOIN bookings AS b ON b.id = bi.booking_id
                WHERE b.booking_date = %s
                  AND b.start_time < %s AND b.end_time > %s
                  AND b.status IN ('pending', 'approved')
                GROUP BY bi.item_id
            ) AS res ON res.item_id = i.id
            ORDER BY i.id
        """, (booking_date, end_time, start_time))
        rows = await cur.fetchall()
    return {"items": [{"id": row["id"], "available": int(row["available"])} for row in rows]}


# 2. 新增預約申請
@router.post("/create")
async def create_booking(request: Request, conn=Depends(getDB)):
    user = require_login(request)
    form = await request.form()
    check_csrf(request, str(form.get("csrf_token", "")))
    try:
        room_id = int(form["room_id"])
        booking_date = date.fromisoformat(str(form["booking_date"]))
        start_time = datetime.strptime(str(form["start_time"]), "%H:%M").time()
        end_time = datetime.strptime(str(form["end_time"]), "%H:%M").time()
        item_ids = [int(value) for value in form.getlist("item_ids")]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("重複物品")
        quantities = {item_id: int(form[f"quantity_{item_id}"]) for item_id in item_ids}
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status_code=400, detail="預約資料格式不正確")

    ensure_online_booking_window(booking_date, start_time)
    if start_time >= end_time:
        raise HTTPException(status_code=400, detail="結束時間必須晚於開始時間")
    if any(q <= 0 for q in quantities.values()):
        raise HTTPException(status_code=400, detail="借用數量必須大於 0")

    async with conn.transaction():
        async with conn.cursor() as cur:
            await cur.execute("SELECT id FROM rooms WHERE id = %s FOR UPDATE", (room_id,))
            if await cur.fetchone() is None:
                raise HTTPException(status_code=404, detail="找不到教室")
            await cur.execute("""
                SELECT EXISTS (
                    SELECT 1 FROM bookings
                    WHERE room_id = %s AND booking_date = %s
                      AND start_time < %s AND end_time > %s
                      AND status IN ('pending', 'approved')
                ) AS has_conflict
            """, (room_id, booking_date, end_time, start_time))
            if (await cur.fetchone())["has_conflict"]:
                raise HTTPException(status_code=409, detail="這間教室在此時段已有預約")
            await ensure_no_course(conn, room_id, booking_date, start_time, end_time)
            if quantities:
                await cur.execute("""
                    SELECT id, name, total_quantity
                    FROM items
                    WHERE id = ANY(%s)
                    ORDER BY id FOR UPDATE
                """, (sorted(quantities),))
                selected_items = await cur.fetchall()
                if len(selected_items) != len(quantities):
                    raise HTTPException(status_code=400, detail="選擇的物品不存在")
                for item in selected_items:
                    await cur.execute("""
                        SELECT COALESCE(SUM(bi.quantity), 0) AS reserved
                        FROM booking_items bi
                        JOIN bookings b ON bi.booking_id = b.id
                        WHERE bi.item_id = %s AND b.booking_date = %s
                          AND b.start_time < %s AND b.end_time > %s
                          AND b.status IN ('pending', 'approved')
                    """, (item["id"], booking_date, end_time, start_time))
                    reserved = (await cur.fetchone())["reserved"]
                    if quantities[item["id"]] > item["total_quantity"] - reserved:
                        raise HTTPException(status_code=409, detail=f"{item['name']} 數量不足")
            ensure_online_booking_window(booking_date, start_time)
            await cur.execute("""
                INSERT INTO bookings (user_id, room_id, booking_date, start_time, end_time, status)
                VALUES (%s, %s, %s, %s, %s, 'pending') RETURNING id
            """, (user["id"], room_id, booking_date, start_time, end_time))
            booking_id = (await cur.fetchone())["id"]
            for item_id, quantity in quantities.items():
                await cur.execute("""
                    INSERT INTO booking_items (booking_id, item_id, quantity)
                    VALUES (%s, %s, %s)
                """, (booking_id, item_id, quantity))

    result_marker = "&urgent=1" if hours_until_booking(booking_date, start_time) < REGULAR_BOOKING_HOURS else "&sent=1"
    return RedirectResponse(
        url=f"/booking/?room_id={room_id}&week_date={booking_date.isoformat()}{result_marker}",
        status_code=303,
    )


# 3. 管理員查看預約紀錄
@router.get("/admin")
async def admin_bookings(request: Request, conn=Depends(getDB)):
    user = require_login(request, roles=("admin",))
    async with conn.cursor() as cur:
        await cur.execute("""
            SELECT b.id, u.username, r.code AS room_code, r.name AS room_name,
                   b.booking_date, b.start_time, b.end_time, b.status,
                   b.review_comment, b.checked_out_at, b.returned_at,
                   COALESCE((
                       SELECT STRING_AGG(i.name || ' × ' || bi.quantity::TEXT, '、' ORDER BY i.name)
                       FROM booking_items bi JOIN items i ON bi.item_id = i.id
                       WHERE bi.booking_id = b.id
                   ), '') AS items_summary,
                   (
                       SELECT STRING_AGG(
                           c.name || '（' || TO_CHAR(s.start_time, 'HH24:MI')
                           || '–' || TO_CHAR(s.end_time, 'HH24:MI') || '）',
                           '、' ORDER BY s.start_time
                       )
                       FROM course_schedules s
                       JOIN courses c ON c.id = s.course_id
                       WHERE s.room_id = b.room_id AND s.schedule_date = b.booking_date
                         AND s.start_time < b.end_time AND b.start_time < s.end_time
                   ) AS course_conflict
            FROM bookings b
            JOIN users u ON b.user_id = u.id
            JOIN rooms r ON b.room_id = r.id
            ORDER BY b.created_at DESC, b.id DESC
        """)
        bookings = await cur.fetchall()
    for booking in bookings:
        booking["is_expired"] = booking["status"] == "pending" and is_booking_start_past(
            booking["booking_date"], booking["start_time"]
        )
    return templates.TemplateResponse(request, "booking/admin.html", {
        "user": user,
        "csrf_token": csrf_token(request),
        "bookings": bookings,
    })


# 4. 管理員核准或退件
@router.post("/admin/review")
async def review_booking(request: Request, conn=Depends(getDB)):
    require_login(request, roles=("admin",))
    form = await request.form()
    check_csrf(request, str(form.get("csrf_token", "")))
    try:
        booking_id = int(form["booking_id"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status_code=400, detail="預約編號不正確")
    action = str(form.get("action", ""))
    review_comment = str(form.get("review_comment", "")).strip()
    if action not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="審核動作不正確")
    if len(review_comment) > 1000:
        raise HTTPException(status_code=400, detail="審核意見不能超過1000字")
    async with conn.transaction():
        async with conn.cursor() as cur:
            await cur.execute("""
                SELECT id, status, room_id, booking_date, start_time, end_time
                FROM bookings WHERE id = %s FOR UPDATE
            """, (booking_id,))
            booking = await cur.fetchone()
            if booking is None:
                raise HTTPException(status_code=404, detail="找不到預約")
            if booking["status"] != "pending":
                raise HTTPException(status_code=409, detail="這筆預約已經審核")
            if action == "approved" and is_booking_start_past(booking["booking_date"], booking["start_time"]):
                raise HTTPException(status_code=409, detail="這筆申請的開始時間已過，無法核准；請退件或聯絡系辦處理")
            if action == "approved":
                course = await find_course_in_room(
                    conn, booking["room_id"], booking["booking_date"],
                    booking["start_time"], booking["end_time"],
                )
                if course:
                    raise HTTPException(status_code=409, detail=f"無法核准，這間教室在此時段有課：{course}。請退件並填寫原因")
            await cur.execute("""
                UPDATE bookings SET status = %s, review_comment = %s WHERE id = %s
            """, (action, review_comment, booking_id))
    return RedirectResponse(url="/booking/admin", status_code=303)


# 5. 管理員確認借出
@router.post("/admin/checkout")
async def checkout_booking(request: Request, conn=Depends(getDB)):
    require_login(request, roles=("admin",))
    form = await request.form()
    check_csrf(request, str(form.get("csrf_token", "")))
    try:
        booking_id = int(form["booking_id"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status_code=400, detail="預約編號不正確")
    async with conn.transaction():
        async with conn.cursor() as cur:
            await cur.execute("""
                SELECT status, checked_out_at, returned_at
                FROM bookings WHERE id = %s FOR UPDATE
            """, (booking_id,))
            booking = await cur.fetchone()
            if booking is None:
                raise HTTPException(status_code=404, detail="找不到預約")
            if booking["status"] != "approved":
                raise HTTPException(status_code=409, detail="預約尚未核准，不能借出")
            if booking["checked_out_at"] is not None:
                raise HTTPException(status_code=409, detail="這筆預約已經借出")
            await cur.execute("""
                UPDATE bookings SET checked_out_at = CURRENT_TIMESTAMP WHERE id = %s
            """, (booking_id,))
            await cur.execute("""
                UPDATE booking_items SET checked_out_at = CURRENT_TIMESTAMP
                WHERE booking_id = %s AND checked_out_at IS NULL
            """, (booking_id,))
    return RedirectResponse(url="/booking/admin", status_code=303)


# 6. 管理員確認歸還
@router.post("/admin/return")
async def return_booking(request: Request, conn=Depends(getDB)):
    require_login(request, roles=("admin",))
    form = await request.form()
    check_csrf(request, str(form.get("csrf_token", "")))
    try:
        booking_id = int(form["booking_id"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status_code=400, detail="預約編號不正確")
    async with conn.transaction():
        async with conn.cursor() as cur:
            await cur.execute("""
                SELECT status, checked_out_at, returned_at
                FROM bookings WHERE id = %s FOR UPDATE
            """, (booking_id,))
            booking = await cur.fetchone()
            if booking is None:
                raise HTTPException(status_code=404, detail="找不到預約")
            if booking["status"] != "approved":
                raise HTTPException(status_code=409, detail="只有核准的預約可以歸還")
            if booking["checked_out_at"] is None:
                raise HTTPException(status_code=409, detail="尚未借出，不能歸還")
            if booking["returned_at"] is not None:
                raise HTTPException(status_code=409, detail="這筆預約已經歸還")
            await cur.execute("""
                UPDATE bookings SET returned_at = CURRENT_TIMESTAMP WHERE id = %s
            """, (booking_id,))
            await cur.execute("""
                UPDATE booking_items SET returned_at = CURRENT_TIMESTAMP
                WHERE booking_id = %s AND checked_out_at IS NOT NULL AND returned_at IS NULL
            """, (booking_id,))
    return RedirectResponse(url="/booking/admin", status_code=303)


# 7. 我的借用紀錄
@router.get("/history")
async def booking_history(request: Request, conn=Depends(getDB)):
    user = require_login(request)
    async with conn.cursor() as cur:
        await cur.execute("""
            SELECT b.id, b.room_id, r.code AS room_code, r.name AS room_name,
                   b.booking_date, b.start_time, b.end_time, b.status,
                   b.review_comment, b.checked_out_at, b.returned_at,
                   COALESCE((
                       SELECT STRING_AGG(i.name || ' × ' || bi.quantity::TEXT, '、' ORDER BY i.name)
                       FROM booking_items bi JOIN items i ON bi.item_id = i.id
                       WHERE bi.booking_id = b.id
                   ), '') AS items_summary
            FROM bookings b
            JOIN rooms r ON b.room_id = r.id
            WHERE b.user_id = %s
            ORDER BY b.created_at DESC, b.id DESC
        """, (user["id"],))
        bookings = await cur.fetchall()
    for booking in bookings:
        booking["can_cancel"] = can_user_cancel(booking)
        booking["is_expired"] = booking["status"] == "pending" and is_booking_start_past(
            booking["booking_date"], booking["start_time"]
        )
        booking["office_cancel_only"] = (
            booking["status"] == "approved"
            and booking["checked_out_at"] is None
            and 0 < hours_until_booking(booking["booking_date"], booking["start_time"]) < APPROVED_CANCEL_HOURS
        )
    return templates.TemplateResponse(request, "booking/history.html", {
        "user": user,
        "csrf_token": csrf_token(request),
        "bookings": bookings,
        "today": taipei_now().date(),
        "now_time": taipei_now().time(),
    })


# 8. 修改自己的待審核預約
@router.get("/{booking_id}/edit")
async def edit_booking_page(booking_id: int, request: Request, conn=Depends(getDB)):
    user = require_login(request)
    async with conn.cursor() as cur:
        await cur.execute("""
            SELECT id, user_id, room_id, booking_date, start_time, end_time,
                   status, checked_out_at
            FROM bookings WHERE id = %s AND user_id = %s
        """, (booking_id, user["id"]))
        booking = await cur.fetchone()
        if booking is None:
            raise HTTPException(status_code=404, detail="找不到這筆預約")
        if booking["status"] != "pending" or booking["checked_out_at"] is not None:
            raise HTTPException(status_code=409, detail="這筆預約已進入審核後流程，不能自行修改")
        if is_booking_start_past(booking["booking_date"], booking["start_time"]):
            raise HTTPException(status_code=409, detail="這筆預約的開始時間已過，不能再修改")
        await cur.execute("SELECT id, code, name FROM rooms ORDER BY code")
        rooms = await cur.fetchall()
        await cur.execute("SELECT id, name, total_quantity FROM items ORDER BY id")
        items = await cur.fetchall()
        await cur.execute("SELECT item_id, quantity FROM booking_items WHERE booking_id = %s", (booking_id,))
        current_items = await cur.fetchall()
    return templates.TemplateResponse(request, "booking/edit.html", {
        "user": user,
        "csrf_token": csrf_token(request),
        "booking": booking,
        "rooms": rooms,
        "items": items,
        "item_quantities": {row["item_id"]: row["quantity"] for row in current_items},
        "today": taipei_now().date().isoformat(),
    })


@router.post("/{booking_id}/edit")
async def update_own_booking(booking_id: int, request: Request, conn=Depends(getDB)):
    user = require_login(request)
    form = await request.form()
    check_csrf(request, str(form.get("csrf_token", "")))
    try:
        room_id = int(form["room_id"])
        booking_date = date.fromisoformat(str(form["booking_date"]))
        start_time = datetime.strptime(str(form["start_time"]), "%H:%M").time()
        end_time = datetime.strptime(str(form["end_time"]), "%H:%M").time()
        item_ids = [int(raw) for raw in form.getlist("item_ids")]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("重複的借用物品")
        quantities = {item_id: int(form[f"quantity_{item_id}"]) for item_id in item_ids}
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status_code=400, detail="預約資料格式不正確")
    ensure_online_booking_window(booking_date, start_time)
    if start_time >= end_time:
        raise HTTPException(status_code=400, detail="結束時間必須晚於開始時間")
    if any(q <= 0 for q in quantities.values()):
        raise HTTPException(status_code=400, detail="借用數量必須大於 0")
    async with conn.transaction():
        async with conn.cursor() as cur:
            await cur.execute("""
                SELECT id, status, checked_out_at, booking_date, start_time
                FROM bookings WHERE id = %s AND user_id = %s FOR UPDATE
            """, (booking_id, user["id"]))
            original = await cur.fetchone()
            if original is None:
                raise HTTPException(status_code=404, detail="找不到這筆預約")
            if original["status"] != "pending" or original["checked_out_at"] is not None:
                raise HTTPException(status_code=409, detail="只有待審核且尚未借出的預約可以修改")
            if is_booking_start_past(original["booking_date"], original["start_time"]):
                raise HTTPException(status_code=409, detail="這筆預約的開始時間已過，不能再修改")
            await cur.execute("SELECT id FROM rooms WHERE id = %s FOR UPDATE", (room_id,))
            if await cur.fetchone() is None:
                raise HTTPException(status_code=404, detail="找不到教室")
            await cur.execute("""
                SELECT EXISTS (
                    SELECT 1 FROM bookings
                    WHERE id <> %s AND room_id = %s AND booking_date = %s
                      AND start_time < %s AND end_time > %s
                      AND status IN ('pending', 'approved')
                ) AS has_conflict
            """, (booking_id, room_id, booking_date, end_time, start_time))
            if (await cur.fetchone())["has_conflict"]:
                raise HTTPException(status_code=409, detail="這間教室在選擇的時段已有其他預約")
            await ensure_no_course(conn, room_id, booking_date, start_time, end_time)
            if quantities:
                await cur.execute("""
                    SELECT id, name, total_quantity FROM items
                    WHERE id = ANY(%s) ORDER BY id FOR UPDATE
                """, (sorted(quantities),))
                chosen_items = await cur.fetchall()
                if len(chosen_items) != len(quantities):
                    raise HTTPException(status_code=400, detail="選擇的物品不存在")
                for item in chosen_items:
                    await cur.execute("""
                        SELECT COALESCE(SUM(bi.quantity), 0) AS reserved
                        FROM booking_items bi JOIN bookings b ON b.id = bi.booking_id
                        WHERE bi.item_id = %s AND b.id <> %s AND b.booking_date = %s
                          AND b.start_time < %s AND b.end_time > %s
                          AND b.status IN ('pending', 'approved')
                    """, (item["id"], booking_id, booking_date, end_time, start_time))
                    reserved = (await cur.fetchone())["reserved"]
                    if quantities[item["id"]] > item["total_quantity"] - reserved:
                        raise HTTPException(status_code=409, detail=f"{item['name']} 在此時段剩餘數量不足")
            ensure_online_booking_window(booking_date, start_time)
            await cur.execute("""
                UPDATE bookings
                SET room_id = %s, booking_date = %s, start_time = %s, end_time = %s
                WHERE id = %s
            """, (room_id, booking_date, start_time, end_time, booking_id))
            await cur.execute("DELETE FROM booking_items WHERE booking_id = %s", (booking_id,))
            for item_id, quantity in quantities.items():
                await cur.execute("""
                    INSERT INTO booking_items (booking_id, item_id, quantity)
                    VALUES (%s, %s, %s)
                """, (booking_id, item_id, quantity))
    return RedirectResponse(url="/booking/history?updated=1", status_code=303)


# 9. 取消自己的預約，保留稽核紀錄
@router.post("/{booking_id}/cancel")
async def cancel_own_booking(booking_id: int, request: Request, conn=Depends(getDB)):
    user = require_login(request)
    form = await request.form()
    check_csrf(request, str(form.get("csrf_token", "")))
    async with conn.transaction():
        async with conn.cursor() as cur:
            await cur.execute("""
                SELECT id, user_id, status, booking_date, start_time,
                       checked_out_at, returned_at
                FROM bookings WHERE id = %s AND user_id = %s FOR UPDATE
            """, (booking_id, user["id"]))
            booking = await cur.fetchone()
            if booking is None:
                raise HTTPException(status_code=404, detail="找不到這筆預約，或你不是申請人")
            if booking["status"] not in ("pending", "approved"):
                raise HTTPException(status_code=409, detail="這筆預約已經退件或取消，不能重複取消")
            if booking["checked_out_at"] is not None or booking["returned_at"] is not None:
                raise HTTPException(status_code=409, detail="已借出的預約不能自行取消，請聯絡管理員辦理歸還")
            if not can_user_cancel(booking):
                if booking["status"] == "approved":
                    raise HTTPException(status_code=409, detail="已核准預約須在開始前至少 12 小時取消；時間不足請聯絡系辦")
                raise HTTPException(status_code=409, detail="這筆預約已經開始，不能自行取消")
            await cur.execute("UPDATE bookings SET status = 'cancelled' WHERE id = %s", (booking_id,))
    return RedirectResponse(url="/booking/history?cancelled=1", status_code=303)
