"""新增平面圖欄位，並標記已存在的三間真實教室；不新增或刪除教室。"""
import os
from pathlib import Path

import psycopg
from db import load_env

# 百分比位置依官方平面圖上的教室區塊中心設定，可再於管理頁調整。
SEEDS = [("管115", 1, 65.65, 66.5), ("管210", 2, 65.65, 39.5), ("管457", 4, 6.3, 50.5)]


def main():
    load_env()
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("找不到 DATABASE_URL，請在專案根目錄執行並確認 .env 已設定。")
    migration = Path(__file__).parent / "migrations" / "001_space_map.sql"
    added = 0
    try:
        with psycopg.connect(url) as conn:
            conn.execute(migration.read_text(encoding="utf-8"))
            for code, floor, x, y in SEEDS:
                cursor = conn.execute(
                    """
                    UPDATE rooms SET map_x = %s, map_y = %s, map_floor = %s
                    WHERE code = %s AND floor = %s
                      AND map_x IS NULL AND map_y IS NULL AND map_floor IS NULL
                    """, (x, y, floor, code, floor),
                )
                added += cursor.rowcount
    except psycopg.Error as error:
        raise SystemExit("初始化失敗，請確認 PostgreSQL、資料庫與 rooms 資料表已建立。錯誤類型：" + type(error).__name__)
    print("平面圖欄位已準備完成。")
    print(f"本次設定 {added} 間教室的初始標記；既有位置不會覆蓋。")
    print("可開啟 http://127.0.0.1:8000/space/map 查看平面圖。")


if __name__ == "__main__":
    main()
