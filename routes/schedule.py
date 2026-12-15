# 模組三：志願排課
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from db import getDB
from urllib.parse import urlencode

from routes.auth import get_current_user, csrf_token, check_csrf

router = APIRouter()
templates = Jinja2Templates(directory="templates")

# 排課功能只開放老師與管理員
ALLOWED_ROLES = ("teacher", "admin")


# =====================================
# 共用工具
# =====================================

NOT_LOGGED_IN = "權限不足，請先登入。"
WRONG_ROLE = "權限不足，只有老師與管理員可以使用排課功能。"
ADMIN_ONLY = "權限不足，只有管理員可以使用這個功能。"


def login_url(next_path: str = "/schedule/") -> str:
	return "/login?" + urlencode({"next": next_path})


def check_access(request: Request, admin_only: bool = False):
	"""檢查是否可以使用排課功能（admin_only=True 時只限管理員）。
	還沒登入就直接轉到登入頁；已登入但身分不符，則回傳會跳出提示視窗的畫面。"""
	user = get_current_user(request)
	roles = ("admin",) if admin_only else ALLOWED_ROLES
	if user and user.get("role") in roles:
		return user, None
	if not user:
		# 直接開網址（GET）登入後回到同一頁；表單送出（POST）則回排課首頁
		back = request.url.path
		if request.method == "GET" and request.url.query:
			back += "?" + request.url.query
		return None, RedirectResponse(login_url(back if request.method == "GET" else "/schedule/"), status_code=303)
	response = templates.TemplateResponse(
		request,
		"schedule/need_login.html",
		{"user": user, "message": ADMIN_ONLY if admin_only else WRONG_ROLE, "target": "/schedule/"},
		status_code=403,
	)
	return user, response


def render(request: Request, name: str, context: dict, status_code: int = 200):
	"""每個排課頁面都需要的共用資料：登入者、CSRF、一次性提示訊息。"""
	context.setdefault("user", get_current_user(request))
	context.setdefault("csrf_token", csrf_token(request))
	context.setdefault("today", date.today().isoformat())
	context.setdefault("flash", request.session.pop("schedule_flash", None))
	return templates.TemplateResponse(request, f"schedule/{name}", context, status_code=status_code)


def set_flash(request: Request, message: str, kind: str = "success", details: list | None = None):
	request.session["schedule_flash"] = {"message": message, "kind": kind, "details": details or []}


async def get_course_checked(conn, course_id: int, user: dict):
	"""取得課程並檢查權限：管理員可看全部，老師只能看自己的課。"""
	cursor = await conn.execute(
		"""
		SELECT c.id, c.name, c.teacher_id, u.username AS teacher_name
		FROM courses c
		LEFT JOIN users u ON u.id = c.teacher_id
		WHERE c.id = %s
		""",
		(course_id,),
	)
	course = await cursor.fetchone()
	if not course:
		raise HTTPException(status_code=404, detail="找不到這門課程")
	if user["role"] != "admin" and course["teacher_id"] != user["id"]:
		raise HTTPException(status_code=403, detail="只能管理自己的課程")
	return course


async def get_slot_checked(conn, slot_id: int, user: dict):
	"""取得時段，並用所屬課程檢查權限。"""
	cursor = await conn.execute("SELECT * FROM course_schedules WHERE id = %s", (slot_id,))
	slot = await cursor.fetchone()
	if not slot:
		raise HTTPException(status_code=404, detail="找不到這個時段")
	course = await get_course_checked(conn, slot["course_id"], user)
	return slot, course


async def list_rooms(conn):
	cursor = await conn.execute("SELECT id, code, name FROM rooms ORDER BY code")
	return await cursor.fetchall()


async def list_teachers(conn):
	cursor = await conn.execute(
		"SELECT id, username FROM users WHERE role = 'teacher' AND status = 'approved' ORDER BY username"
	)
	return await cursor.fetchall()


