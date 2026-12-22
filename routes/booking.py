# 模組二：空間／物品預約借用
import re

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


# ---------- 借還身分確認與損壞紀錄 ----------
STUDENT_ID_PATTERN = re.compile(r"[A-Za-z0-9]{4,20}")


def clean_student_id(value) -> str:
    """學號統一去空白、轉大寫，方便比對。"""
    return str(value or "").strip().upper()


def require_student_id(value, label="學號") -> str:
    student_id = clean_student_id(value)
    if not STUDENT_ID_PATTERN.fullmatch(student_id):
        raise HTTPException(status_code=400, detail=f"請填寫正確的{label}（4～20 個英文字母或數字）")
    return student_id


def require_name(value) -> str:
    name = str(value or "").strip()
    if not 1 <= len(name) <= 50:
        raise HTTPException(status_code=400, detail="請填寫姓名（50 字以內）")
    return name


# 每間教室都配有一把鑰匙，鑰匙跟著教室走，不是另外借用的物品
NOT_BORROWABLE_ITEMS = ("教室鑰匙",)


# 損壞或遺失、還沒處理完（已賠償或已修好）的物品，暫時不能借
UNUSABLE_ITEMS_SQL = """
    SELECT bi.item_id, SUM(bi.damaged_quantity + bi.lost_quantity) AS unusable
    FROM booking_items bi JOIN bookings b ON b.id = bi.booking_id
    WHERE b.damage_status = 'pending'
    GROUP BY bi.item_id
"""


# 借出後已超過使用時間仍未歸還的物品（逾期未還）
OVERDUE_ITEMS_SQL = """
    SELECT bi.item_id, SUM(bi.quantity) AS overdue
    FROM booking_items bi JOIN bookings b ON b.id = bi.booking_id
    WHERE b.checked_out_at IS NOT NULL AND b.returned_at IS NULL
      AND (b.booking_date + b.end_time) < (NOW() AT TIME ZONE 'Asia/Taipei')
    GROUP BY bi.item_id
"""

# 已借出、管理員還沒按「確認歸還」的物品：不管時間到了沒，都不在架上
OUT_ITEMS_SQL = """
    SELECT bi.item_id, SUM(bi.quantity) AS out_now
    FROM booking_items bi JOIN bookings b ON b.id = bi.booking_id
    WHERE b.checked_out_at IS NOT NULL AND b.returned_at IS NULL
    GROUP BY bi.item_id
"""

# 預約時不能借的數量 = 損壞遺失待處理 + 借出未還（按下確認歸還才會恢復）
# 時段內「還沒借出」的申請另外用 reserved 計算，已借出的不重複算
UNAVAILABLE_ITEMS_SQL = """
    SELECT item_id, SUM(n) AS unusable FROM (
        SELECT item_id, unusable AS n FROM (""" + UNUSABLE_ITEMS_SQL + """) d
        UNION ALL
        SELECT item_id, out_now AS n FROM (""" + OUT_ITEMS_SQL + """) o
    ) x GROUP BY item_id
"""


