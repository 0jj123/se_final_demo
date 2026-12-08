-- schema.sql（團隊共用資料庫；修改前請先在群組告知）
-- 執行方式：psql -U postgres -d se_final -f schema.sql
-- 結構順序：共用資料表 → 模組一 → 模組二 → 模組三
-- 模組二的資料表、借用物品、教室測試資料皆集中在「模組二」區塊。
-- 不包含使用者帳號與密碼雜湊，也不包含目前為空的預約測試紀錄。


-- ============================================================
-- 共用：使用者、教室基本資料表
-- ============================================================
CREATE TABLE IF NOT EXISTS users (
    id            SERIAL PRIMARY KEY,
    username      VARCHAR(50) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role          VARCHAR(20) NOT NULL DEFAULT 'user'    CHECK (role IN ('admin', 'teacher', 'user')),
    status        VARCHAR(20) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved'))
);

-- 模組一負責增刪改，其他模組只讀（欄位待模組一確認）
CREATE TABLE IF NOT EXISTS rooms (
    id          SERIAL PRIMARY KEY,
    code        VARCHAR(20) UNIQUE NOT NULL,   -- 教室編號
    name        VARCHAR(100) NOT NULL,
    floor       INT,
    capacity    INT,
    description TEXT,
    pano_url    VARCHAR(255)                   -- 360 全景照片
);


-- ============================================================
-- 模組一：空間查詢與教室平面圖
-- ============================================================
-- 僅新增欄位，不清空、不覆蓋既有教室資料。可重複執行。
ALTER TABLE rooms
    ADD COLUMN IF NOT EXISTS map_x DOUBLE PRECISION CHECK (map_x BETWEEN 0 AND 100),
    ADD COLUMN IF NOT EXISTS map_y DOUBLE PRECISION CHECK (map_y BETWEEN 0 AND 100),
    ADD COLUMN IF NOT EXISTS map_floor INTEGER CHECK (map_floor IN (-1, 1, 2, 3, 4, 5));


-- ============================================================
-- 模組二：空間／物品預約借用（你的部分全部集中在這裡）
-- ============================================================

-- A. 預約與物品資料表
-- 1. 教室預約資料表
CREATE TABLE IF NOT EXISTS bookings (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    room_id INTEGER NOT NULL REFERENCES rooms(id),

    booking_date DATE NOT NULL,
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,

    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected')),

    review_comment TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    checked_out_at TIMESTAMP,
    returned_at TIMESTAMP,

    CHECK (start_time < end_time)
);

-- 2. 可借用物品資料表
CREATE TABLE IF NOT EXISTS items (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) UNIQUE NOT NULL,
    total_quantity INTEGER NOT NULL DEFAULT 1
        CHECK (total_quantity > 0)
);

-- 3. 預約與借用物品的關聯資料表
CREATE TABLE IF NOT EXISTS booking_items (
    id SERIAL PRIMARY KEY,
    booking_id INTEGER NOT NULL REFERENCES bookings(id),
    item_id INTEGER NOT NULL REFERENCES items(id),
    quantity INTEGER NOT NULL DEFAULT 1
        CHECK (quantity > 0),
    checked_out_at TIMESTAMP,
    returned_at TIMESTAMP,
    UNIQUE (booking_id, item_id),
    CHECK (
        returned_at IS NULL
        OR (
            checked_out_at IS NOT NULL
            AND returned_at >= checked_out_at
        )
    )
);

-- 4. 更新已經存在的預約資料表
ALTER TABLE bookings
    ADD COLUMN IF NOT EXISTS checked_out_at TIMESTAMP,
    ADD COLUMN IF NOT EXISTS returned_at TIMESTAMP;

-- B. 模組二初始化資料：教室、物品、平面圖座標
-- 包含 38 間教室、3 種物品；無預約資料（匯出時 bookings/booking_items 為空）。
-- 物品數量 5、10、5 為使用者自行設定的課堂測試數量，不代表學校實際庫存。
-- 若資料庫已有同代碼教室/同名物品，保留現有資料，不會覆寫其他組員的設定。
BEGIN;

-- 模組二物品資料：從本機 Adminer 的 items 表取得。
-- 數量為課堂測試設定，不代表學校官方設備庫存。
INSERT INTO items (name, total_quantity)
VALUES
    ('教室鑰匙', 5),
    ('投影筆', 10),
    ('筆電', 5)