async def find_conflicts(conn, teacher_id, room_id, schedule_date, start_time, end_time, exclude_slot_id=None):
	"""找出同一天、時間重疊，且「同教室」或「同老師」的其他時段。"""
	cursor = await conn.execute(
		"""
		SELECT s.id, s.schedule_date, s.start_time, s.end_time,
		       c.name AS course_name, u.username AS teacher_name,
		       r.code AS room_code,
		       (s.room_id = %(room_id)s) AS same_room,
		       (c.teacher_id IS NOT NULL AND c.teacher_id = %(teacher_id)s) AS same_teacher
		FROM course_schedules s
		JOIN courses c ON c.id = s.course_id
		JOIN rooms r ON r.id = s.room_id
		LEFT JOIN users u ON u.id = c.teacher_id
		WHERE s.schedule_date = %(date)s
		  AND s.start_time < %(end)s
		  AND %(start)s < s.end_time
		  AND (s.room_id = %(room_id)s
		       OR (c.teacher_id IS NOT NULL AND c.teacher_id = %(teacher_id)s))
		  AND s.id <> COALESCE(%(exclude)s, -1)
		ORDER BY s.start_time
		""",
		{
			"room_id": room_id,
			"teacher_id": teacher_id,
			"date": schedule_date,
			"start": start_time,
			"end": end_time,
			"exclude": exclude_slot_id,
		},
	)
	rows = await cursor.fetchall()
	messages = []
	for row in rows:
		reasons = []
		if row["same_room"]:
			reasons.append(f"同教室 {row['room_code']}")
		if row["same_teacher"]:
			reasons.append(f"同老師 {row['teacher_name']}")
		messages.append(
			f"{row['course_name']}（{row['start_time']:%H:%M}–{row['end_time']:%H:%M}，{'、'.join(reasons)}）"
		)
	return messages


# ----- 排課 ↔ 預約借用整合：同教室、同一天、時間重疊就算撞到 -----

async def find_course_in_room(conn, room_id, day, start_time, end_time):
	"""這間教室在這個時段有沒有課；有就回傳「課名（10:00–12:00）」，沒有回傳 None。
	給模組二（routes/booking.py）在送出、修改、核准預約時使用。"""
	cursor = await conn.execute(
		"""
		SELECT c.name, s.start_time, s.end_time
		FROM course_schedules s
		JOIN courses c ON c.id = s.course_id
		WHERE s.room_id = %s AND s.schedule_date = %s
		  AND s.start_time < %s AND %s < s.end_time
		ORDER BY s.start_time
		LIMIT 1
		""",
		(room_id, day, end_time, start_time),
	)
	row = await cursor.fetchone()
	if row is None:
		return None
	return f"{row['name']}（{row['start_time']:%H:%M}–{row['end_time']:%H:%M}）"


async def list_room_courses(conn, room_id, start: date, end: date):
	"""這間教室在 start～end（都包含）的上課時段，給預約頁的週借用狀況顯示。"""
	cursor = await conn.execute(
		"""
		SELECT s.schedule_date, s.start_time, s.end_time, c.name AS course_name
		FROM course_schedules s
		JOIN courses c ON c.id = s.course_id
		WHERE s.room_id = %s AND s.schedule_date BETWEEN %s AND %s
		ORDER BY s.schedule_date, s.start_time
		""",
		(room_id, start, end),
	)
	return await cursor.fetchall()


async def find_booking_conflicts(conn, room_id, schedule_date, start_time, end_time):
	"""排課時段撞到哪些「已核准」的預約。待審核的不算，因為撞課後管理員也無法核准。"""
	cursor = await conn.execute(
		"""
		SELECT b.start_time, b.end_time, r.code AS room_code
		FROM bookings b
		JOIN rooms r ON r.id = b.room_id
		WHERE b.room_id = %s AND b.booking_date = %s AND b.status = 'approved'
		  AND b.start_time < %s AND %s < b.end_time
		ORDER BY b.start_time
		""",
		(room_id, schedule_date, end_time, start_time),
	)
	return [
		f"已核准的教室預約（{row['start_time']:%H:%M}–{row['end_time']:%H:%M}，同教室 {row['room_code']}）"
		for row in await cursor.fetchall()
	]