async def unusable_item_counts(cur) -> dict:
    await cur.execute(UNAVAILABLE_ITEMS_SQL)
    return {row["item_id"]: int(row["unusable"]) for row in await cur.fetchall()}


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
        # 帶入這位使用者上一次填的學號、姓名，不用每次重打
        await cur.execute("""
            SELECT applicant_student_id, applicant_name FROM bookings
            WHERE user_id = %s AND applicant_student_id IS NOT NULL
            ORDER BY id DESC LIMIT 1
        """, (viewer["id"],))
        last_applicant = await cur.fetchone() or {}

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
        "last_applicant": last_applicant,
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
                   GREATEST(i.total_quantity - COALESCE(res.reserved, 0) - COALESCE(un.unusable, 0), 0) AS available
            FROM items AS i
            LEFT JOIN (""" + UNAVAILABLE_ITEMS_SQL + """) AS un ON un.item_id = i.id
            LEFT JOIN (
                SELECT bi.item_id, SUM(bi.quantity) AS reserved
                FROM booking_items AS bi
                JOIN bookings AS b ON b.id = bi.booking_id
                WHERE b.booking_date = %s
                  AND b.start_time < %s AND b.end_time > %s
                  AND b.status IN ('pending', 'approved') AND b.checked_out_at IS NULL
                GROUP BY bi.item_id
            ) AS res ON res.item_id = i.id
            WHERE i.name <> ALL(%s)
            ORDER BY i.id
        """, (booking_date, end_time, start_time, list(NOT_BORROWABLE_ITEMS)))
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
    # 申請人學號、姓名：借出與歸還時管理員會核對學生證
    applicant_student_id = require_student_id(form.get("applicant_student_id"))
    applicant_name = require_name(form.get("applicant_name"))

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
                if any(item["name"] in NOT_BORROWABLE_ITEMS for item in selected_items):
                    raise HTTPException(status_code=400, detail="教室鑰匙不需另外借用，每間教室都有配備鑰匙")
                unusable = await unusable_item_counts(cur)
                for item in selected_items:
                    await cur.execute("""
                        SELECT COALESCE(SUM(bi.quantity), 0) AS reserved
                        FROM booking_items bi
                        JOIN bookings b ON bi.booking_id = b.id
                        WHERE bi.item_id = %s AND b.booking_date = %s
                          AND b.start_time < %s AND b.end_time > %s
                          AND b.status IN ('pending', 'approved') AND b.checked_out_at IS NULL
                    """, (item["id"], booking_date, end_time, start_time))
                    reserved = (await cur.fetchone())["reserved"]
                    if quantities[item["id"]] > item["total_quantity"] - unusable.get(item["id"], 0) - reserved:
                        raise HTTPException(status_code=409, detail=f"{item['name']} 數量不足")
            ensure_online_booking_window(booking_date, start_time)
            await cur.execute("""
                INSERT INTO bookings (user_id, room_id, booking_date, start_time, end_time, status,
                                      applicant_student_id, applicant_name)
                VALUES (%s, %s, %s, %s, %s, 'pending', %s, %s) RETURNING id
            """, (user["id"], room_id, booking_date, start_time, end_time,
                  applicant_student_id, applicant_name))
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
async def admin_bookings(request: Request, tab: str = "", conn=Depends(getDB)):
    user = require_login(request, roles=("admin",))
    async with conn.cursor() as cur:
        await cur.execute("""
            SELECT b.id, u.username, r.code AS room_code, r.name AS room_name,
                   b.booking_date, b.start_time, b.end_time, b.status,
                   b.review_comment, b.checked_out_at, b.returned_at, b.created_at,
                   b.applicant_student_id, b.applicant_name,
                   b.checkout_student_id, b.return_student_id,
                   b.damage_note, b.damage_status,
                   COALESCE((
                       SELECT JSON_AGG(JSON_BUILD_OBJECT(
                                  'id', bi.id, 'name', i.name, 'quantity', bi.quantity,
                                  'damaged', bi.damaged_quantity, 'lost', bi.lost_quantity
                              ) ORDER BY i.name)
                       FROM booking_items bi JOIN items i ON bi.item_id = i.id
                       WHERE bi.booking_id = b.id
                   ), '[]'::json) AS item_list,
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
            ORDER BY b.booking_date DESC, b.start_time DESC, b.id DESC
        """)
        bookings = await cur.fetchall()

        # 物品庫存：總數、借出中、損壞遺失待處理、現在可借
        await cur.execute("""
            SELECT i.id, i.name, i.total_quantity,
                   COALESCE(o.out_now, 0) AS out_now,
                   COALESCE(od.overdue, 0) AS overdue,
                   COALESCE(un.unusable, 0) AS unusable
            FROM items i
            LEFT JOIN (
                SELECT bi.item_id, SUM(bi.quantity) AS out_now
                FROM booking_items bi JOIN bookings b ON b.id = bi.booking_id
                WHERE b.checked_out_at IS NOT NULL AND b.returned_at IS NULL
                GROUP BY bi.item_id
            ) o ON o.item_id = i.id
            LEFT JOIN (""" + UNUSABLE_ITEMS_SQL + """) un ON un.item_id = i.id
            LEFT JOIN (""" + OVERDUE_ITEMS_SQL + """) od ON od.item_id = i.id
            WHERE i.name <> ALL(%s)
            ORDER BY i.id
        """, (list(NOT_BORROWABLE_ITEMS),))
        inventory = await cur.fetchall()
    for item in inventory:
        item["available"] = max(item["total_quantity"] - item["out_now"] - item["unusable"], 0)

    now = taipei_now()
    today = now.date()
    for booking in bookings:
        end_at = booking_start_at(booking["booking_date"], booking["end_time"])
        status = booking["status"]
        booking["is_expired"] = status == "pending" and is_booking_start_past(
            booking["booking_date"], booking["start_time"]
        )
        # 這筆預約目前在哪個階段
        if status in ("cancelled", "rejected"):
            stage = status
        elif status == "pending":
            stage = "expired" if booking["is_expired"] else "pending"
        elif booking["returned_at"]:
            stage = "returned"
        elif booking["checked_out_at"]:
            stage = "overdue" if end_at < now else "out"
        elif end_at < now:
            stage = "missed"
        else:
            stage = "to_checkout"
        booking["stage"] = stage
        booking["is_today"] = booking["booking_date"] == today
        booking["has_items"] = bool(booking["item_list"])
        booking["damage_items"] = [i for i in booking["item_list"] if i["damaged"] or i["lost"]]
        # 還需要管理員處理的：待審核、待借出、借出中、逾期、損壞待處理
        booking["needs_action"] = (
            stage in ("pending", "to_checkout", "out", "overdue") or booking["damage_status"] == "pending"
        )

    tabs = {
        "pending": lambda b: b["stage"] == "pending",
        "today": lambda b: b["stage"] == "to_checkout" and b["is_today"],
        "out": lambda b: b["stage"] in ("out", "overdue"),
        "overdue": lambda b: b["stage"] == "overdue",
        "damage": lambda b: b["damage_status"] == "pending",
    }
    counts = {key: sum(1 for b in bookings if test(b)) for key, test in tabs.items()}
    tab = tab if tab in tabs or tab == "done" else ""
    if tab == "done":
        shown = [b for b in bookings if b["stage"] in ("returned", "rejected", "cancelled", "expired", "missed")]
    elif tab:
        shown = [b for b in bookings if tabs[tab](b)]
    else:
        shown = list(bookings)
    # 需要處理的排前面：逾期、損壞待處理、待審核、今天要借出、借出中，其餘照日期
    priority = {"overdue": 0, "pending": 2, "to_checkout": 3, "out": 4}
    def sort_key(b):
        p = 1 if b["damage_status"] == "pending" else priority.get(b["stage"], 9)
        if b["stage"] == "to_checkout" and not b["is_today"]:
            p = 5
        return p
    shown.sort(key=sort_key)

    return templates.TemplateResponse(request, "booking/admin.html", {
        "user": user,
        "csrf_token": csrf_token(request),
        "bookings": shown,
        "total": len(bookings),
        "tab": tab,
        "counts": counts,
        "inventory": inventory,
        "flash": request.session.pop("booking_admin_flash", None),
    })


def admin_redirect(request: Request, booking_id: int, text: str, ok: bool = True):
    """借出、歸還的結果放在頁面上方提示，並捲回那筆預約。"""
    request.session["booking_admin_flash"] = {"ok": ok, "text": text}
    return RedirectResponse(url=f"/booking/admin#b{booking_id}", status_code=303)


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


# 5. 管理員確認借出：核對來領取的人的學號是否就是申請人
@router.post("/admin/checkout")
async def checkout_booking(request: Request, conn=Depends(getDB)):
    require_login(request, roles=("admin",))
    form = await request.form()
    check_csrf(request, str(form.get("csrf_token", "")))
    try:
        booking_id = int(form["booking_id"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status_code=400, detail="預約編號不正確")
    try:
        student_id = require_student_id(form.get("student_id"), "領取人學號")
    except HTTPException as error:
        return admin_redirect(request, booking_id, f"#{booking_id} 未借出：{error.detail}", ok=False)
    async with conn.transaction():
        async with conn.cursor() as cur:
            await cur.execute("""
                SELECT status, checked_out_at, returned_at, applicant_student_id, applicant_name
                FROM bookings WHERE id = %s FOR UPDATE
            """, (booking_id,))
            booking = await cur.fetchone()
            if booking is None:
                raise HTTPException(status_code=404, detail="找不到預約")
            if booking["status"] != "approved":
                return admin_redirect(request, booking_id, f"#{booking_id} 預約尚未核准，不能借出", ok=False)
            if booking["checked_out_at"] is not None:
                return admin_redirect(request, booking_id, f"#{booking_id} 已經借出過了", ok=False)
            applicant_id = booking["applicant_student_id"]
            applicant_name = booking["applicant_name"]
            if applicant_id is None:
                # 舊資料沒有登記學號：這次借出時一併登記
                try:
                    applicant_name = require_name(form.get("applicant_name"))
                except HTTPException as error:
                    return admin_redirect(request, booking_id, f"#{booking_id} 未借出：{error.detail}", ok=False)
                applicant_id = student_id
            elif student_id != applicant_id:
                return admin_redirect(
                    request, booking_id,
                    f"#{booking_id} 未借出：學號 {student_id} 與申請人不符，只能由申請人本人領取",
                    ok=False,
                )
            # 物品要真的在架上才能借出：總數 − 已借出未還 − 損壞遺失待處理
            await cur.execute("""
                SELECT i.name, bi.quantity, i.total_quantity,
                       COALESCE(o.out_now, 0) AS out_now, COALESCE(od.overdue, 0) AS overdue,
                       COALESCE(d.unusable, 0) AS damaged
                FROM booking_items bi
                JOIN items i ON i.id = bi.item_id
                LEFT JOIN (
                    SELECT bi2.item_id, SUM(bi2.quantity) AS out_now
                    FROM booking_items bi2 JOIN bookings b2 ON b2.id = bi2.booking_id
                    WHERE b2.checked_out_at IS NOT NULL AND b2.returned_at IS NULL
                    GROUP BY bi2.item_id
                ) o ON o.item_id = bi.item_id
                LEFT JOIN (""" + OVERDUE_ITEMS_SQL + """) od ON od.item_id = bi.item_id
                LEFT JOIN (""" + UNUSABLE_ITEMS_SQL + """) d ON d.item_id = bi.item_id
                WHERE bi.booking_id = %s
            """, (booking_id,))
            for row in await cur.fetchall():
                on_shelf = max(row["total_quantity"] - row["out_now"] - row["damaged"], 0)
                if row["quantity"] > on_shelf:
                    reason = f"，其中 {row['overdue']} 個逾期未還" if row["overdue"] else ""
                    return admin_redirect(
                        request, booking_id,
                        f"#{booking_id} 未借出：{row['name']} 現在只剩 {on_shelf} 個在架上"
                        f"（借出未還 {row['out_now']} 個{reason}），這筆要借 {row['quantity']} 個",
                        ok=False,
                    )
            await cur.execute("""
                UPDATE bookings
                SET checked_out_at = CURRENT_TIMESTAMP, checkout_student_id = %s,
                    applicant_student_id = %s, applicant_name = %s
                WHERE id = %s
            """, (student_id, applicant_id, applicant_name, booking_id))
            await cur.execute("""
                UPDATE booking_items SET checked_out_at = CURRENT_TIMESTAMP
                WHERE booking_id = %s AND checked_out_at IS NULL
            """, (booking_id,))
    return admin_redirect(request, booking_id, f"#{booking_id} 已借出給 {applicant_name}（{student_id}），學號核對相符")


# 6. 管理員確認歸還：核對歸還人學號，並登記每種物品的損壞、遺失數量
@router.post("/admin/return")
async def return_booking(request: Request, conn=Depends(getDB)):
    require_login(request, roles=("admin",))
    form = await request.form()
    check_csrf(request, str(form.get("csrf_token", "")))
    try:
        booking_id = int(form["booking_id"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status_code=400, detail="預約編號不正確")
    try:
        student_id = require_student_id(form.get("student_id"), "歸還人學號")
    except HTTPException as error:
        return admin_redirect(request, booking_id, f"#{booking_id} 未歸還：{error.detail}", ok=False)
    damage_note = str(form.get("damage_note", "")).strip()[:1000]
    async with conn.transaction():
        async with conn.cursor() as cur:
            await cur.execute("""
                SELECT status, checked_out_at, returned_at, applicant_student_id
                FROM bookings WHERE id = %s FOR UPDATE
            """, (booking_id,))
            booking = await cur.fetchone()
            if booking is None:
                raise HTTPException(status_code=404, detail="找不到預約")
            if booking["status"] != "approved" or booking["checked_out_at"] is None:
                return admin_redirect(request, booking_id, f"#{booking_id} 尚未借出，不能歸還", ok=False)
            if booking["returned_at"] is not None:
                return admin_redirect(request, booking_id, f"#{booking_id} 已經歸還過了", ok=False)
            if booking["applicant_student_id"] and student_id != booking["applicant_student_id"]:
                return admin_redirect(
                    request, booking_id,
                    f"#{booking_id} 未歸還：學號 {student_id} 與借用人不符，請由借用人本人歸還",
                    ok=False,
                )
            await cur.execute(
                "SELECT id, quantity FROM booking_items WHERE booking_id = %s FOR UPDATE", (booking_id,)
            )
            damaged_total = 0
            updates = []
            for row in await cur.fetchall():
                try:
                    damaged = int(form.get(f"damaged_{row['id']}") or 0)
                    lost = int(form.get(f"lost_{row['id']}") or 0)
                except ValueError:
                    return admin_redirect(request, booking_id, f"#{booking_id} 未歸還：損壞、遺失數量要填數字", ok=False)
                if damaged < 0 or lost < 0 or damaged + lost > row["quantity"]:
                    return admin_redirect(
                        request, booking_id,
                        f"#{booking_id} 未歸還：損壞加遺失不能超過借出的數量（{row['quantity']}）", ok=False,
                    )
                damaged_total += damaged + lost
                updates.append((damaged, lost, row["id"]))
            for damaged, lost, row_id in updates:
                await cur.execute("""
                    UPDATE booking_items
                    SET returned_at = CURRENT_TIMESTAMP, damaged_quantity = %s, lost_quantity = %s
                    WHERE id = %s
                """, (damaged, lost, row_id))
            await cur.execute("""
                UPDATE bookings
                SET returned_at = CURRENT_TIMESTAMP, return_student_id = %s,
                    damage_status = %s, damage_note = NULLIF(%s, '')
                WHERE id = %s
            """, (student_id, "pending" if damaged_total else None, damage_note, booking_id))
    if damaged_total:
        return admin_redirect(request, booking_id, f"#{booking_id} 已歸還，有 {damaged_total} 件損壞或遺失，已列入「損壞待處理」")
    return admin_redirect(request, booking_id, f"#{booking_id} 已歸還，物品都正常")


# 6-1. 損壞處理完成：已賠償或已修好，物品回到可借數量
@router.post("/admin/damage")
async def resolve_damage(request: Request, conn=Depends(getDB)):
    require_login(request, roles=("admin",))
    form = await request.form()
    check_csrf(request, str(form.get("csrf_token", "")))
    try:
        booking_id = int(form["booking_id"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status_code=400, detail="預約編號不正確")
    result = str(form.get("result", ""))
    if result not in ("compensated", "repaired"):
        raise HTTPException(status_code=400, detail="處理結果不正確")
    async with conn.transaction():
        async with conn.cursor() as cur:
            await cur.execute(
                "UPDATE bookings SET damage_status = %s WHERE id = %s AND damage_status = 'pending' RETURNING id",
                (result, booking_id),
            )
            if await cur.fetchone() is None:
                return admin_redirect(request, booking_id, f"#{booking_id} 沒有待處理的損壞", ok=False)
    label = "已賠償" if result == "compensated" else "已修好"
    return admin_redirect(request, booking_id, f"#{booking_id} 損壞已處理（{label}），物品回到可借數量")


# 7. 我的借用紀錄
HISTORY_STATUS_LABELS = {
    "pending": "待審核", "approved": "待領取", "out": "待歸還", "returned": "已歸還",
    "cancelled": "已取消", "rejected": "已退件", "expired": "未審核已過期",
}

@router.get("/history")
async def booking_history(request: Request, q: str = "", status: str = "", conn=Depends(getDB)):
    user = require_login(request)
    async with conn.cursor() as cur:
        await cur.execute("""
            SELECT b.id, b.room_id, r.code AS room_code, r.name AS room_name,
                   b.booking_date, b.start_time, b.end_time, b.status,
                   b.review_comment, b.checked_out_at, b.returned_at, b.damage_status,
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
        # 已領取但超過使用時間還沒歸還：提醒使用者盡快歸還
        booking["is_overdue"] = (
            booking["checked_out_at"] is not None and booking["returned_at"] is None
            and booking_start_at(booking["booking_date"], booking["end_time"]) < taipei_now()
        )
        # 查詢用的狀態分類
        if booking["is_expired"]:
            booking["filter_status"] = "expired"
        elif booking["status"] == "approved" and booking["returned_at"]:
            booking["filter_status"] = "returned"
        elif booking["status"] == "approved" and booking["checked_out_at"]:
            booking["filter_status"] = "out"
        else:
            booking["filter_status"] = booking["status"]

    # 查詢：關鍵字可找教室、物品、編號、日期；狀態用按鈕篩選
    status_counts = {key: 0 for key in HISTORY_STATUS_LABELS}
    for booking in bookings:
        if booking["filter_status"] in status_counts:
            status_counts[booking["filter_status"]] += 1
    total = len(bookings)
    q = q.strip()
    status = status if status in HISTORY_STATUS_LABELS else ""
    if status:
        bookings = [b for b in bookings if b["filter_status"] == status]
    if q:
        keyword = q.lower().lstrip("#")
        def matches(b):
            text = " ".join([
                str(b["id"]), b["room_code"], b["room_name"], b["items_summary"],
                b["booking_date"].isoformat(), b["booking_date"].strftime("%m/%d"),
                b["booking_date"].strftime("%Y/%m/%d"), b["review_comment"] or "",
            ]).lower()
            return keyword in text
        bookings = [b for b in bookings if matches(b)]
    return templates.TemplateResponse(request, "booking/history.html", {
        "user": user,
        "csrf_token": csrf_token(request),
        "bookings": bookings,
        "q": q,
        "status": status,
        "status_labels": HISTORY_STATUS_LABELS,
        "status_counts": status_counts,
        "total": total,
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
                if any(item["name"] in NOT_BORROWABLE_ITEMS for item in chosen_items):
                    raise HTTPException(status_code=400, detail="教室鑰匙不需另外借用，每間教室都有配備鑰匙")
                unusable = await unusable_item_counts(cur)
                for item in chosen_items:
                    await cur.execute("""
                        SELECT COALESCE(SUM(bi.quantity), 0) AS reserved
                        FROM booking_items bi JOIN bookings b ON b.id = bi.booking_id
                        WHERE bi.item_id = %s AND b.id <> %s AND b.booking_date = %s
                          AND b.start_time < %s AND b.end_time > %s
                          AND b.status IN ('pending', 'approved') AND b.checked_out_at IS NULL
                    """, (item["id"], booking_id, booking_date, end_time, start_time))
                    reserved = (await cur.fetchone())["reserved"]
                    if quantities[item["id"]] > item["total_quantity"] - unusable.get(item["id"], 0) - reserved:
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
