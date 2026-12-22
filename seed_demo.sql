-- seed_demo.sql：展示／測試用資料（帳號、課程、排課、預約）
-- 要先執行 schema.sql（建資料表、教室、物品），再執行這個檔案。
-- 執行方式（擇一）：
--   python init_db.py --demo
--   psql -U postgres -d se_final -f seed_demo.sql
--
-- 日期都以「執行當天」計算，所以不管哪天匯入，排課和預約都在當週附近。
-- 可重複執行：帳號已存在就跳過；課程「軟體工程」（teacher1）已存在就不再新增課程與預約。
-- 密碼都是公開的測試密碼，只能用在本機。


-- ============================================================
-- 1. 測試帳號（與 demo_accounts.py 相同，密碼 = 帳號 + 123）
--    雜湊由 pwdlib（argon2）產生，所以不用先啟動網站也能登入。
--    newuser 是「待審核」帳號，用來測試管理員的帳號審核。
-- ============================================================
INSERT INTO users (username, password_hash, role, status) VALUES
    ('admin',    '$argon2id$v=19$m=65536,t=3,p=4$gvp0OJ2yRlD1EuSmxkKNIQ$Xe+5dBmCBu19gF62L5xB/wvALBQWTAZ2ELA5pBL8wGU', 'admin',   'approved'),
    ('teacher1', '$argon2id$v=19$m=65536,t=3,p=4$lVkCK24b/gg9/bLQB61ASQ$FxV0J5eGHpCtqflkPr8ZdhIpOA4IdTmRliNE/yNm2PI', 'teacher', 'approved'),
    ('teacher2', '$argon2id$v=19$m=65536,t=3,p=4$gc0KTlULXOfvOEQjXLmx1w$Yto6srRZTX3HgA5RGLJe36P4FItXdu1oEHTyXMRde6I', 'teacher', 'approved'),
    ('user1',    '$argon2id$v=19$m=65536,t=3,p=4$W5MJHHRNLY4e4FVrYQeX2g$9s5ouB2z0lTLLjsa+6JGVyaJuBR/PAMv+apYjkihq2A', 'user',    'approved'),
    ('newuser',  '$argon2id$v=19$m=65536,t=3,p=4$3zgO9zXRzjf/Rx1EmF0JSQ$e7TcCCLNjqeGvfMq8C0RaprSmBN003aV43cLKS3uEAs', 'user',    'pending')
ON CONFLICT (username) DO NOTHING;


DO $$
DECLARE
    wk   DATE := date_trunc('week', CURRENT_DATE)::date;   -- 本週一
    t1   INT  := (SELECT id FROM users WHERE username = 'teacher1');
    t2   INT  := (SELECT id FROM users WHERE username = 'teacher2');
    u1   INT  := (SELECT id FROM users WHERE username = 'user1');
    pen  INT  := (SELECT id FROM items WHERE name = '投影筆');
    nb   INT  := (SELECT id FROM items WHERE name = '筆電');
    b    INT;
