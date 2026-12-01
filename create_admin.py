"""在專案根目錄執行，建立第一個管理員；不會覆蓋現有帳號。"""
import os
from getpass import getpass

import psycopg
from pwdlib import PasswordHash

from db import load_env


def main():
    load_env()
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("找不到 DATABASE_URL，請先設定專案根目錄的 .env。")

    username = input("管理員帳號（自行設定）：").strip()
    if not username or len(username) > 50:
        raise SystemExit("帳號需為 1～50 個字元。")
    password = getpass("管理員密碼（至少12字元，輸入時不顯示）：")
    confirmation = getpass("再次輸入密碼：")
    if password != confirmation:
        raise SystemExit("兩次密碼不一致，尚未建立帳號。")
    if not 12 <= len(password) <= 1024:
        raise SystemExit("密碼需為 12～1024 個字元，尚未建立帳號。")

    hashed = PasswordHash.recommended().hash(password)
    with psycopg.connect(url) as conn:
        result = conn.execute(
            """
            INSERT INTO users (username, password_hash, role, status)
            VALUES (%s, %s, 'admin', 'approved')
            ON CONFLICT (username) DO NOTHING
            RETURNING id
            """,
            (username, hashed),
        ).fetchone()

    if result is None:
        raise SystemExit("帳號已存在，未修改既有帳號；請使用其他帳號名稱。")
    print("管理員建立成功，請使用剛才自行設定的帳密登入。")


if __name__ == "__main__":
    main()