def slot_rule_error(new_date, start, end, old_date=None):
	"""排課規則：08:00–21:00、以半小時為單位、不能排到過去（沒改日期的舊時段除外）。"""
	if start >= end:
		return "結束時間必須晚於開始時間，而且課程不能跨日。"
	if start < time(8) or end > time(21):
		return "只能排 08:00 到 21:00 之間的時間。"
	if start.minute % 30 or end.minute % 30:
		return "時間請以半小時為單位，例如 09:00 或 09:30。"
	if new_date < date.today() and new_date != old_date:
		return "不能排到過去的日期。"
	return ""


def parse_slot_form(form, old_date=None):
	"""把表單轉成正確型別；有錯就回傳錯誤訊息。old_date 是修改前的日期。"""
	values = {
		"schedule_date": str(form.get("schedule_date", "")).strip(),
		"start_time": str(form.get("start_time", "")).strip(),
		"end_time": str(form.get("end_time", "")).strip(),
		"room_id": str(form.get("room_id", "")).strip(),
	}
	try:
		parsed = {
			"schedule_date": date.fromisoformat(values["schedule_date"]),
			"start_time": datetime.strptime(values["start_time"][:5], "%H:%M").time(),
			"end_time": datetime.strptime(values["end_time"][:5], "%H:%M").time(),
			"room_id": int(values["room_id"]),
		}
	except ValueError:
		return values, None, "請完整填寫日期、開始時間、結束時間與教室。"
	error = slot_rule_error(parsed["schedule_date"], parsed["start_time"], parsed["end_time"], old_date)
	if error:
		return values, None, error
	return values, parsed, ""


async def parse_teacher_id(conn, form, user):
	"""老師建立的課一定是自己的；管理員可指派老師或先不指派。"""
	if user["role"] != "admin":
		return user["id"], ""
	raw = str(form.get("teacher_id", "")).strip()
	if not raw:
		return None, ""
	try:
		teacher_id = int(raw)
	except ValueError:
		return None, "授課老師選擇錯誤。"
	teachers = await list_teachers(conn)
	if teacher_id not in {t["id"] for t in teachers}:
		return None, "授課老師必須是已核准的老師帳號。"
	return teacher_id, ""


async def has_duplicate_name(conn, name, teacher_id, exclude_course_id=None):
	"""同一位老師（或同為未指派）不能有同名課程；忽略英文大小寫。"""
	cursor = await conn.execute(
		"""
		SELECT 1 FROM courses
		WHERE LOWER(name) = LOWER(%s)
		  AND teacher_id IS NOT DISTINCT FROM %s
		  AND (%s::int IS NULL OR id <> %s)
		LIMIT 1
		""",
		(name, teacher_id, exclude_course_id, exclude_course_id),
	)
	return await cursor.fetchone() is not None


# =====================================
# 1. 我的課程清單
# =====================================

