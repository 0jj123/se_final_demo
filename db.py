# db.py（共用，修改前先在群組說）
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from pwdlib import PasswordHash
from psycopg_pool import AsyncConnectionPool
from psycopg.rows import dict_row


def load_env(path=".env"):
	"""讀取 .env 到環境變數（避免密碼寫死在程式裡）"""
	if not os.path.exists(path):
		return
	with open(path, encoding="utf-8") as f:
		for line in f:
			line = line.strip()
			if line and not line.startswith("#") and "=" in line:
				key, value = line.split("=", 1)
				os.environ.setdefault(key.strip(), value.strip())


load_env()


async def ensure_default_admin(pool: AsyncConnectionPool):
	"""第一次啟動時，依 .env 設定建立預設管理員；不覆蓋既有帳號。"""
	username = os.environ.get("DEFAULT_ADMIN_USERNAME", "admin").strip()
	password = os.environ.get("DEFAULT_ADMIN_PASSWORD", "")

	if not password:
		print("ℹ️ 尚未設定 DEFAULT_ADMIN_PASSWORD，略過預設管理員建立。")
		return
	if not username or len(username) > 50:
		print("⚠️ DEFAULT_ADMIN_USERNAME 必須是 1～50 個字元，略過預設管理員建立。")
		return
	if not 12 <= len(password) <= 1024:
		print("⚠️ DEFAULT_ADMIN_PASSWORD 必須是 12～1024 個字元，略過預設管理員建立。")
		return

	password_hash = PasswordHash.recommended().hash(password)
	async with pool.connection() as conn:
		result = await conn.execute(
			"""
			INSERT INTO users (username, password_hash, role, status)
			VALUES (%s, %s, 'admin', 'approved')
			ON CONFLICT (username) DO NOTHING
			RETURNING id
			""",
			(username, password_hash),
		)
		created = await result.fetchone()
		await conn.commit()

	if created:
		print(f"✅ 已自動建立預設管理員：{username}")


@asynccontextmanager
async def lifespan(app: FastAPI):
	app.state.pool = AsyncConnectionPool(
		conninfo=os.environ["DATABASE_URL"],
		kwargs={"row_factory": dict_row},
		open=False,
	)
	await app.state.pool.open()
	await ensure_default_admin(app.state.pool)
	print("✅ Connected to DB")
	yield
	await app.state.pool.close()
	print("🛑 Disconnected from DB")


async def getDB(request: Request):
	async with request.app.state.pool.connection() as conn:
		yield conn
