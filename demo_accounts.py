# demo_accounts.py：課堂 demo 用的測試帳號（共用）
# 啟動網站時會自動建立（已存在的帳號不會被覆蓋），並顯示在登入頁。
# 這些密碼是公開的，只能用在本機測試；不想建立時在 .env 設 DEMO_ACCOUNTS=false。
import os

DEMO_ACCOUNTS = [
	{"username": "admin",    "password": "admin123",    "role": "admin",   "label": "管理員"},
	{"username": "teacher1", "password": "teacher1123", "role": "teacher", "label": "老師"},
	{"username": "teacher2", "password": "teacher2123", "role": "teacher", "label": "老師"},
	{"username": "user1",    "password": "user1123",    "role": "user",    "label": "一般使用者"},
]


def demo_enabled() -> bool:
	"""預設開啟；.env 設 DEMO_ACCOUNTS=false 可關閉。"""
	return os.environ.get("DEMO_ACCOUNTS", "true").strip().lower() not in ("false", "0", "no", "off")