@router.get("/")
async def index(request: Request, conn=Depends(getDB)):
	user = get_current_user(request)
	if not user:
		return RedirectResponse(login_url("/schedule/"), status_code=303)
	if user.get("role") not in ALLOWED_ROLES:
		# 一般使用者也正常顯示頁面；按下任何操作時才跳出提示
		return render(request, "index.html", {
			"courses": [],
			"denied_message": WRONG_ROLE,
		})

	# 管理員看全部課程；老師只看自己的
	where = "" if user["role"] == "admin" else "WHERE c.teacher_id = %(uid)s"
	cursor = await conn.execute(
		f"""
		SELECT c.id, c.name, u.username AS teacher_name,
		       COUNT(s.id) AS slot_count,
		       MIN(s.schedule_date) FILTER (WHERE s.schedule_date >= CURRENT_DATE) AS next_date
		FROM courses c
		LEFT JOIN users u ON u.id = c.teacher_id
		LEFT JOIN course_schedules s ON s.course_id = c.id
		{where}
		GROUP BY c.id, u.username
		ORDER BY c.id DESC
		""",
		{"uid": user["id"]},
	)
	courses = await cursor.fetchall()
	course_ids = {c["id"] for c in courses}

	# 上方統計：本週（週一～週日）時段數、時間衝突數（老師只算跟自己課程有關的）
	today = date.today()
	monday = today - timedelta(days=today.weekday())
	cursor = await conn.execute(
		"SELECT course_id FROM course_schedules WHERE schedule_date >= %s AND schedule_date < %s",
		(monday, monday + timedelta(days=7)),
	)
	week_slots = sum(1 for row in await cursor.fetchall() if row["course_id"] in course_ids)
	pairs = [p for p in await list_conflict_pairs(conn)
	         if p["a_course_id"] in course_ids or p["b_course_id"] in course_ids]
	booking_pairs = [p for p in await list_booking_conflicts(conn) if p["course_id"] in course_ids]
	conflict_course_ids = {cid for p in pairs for cid in (p["a_course_id"], p["b_course_id"])}
	conflict_course_ids.update(p["course_id"] for p in booking_pairs)

	return render(request, "index.html", {
		"courses": courses,
		"week_slots": week_slots,
		"conflict_count": len(pairs) + len(booking_pairs),
		"conflict_course_ids": conflict_course_ids,
	})


# =====================================
# 2. 新增 / 修改 / 刪除課程
# =====================================

@router.get("/courses/new")
async def new_course_page(request: Request, conn=Depends(getDB)):
	user, denied = check_access(request)
	if denied:
		return denied
	teachers = await list_teachers(conn) if user["role"] == "admin" else []
	return render(request, "course_form.html", {"course": None, "teachers": teachers, "values": {}, "error": ""})


@router.post("/courses/new")
async def create_course(request: Request, conn=Depends(getDB)):
	user, denied = check_access(request)
	if denied:
		return denied
	form = await request.form()
	check_csrf(request, str(form.get("csrf_token", "")))

	name = str(form.get("name", "")).strip()
	teacher_id, error = await parse_teacher_id(conn, form, user)
	if not error and not name:
		error = "課程名稱不能空白。"
	if not error and len(name) > 100:
		error = "課程名稱最多 100 個字。"
	if not error and await has_duplicate_name(conn, name, teacher_id):
		error = f"已經有同名課程「{name}」，請換一個名稱。"
	if error:
		teachers = await list_teachers(conn) if user["role"] == "admin" else []
		values = {"name": name, "teacher_id": teacher_id}
		return render(request, "course_form.html",
			{"course": None, "teachers": teachers, "values": values, "error": error}, 400)

	cursor = await conn.execute(
		"INSERT INTO courses (name, teacher_id) VALUES (%s, %s) RETURNING id",
		(name, teacher_id),
	)
	course = await cursor.fetchone()
	await conn.commit()
	set_flash(request, f"已新增課程「{name}」，接著新增上課時段。")
	return RedirectResponse(f"/schedule/courses/{course['id']}", status_code=303)


@router.get("/courses/{course_id}")
async def course_detail(request: Request, course_id: int, conn=Depends(getDB)):
	user, denied = check_access(request)
	if denied:
		return denied
	course = await get_course_checked(conn, course_id, user)
	cursor = await conn.execute(
		"""
		SELECT s.id, s.schedule_date, s.start_time, s.end_time, r.code AS room_code, r.name AS room_name
		FROM course_schedules s
		JOIN rooms r ON r.id = s.room_id
		WHERE s.course_id = %s
		ORDER BY s.schedule_date, s.start_time
		""",
		(course_id,),
	)
	slots = await cursor.fetchall()
	return render(request, "course_detail.html", {"course": course, "slots": slots})


@router.get("/courses/{course_id}/edit")
async def edit_course_page(request: Request, course_id: int, conn=Depends(getDB)):
	user, denied = check_access(request)
	if denied:
		return denied
	course = await get_course_checked(conn, course_id, user)
	teachers = await list_teachers(conn) if user["role"] == "admin" else []
	values = {"name": course["name"], "teacher_id": course["teacher_id"]}
	return render(request, "course_form.html", {"course": course, "teachers": teachers, "values": values, "error": ""})