ON CONFLICT (name) DO NOTHING;

-- 教室空間測試資料：38 筆，原放於 roomseed/ncnu_rooms_seed.sql。
-- 來源：https://www.ibs.ncnu.edu.tw/index.php/resources/space-classroom
-- 官網部分容量有差異、部分樓層由編碼推定，請由模組一組員確認。
-- 可查詢不等於開放線上借用；不覆蓋組員既有的教室紀錄。
INSERT INTO rooms (code, name, floor, capacity, description)
VALUES
    ('管457', '一般教室', 4, 60, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管451', '研討室', 4, 20, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管443', '一般教室', 4, 50, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管432', '國企系會議室', 4, 20, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管427', '會議室', 4, 40, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管371', '會議廳（寇斯廳）', 3, 250, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管350', '國企系研討室', 3, 20, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管331', '一般教室', 3, 100, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管329', '一般教室', 3, 60, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管328', '觀餐系研討室', 3, 20, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管320', '經濟系研討室', 3, 15, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管316', '經濟系會議室', 3, 10, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管312', '一般教室', 3, 40, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管305', '一般教室', 3, 30, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管268', '會議廳（史密斯廳）', 2, 270, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管260', '會議廳（大前研一廳）', 2, 120, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管255', '會議室', 2, 30, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管241', '個案階梯教室（杜拉克廳）', 2, 100, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管228', '個案階梯教室（賈伯斯廳）', 2, 80, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管226', '個案階梯教室（巴菲特廳）', 2, 80, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管217', '財金系研討室', 2, 20, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管215', '個案階梯教室', 2, 100, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管213', '個案教室', 2, 50, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管212', '一般教室', 2, 40, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管210', '一般教室', 2, 40, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管207', '一般教室', 2, 40, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管206', '一般教室', 2, 40, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管204', '一般教室', 2, 40, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管203', '一般教室', 2, 40, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管115', '一般教室', 1, 50, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管113', '一般教室', 1, 50, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管112', '一般教室', 1, 50, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管B15', '未來教室', -1, 40, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('管B11', '一般教室', -1, 100, '管理學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('教A301', '一般教室', 3, 90, '教育學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('教A100', '一般教室', 1, 200, '教育學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('教A001', '一般教室', -1, 120, '教育學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。'),
    ('教A000', '一般教室', -1, 200, '教育學院；資料參考暨大國企系教室空間清單；借用方式與空檔須向管理單位確認。')
ON CONFLICT (code) DO NOTHING;

-- 模組二本機教室資料中的平面圖座標（僅在尚未設定座標時補入）。
-- 原始匯出：管457、管210、管115。其餘教室沒有座標資料。
UPDATE rooms
SET map_x = 6.3, map_y = 50.5, map_floor = 4
WHERE code = '管457' AND map_x IS NULL AND map_y IS NULL AND map_floor IS NULL;

UPDATE rooms
SET map_x = 65.65, map_y = 39.5, map_floor = 2
WHERE code = '管210' AND map_x IS NULL AND map_y IS NULL AND map_floor IS NULL;

UPDATE rooms
SET map_x = 65.65, map_y = 66.5, map_floor = 1
WHERE code = '管115' AND map_x IS NULL AND map_y IS NULL AND map_floor IS NULL;

COMMIT;


-- ============================================================
-- 模組三：志願排課
-- ============================================================
-- 老師登記希望的上課時段與教室；管理員可調整全部課程、指派老師。
-- 一門課（courses）可以有多個上課時段（course_schedules）。

-- 1. 課程資料表
CREATE TABLE IF NOT EXISTS courses (
    id          SERIAL PRIMARY KEY,
    name        VARCHAR(100) NOT NULL,
    teacher_id  INTEGER REFERENCES users(id),   -- 可為 NULL：管理員先建立課程，之後再指派老師
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. 排課時段資料表
CREATE TABLE IF NOT EXISTS course_schedules (
    id             SERIAL PRIMARY KEY,
    course_id      INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    room_id        INTEGER NOT NULL REFERENCES rooms(id),
    schedule_date  DATE NOT NULL,
    start_time     TIME NOT NULL,
    end_time       TIME NOT NULL,
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CHECK (start_time < end_time)
);

-- 週日曆與衝突檢查都會依「日期、教室」查詢
CREATE INDEX IF NOT EXISTS idx_course_schedules_date_room
    ON course_schedules (schedule_date, room_id);