BEGIN
    IF EXISTS (SELECT 1 FROM courses WHERE name = '軟體工程' AND teacher_id = t1) THEN
        RAISE NOTICE '展示資料已匯入過，跳過課程與預約';
        RETURN;
    END IF;

    -- ========================================================
    -- 2. 模組三：課程與排課（從本週起 16 週，與網站排課規則相同）
    --    day：0=週一；step：1=每週、2=隔週
    -- ========================================================
    CREATE TEMP TABLE seed_courses (name TEXT, teacher INT, room TEXT, day INT, st TIME, et TIME, step INT) ON COMMIT DROP;
    INSERT INTO seed_courses VALUES
        ('軟體工程',       t1,   '管203', 0, '09:00', '12:00', 1),
        ('資料庫系統',     t1,   '管204', 2, '13:00', '16:00', 1),
        ('資訊管理導論',   t1,   '管206', 2, '14:00', '16:00', 1),  -- 與「資料庫系統」同老師、時間重疊 → 老師衝突
        ('管理學',         t2,   '管305', 1, '10:00', '12:00', 1),  -- 下週二撞到一筆已核准預約 → 預約衝突
        ('統計學',         t2,   '管203', 3, '14:00', '17:00', 2),  -- 隔週上課
        ('經濟學',         t2,   '管203', 0, '10:00', '12:00', 1),  -- 與「軟體工程」同教室、時間重疊 → 教室衝突
        ('專題討論',       NULL, '管212', 4, '09:00', '11:00', 1);  -- 還沒指派老師

    INSERT INTO courses (name, teacher_id)
    SELECT name, teacher FROM seed_courses;

    INSERT INTO course_schedules (course_id, room_id, schedule_date, start_time, end_time)
    SELECT co.id, r.id, wk + s.day + n * 7, s.st, s.et
    FROM seed_courses s
    JOIN courses co ON co.name = s.name AND co.teacher_id IS NOT DISTINCT FROM s.teacher
    JOIN rooms r ON r.code = s.room
    CROSS JOIN generate_series(0, 15) AS n
    WHERE n % s.step = 0;

    -- ========================================================
    -- 3. 模組二：預約與借用物品（user1，各種狀態各一筆）
    -- ========================================================
    -- 待審核：三天後
    INSERT INTO bookings (user_id, room_id, booking_date, start_time, end_time, status, applicant_student_id, applicant_name)
    VALUES (u1, (SELECT id FROM rooms WHERE code = '管312'), CURRENT_DATE + 3, '14:00', '16:00', 'pending', '111213001', '王小明')
    RETURNING id INTO b;
    INSERT INTO booking_items (booking_id, item_id, quantity) VALUES (b, pen, 1);

    -- 已核准、待領取：五天後
    INSERT INTO bookings (user_id, room_id, booking_date, start_time, end_time, status, review_comment, applicant_student_id, applicant_name)
    VALUES (u1, (SELECT id FROM rooms WHERE code = '管316'), CURRENT_DATE + 5, '10:00', '12:00', 'approved', '核准', '111213001', '王小明')
    RETURNING id INTO b;
    INSERT INTO booking_items (booking_id, item_id, quantity) VALUES (b, nb, 2);

    -- 已核准、今天要借出
    INSERT INTO bookings (user_id, room_id, booking_date, start_time, end_time, status, review_comment, applicant_student_id, applicant_name)
    VALUES (u1, (SELECT id FROM rooms WHERE code = '管320'), CURRENT_DATE, '18:00', '20:00', 'approved', '核准', '111213001', '王小明')
    RETURNING id INTO b;
    INSERT INTO booking_items (booking_id, item_id, quantity) VALUES (b, pen, 1);

    -- 已借出、逾期未還：昨天
    INSERT INTO bookings (user_id, room_id, booking_date, start_time, end_time, status, review_comment,
                          applicant_student_id, applicant_name, checked_out_at, checkout_student_id)
    VALUES (u1, (SELECT id FROM rooms WHERE code = '管328'), CURRENT_DATE - 1, '13:00', '15:00', 'approved', '核准',
            '111213001', '王小明', (CURRENT_DATE - 1) + TIME '12:50', '111213001')
    RETURNING id INTO b;
    INSERT INTO booking_items (booking_id, item_id, quantity, checked_out_at)
    VALUES (b, nb, 1, (CURRENT_DATE - 1) + TIME '12:50');

    -- 已歸還、物品正常：三天前
    INSERT INTO bookings (user_id, room_id, booking_date, start_time, end_time, status, review_comment,
                          applicant_student_id, applicant_name, checked_out_at, checkout_student_id, returned_at, return_student_id)
    VALUES (u1, (SELECT id FROM rooms WHERE code = '管329'), CURRENT_DATE - 3, '09:00', '11:00', 'approved', '核准',
            '111213001', '王小明', (CURRENT_DATE - 3) + TIME '08:55', '111213001', (CURRENT_DATE - 3) + TIME '11:05', '111213001')
    RETURNING id INTO b;
    INSERT INTO booking_items (booking_id, item_id, quantity, checked_out_at, returned_at)
    VALUES (b, pen, 1, (CURRENT_DATE - 3) + TIME '08:55', (CURRENT_DATE - 3) + TIME '11:05');

    -- 已歸還、有損壞待處理：兩天前
    INSERT INTO bookings (user_id, room_id, booking_date, start_time, end_time, status, review_comment,
                          applicant_student_id, applicant_name, checked_out_at, checkout_student_id, returned_at, return_student_id,
                          damage_note, damage_status)
    VALUES (u1, (SELECT id FROM rooms WHERE code = '管331'), CURRENT_DATE - 2, '15:00', '17:00', 'approved', '核准',
            '111213001', '王小明', (CURRENT_DATE - 2) + TIME '14:55', '111213001', (CURRENT_DATE - 2) + TIME '17:10', '111213001',
            '筆電螢幕有裂痕', 'pending')
    RETURNING id INTO b;
    INSERT INTO booking_items (booking_id, item_id, quantity, checked_out_at, returned_at, damaged_quantity)
    VALUES (b, nb, 1, (CURRENT_DATE - 2) + TIME '14:55', (CURRENT_DATE - 2) + TIME '17:10', 1);

    -- 退件：下週一，該時段有課
    INSERT INTO bookings (user_id, room_id, booking_date, start_time, end_time, status, review_comment, applicant_student_id, applicant_name)
    VALUES (u1, (SELECT id FROM rooms WHERE code = '管203'), wk + 7, '09:00', '11:00', 'rejected', '該時段已排課（軟體工程）', '111213001', '王小明');

    -- 已取消：六天後
    INSERT INTO bookings (user_id, room_id, booking_date, start_time, end_time, status, applicant_student_id, applicant_name)
    VALUES (u1, (SELECT id FROM rooms WHERE code = '管210'), CURRENT_DATE + 6, '16:00', '18:00', 'cancelled', '111213001', '王小明');

    -- 已核准、和「管理學」下週二撞課：在排課衝突頁顯示「撞到已核准預約」
    INSERT INTO bookings (user_id, room_id, booking_date, start_time, end_time, status, review_comment, applicant_student_id, applicant_name)
    VALUES (u1, (SELECT id FROM rooms WHERE code = '管305'), wk + 8, '10:30', '11:30', 'approved', '核准（排課前已借出）', '111213001', '王小明');

    RAISE NOTICE '已匯入展示資料：7 門課程、9 筆預約';
END $$;