@router.post("/courses/{course_id}/edit")
async def update_course(request: Request, course_id: int, conn=Depends(getDB)):
	user, denied = check_access(request)
	if denied:
		return denied
	course = await get_course_checked(conn, course_id, user)
	form = await request.form()
	check_csrf(request, str(form.get("csrf_token", "")))

	name = str(form.get("name", "")).strip()
	if user["role"] == "admin":
		teacher_id, error = await parse_teacher_id(conn, form, user)
	else:
		teacher_id, error = course["teacher_id"], ""   # 老師不能把課轉給別人
	if not error and not name:
		error = "課程名稱不能空白。"
	if not error and len(name) > 100:
		error = "課程名稱最多 100 個字。"
	changed = name.lower() != course["name"].lower() or teacher_id != course["teacher_id"]
	if not error and changed and await has_duplicate_name(conn, name, teacher_id, course_id):
		error = f"已經有同名課程「{name}」，請換一個名稱。"
	if error:
		teachers = await list_teachers(conn) if user["role"] == "admin" else []
		values = {"name": name, "teacher_id": teacher_id}
		return render(request, "course_form.html",
			{"course": course, "teachers": teachers, "values": values, "error": error}, 400)

	await conn.execute(
		"UPDATE courses SET name = %s, teacher_id = %s WHERE id = %s",
		(name, teacher_id, course_id),
	)
	await conn.commit()
	set_flash(request, "課程已更新。")
	return RedirectResponse(f"/schedule/courses/{course_id}", status_code=303)


@router.post("/courses/{course_id}/delete")
async def delete_course(request: Request, course_id: int, conn=Depends(getDB)):
	user, denied = check_access(request)
	if denied:
		return denied
	course = await get_course_checked(conn, course_id, user)
	form = await request.form()
	check_csrf(request, str(form.get("csrf_token", "")))

	# course_schedules 設定 ON DELETE CASCADE，時段會一起刪除
	await conn.execute("DELETE FROM courses WHERE id = %s", (course_id,))
	await conn.commit()
	set_flash(request, f"已刪除課程「{course['name']}」及其所有時段。")
	return RedirectResponse("/schedule/", status_code=303)


# =====================================
# 3. 新增 / 修改 / 刪除上課時段
# =====================================

@router.get("/courses/{course_id}/slots/new")
async def new_slot_page(request: Request, course_id: int, conn=Depends(getDB)):
	user, denied = check_access(request)
	if denied:
		return denied
	course = await get_course_checked(conn, course_id, user)
	return render(request, "slot_form.html",
		{"course": course, "slot": None, "rooms": await list_rooms(conn), "values": {}, "error": ""})


@router.post("/courses/{course_id}/slots/new")
async def create_slot(request: Request, course_id: int, conn=Depends(getDB)):
	user, denied = check_access(request)
	if denied:
		return denied
	course = await get_course_checked(conn, course_id, user)
	form = await request.form()
	check_csrf(request, str(form.get("csrf_token", "")))

	values, data, error = parse_slot_form(form)
	if not error and data["room_id"] not in {r["id"] for r in await list_rooms(conn)}:
		error = "請選擇有效的教室。"
	if error:
		return render(request, "slot_form.html",
			{"course": course, "slot": None, "rooms": await list_rooms(conn), "values": values, "error": error}, 400)

	# 志願排課：撞課仍可存檔，但提醒使用者；最後由管理員在衝突清單處理
	conflicts = await find_conflicts(conn, course["teacher_id"], data["room_id"],
		data["schedule_date"], data["start_time"], data["end_time"])
	conflicts += await find_booking_conflicts(conn, data["room_id"],
		data["schedule_date"], data["start_time"], data["end_time"])
	await conn.execute(
		"""
		INSERT INTO course_schedules (course_id, room_id, schedule_date, start_time, end_time)
		VALUES (%s, %s, %s, %s, %s)
		""",
		(course_id, data["room_id"], data["schedule_date"], data["start_time"], data["end_time"]),
	)
	await conn.commit()
	if conflicts:
		set_flash(request, "時段已新增，但有以下時間衝突：", "warning", conflicts)
	else:
		set_flash(request, "時段已新增。")
	return RedirectResponse(f"/schedule/courses/{course_id}", status_code=303)


@router.get("/slots/{slot_id}/edit")
async def edit_slot_page(request: Request, slot_id: int, conn=Depends(getDB)):
	user, denied = check_access(request)
	if denied:
		return denied
	slot, course = await get_slot_checked(conn, slot_id, user)
	values = {
		"schedule_date": slot["schedule_date"].isoformat(),
		"start_time": slot["start_time"].strftime("%H:%M"),
		"end_time": slot["end_time"].strftime("%H:%M"),
		"room_id": str(slot["room_id"]),
	}
	return render(request, "slot_form.html",
		{"course": course, "slot": slot, "rooms": await list_rooms(conn), "values": values, "error": ""})


@router.post("/slots/{slot_id}/edit")
async def update_slot(request: Request, slot_id: int, conn=Depends(getDB)):
	user, denied = check_access(request)
	if denied:
		return denied
	slot, course = await get_slot_checked(conn, slot_id, user)
	form = await request.form()
	check_csrf(request, str(form.get("csrf_token", "")))

	values, data, error = parse_slot_form(form, old_date=slot["schedule_date"])
	if not error and data["room_id"] not in {r["id"] for r in await list_rooms(conn)}:
		error = "請選擇有效的教室。"
	if error:
		return render(request, "slot_form.html",
			{"course": course, "slot": slot, "rooms": await list_rooms(conn), "values": values, "error": error}, 400)

	conflicts = await find_conflicts(conn, course["teacher_id"], data["room_id"],
		data["schedule_date"], data["start_time"], data["end_time"], exclude_slot_id=slot_id)
	conflicts += await find_booking_conflicts(conn, data["room_id"],
		data["schedule_date"], data["start_time"], data["end_time"])
	await conn.execute(
		"""
		UPDATE course_schedules
		SET room_id = %s, schedule_date = %s, start_time = %s, end_time = %s
		WHERE id = %s
		""",
		(data["room_id"], data["schedule_date"], data["start_time"], data["end_time"], slot_id),
	)
	await conn.commit()
	if conflicts:
		set_flash(request, "時段已更新，但有以下時間衝突：", "warning", conflicts)
	else:
		set_flash(request, "時段已更新。")
	return RedirectResponse(f"/schedule/courses/{course['id']}", status_code=303)


@router.post("/slots/{slot_id}/delete")
async def delete_slot(request: Request, slot_id: int, conn=Depends(getDB)):
	user, denied = check_access(request)
	if denied:
		return denied
	slot, course = await get_slot_checked(conn, slot_id, user)
	form = await request.form()
	check_csrf(request, str(form.get("csrf_token", "")))

	await conn.execute("DELETE FROM course_schedules WHERE id = %s", (slot_id,))
	await conn.commit()
	set_flash(request, "時段已刪除。")
	return RedirectResponse(f"/schedule/courses/{course['id']}", status_code=303)


# =====================================
# 4. 管理員：衝突清單
# =====================================

async def list_conflict_pairs(conn, start: date | None = None, end: date | None = None):
	"""列出所有互相衝突的兩個時段：同一天、時間重疊，且同教室或同老師。
	start / end 有給時只找該日期範圍（含 start、不含 end）。"""
	cursor = await conn.execute(
		"""
		SELECT a.schedule_date,
		       a.id AS a_id, a.start_time AS a_start, a.end_time AS a_end,
		       ca.id AS a_course_id, ca.name AS a_course, ua.username AS a_teacher, ra.code AS a_room,
		       b.id AS b_id, b.start_time AS b_start, b.end_time AS b_end,
		       cb.id AS b_course_id, cb.name AS b_course, ub.username AS b_teacher, rb.code AS b_room,
		       (a.room_id = b.room_id) AS same_room,
		       (ca.teacher_id IS NOT NULL AND ca.teacher_id = cb.teacher_id) AS same_teacher
		FROM course_schedules a
		JOIN course_schedules b
		  ON a.id < b.id                          -- 每組衝突只列一次
		 AND a.schedule_date = b.schedule_date
		 AND a.start_time < b.end_time
		 AND b.start_time < a.end_time
		JOIN courses ca ON ca.id = a.course_id
		JOIN courses cb ON cb.id = b.course_id
		JOIN rooms ra ON ra.id = a.room_id
		JOIN rooms rb ON rb.id = b.room_id
		LEFT JOIN users ua ON ua.id = ca.teacher_id
		LEFT JOIN users ub ON ub.id = cb.teacher_id
		WHERE (a.room_id = b.room_id
		       OR (ca.teacher_id IS NOT NULL AND ca.teacher_id = cb.teacher_id))
		  AND (%(start)s::date IS NULL OR a.schedule_date >= %(start)s::date)
		  AND (%(end)s::date IS NULL OR a.schedule_date < %(end)s::date)
		ORDER BY a.schedule_date, a.start_time, b.start_time
		""",
		{"start": start, "end": end},
	)
	return await cursor.fetchall()


async def list_booking_conflicts(conn, start: date | None = None, end: date | None = None):
	"""列出撞到「已核准預約」的上課時段。日期範圍的用法和 list_conflict_pairs 一樣。"""
	cursor = await conn.execute(
		"""
		SELECT s.id AS slot_id, s.schedule_date, s.start_time, s.end_time,
		       c.id AS course_id, c.name AS course_name, t.username AS teacher_name,
		       r.code AS room_code,
		       b.id AS booking_id, b.start_time AS booking_start, b.end_time AS booking_end,
		       bu.username AS booking_user
		FROM course_schedules s
		JOIN bookings b
		  ON b.room_id = s.room_id
		 AND b.booking_date = s.schedule_date
		 AND b.start_time < s.end_time
		 AND s.start_time < b.end_time
		 AND b.status = 'approved'
		JOIN courses c ON c.id = s.course_id
		JOIN rooms r ON r.id = s.room_id
		JOIN users bu ON bu.id = b.user_id
		LEFT JOIN users t ON t.id = c.teacher_id
		WHERE (%(start)s::date IS NULL OR s.schedule_date >= %(start)s::date)
		  AND (%(end)s::date IS NULL OR s.schedule_date < %(end)s::date)
		ORDER BY s.schedule_date, s.start_time, b.start_time
		""",
		{"start": start, "end": end},
	)
	return await cursor.fetchall()


@router.get("/conflicts")
async def conflicts_page(request: Request, conn=Depends(getDB)):
	user, denied = check_access(request, admin_only=True)
	if denied:
		return denied
	pairs = await list_conflict_pairs(conn)
	return render(request, "conflicts.html", {
		"pairs": pairs,
		"booking_pairs": await list_booking_conflicts(conn),
	})


# =====================================
# 5. 管理員：週日曆（FullCalendar）與拖拉改時間
# =====================================

def api_admin(request: Request):
	"""給日曆 JS 呼叫的 API：沒權限回 JSON，讓前端顯示訊息。"""
	user = get_current_user(request)
	if not user:
		raise HTTPException(status_code=401, detail=NOT_LOGGED_IN)
	if user.get("role") != "admin":
		raise HTTPException(status_code=403, detail=ADMIN_ONLY)
	return user


@router.get("/calendar")
async def calendar_page(request: Request, conn=Depends(getDB)):
	user, denied = check_access(request, admin_only=True)
	if denied:
		return denied
	# ?date=2026-12-15 可以直接跳到那一週（衝突清單的連結會用到）
	initial_date = request.query_params.get("date", "")
	try:
		initial_date = date.fromisoformat(initial_date).isoformat()
	except ValueError:
		initial_date = ""
	return render(request, "calendar.html", {
		"rooms": await list_rooms(conn),
		"teachers": await list_teachers(conn),
		"initial_date": initial_date,
		"pairs": await list_conflict_pairs(conn),
		"booking_pairs": await list_booking_conflicts(conn),
	})


@router.get("/api/events")
async def calendar_events(
	request: Request,
	start: str,
	end: str,
	room_id: int | None = None,
	teacher_id: int | None = None,
	conn=Depends(getDB),
):
	"""FullCalendar 換週時會帶 start / end 來查詢這段期間的所有時段。"""
	api_admin(request)
	try:
		start_date = date.fromisoformat(start[:10])
		end_date = date.fromisoformat(end[:10])
	except ValueError:
		raise HTTPException(status_code=400, detail="日期格式錯誤")

	cursor = await conn.execute(
		"""
		SELECT s.id, s.schedule_date, s.start_time, s.end_time,
		       c.id AS course_id, c.name AS course_name,
		       u.username AS teacher_name, r.code AS room_code
		FROM course_schedules s
		JOIN courses c ON c.id = s.course_id
		JOIN rooms r ON r.id = s.room_id
		LEFT JOIN users u ON u.id = c.teacher_id
		WHERE s.schedule_date >= %(start)s AND s.schedule_date < %(end)s
		  AND (%(room)s::int IS NULL OR s.room_id = %(room)s::int)
		  AND (%(teacher)s::int IS NULL OR c.teacher_id = %(teacher)s::int)
		ORDER BY s.schedule_date, s.start_time
		""",
		{"start": start_date, "end": end_date, "room": room_id, "teacher": teacher_id},
	)
	slots = await cursor.fetchall()

	# 有衝突的時段標成紅色
	conflict_ids = set()
	for pair in await list_conflict_pairs(conn, start_date, end_date):
		conflict_ids.update((pair["a_id"], pair["b_id"]))
	for pair in await list_booking_conflicts(conn, start_date, end_date):
		conflict_ids.add(pair["slot_id"])

	return [
		{
			"id": s["id"],
			"title": f"{s['course_name']}｜{s['room_code']}｜{s['teacher_name'] or '未指派'}",
			"start": f"{s['schedule_date'].isoformat()}T{s['start_time'].strftime('%H:%M')}",
			"end": f"{s['schedule_date'].isoformat()}T{s['end_time'].strftime('%H:%M')}",
			"color": "#b8472f" if s["id"] in conflict_ids else "#2f6b57",
			"extendedProps": {"courseId": s["course_id"], "conflict": s["id"] in conflict_ids},
		}
		for s in slots
	]


@router.patch("/api/slots/{slot_id}")
async def move_slot(request: Request, slot_id: int, conn=Depends(getDB)):
	"""在日曆上拖拉或拉長課程後，更新日期與時間。"""
	user = api_admin(request)
	check_csrf(request, request.headers.get("X-CSRF-Token", ""))
	try:
		body = await request.json()
		new_date = date.fromisoformat(str(body["date"]))
		new_start = datetime.strptime(str(body["start_time"])[:5], "%H:%M").time()
		new_end = datetime.strptime(str(body["end_time"])[:5], "%H:%M").time()
	except (ValueError, KeyError, TypeError):
		raise HTTPException(status_code=400, detail="日期或時間格式錯誤")
	slot, course = await get_slot_checked(conn, slot_id, user)
	error = slot_rule_error(new_date, new_start, new_end, slot["schedule_date"])
	if error:
		raise HTTPException(status_code=400, detail=error)
	conflicts = await find_conflicts(conn, course["teacher_id"], slot["room_id"],
		new_date, new_start, new_end, exclude_slot_id=slot_id)
	conflicts += await find_booking_conflicts(conn, slot["room_id"], new_date, new_start, new_end)
	await conn.execute(
		"UPDATE course_schedules SET schedule_date = %s, start_time = %s, end_time = %s WHERE id = %s",
		(new_date, new_start, new_end, slot_id),
	)
	await conn.commit()
	return JSONResponse({"ok": True, "conflicts": conflicts})
