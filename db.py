# db.py（共用，修改前先在群組說）
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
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


async def ensure_demo_accounts(pool: AsyncConnectionPool):
	"""啟動時建立 demo_accounts.py 裡還不存在的帳號（直接核准），不覆蓋既有帳號。"""
	from demo_accounts import DEMO_ACCOUNTS, demo_enabled
	if not demo_enabled():
		return
	async with pool.connection() as conn:
		cursor = await conn.execute(
			"SELECT username FROM users WHERE username = ANY(%s)",
			([a["username"] for a in DEMO_ACCOUNTS],),
		)
		existing = {row["username"] for row in await cursor.fetchall()}
		missing = [a for a in DEMO_ACCOUNTS if a["username"] not in existing]
		if not missing:
			return
		from pwdlib import PasswordHash
		hasher = PasswordHash.recommended()
		for account in missing:
			await conn.execute(
				"""
				INSERT INTO users (username, password_hash, role, status)
				VALUES (%s, %s, %s, 'approved')
				ON CONFLICT (username) DO NOTHING
				""",
				(account["username"], hasher.hash(account["password"]), account["role"]),
			)
		await conn.commit()
	print("✅ 已建立 demo 帳號：", "、".join(a["username"] for a in missing))


@asynccontextmanager
async def lifespan(app: FastAPI):
	app.state.pool = AsyncConnectionPool(
		conninfo=os.environ["DATABASE_URL"],
		kwargs={"row_factory": dict_row},
		open=False,
	)
	await app.state.pool.open()
	print("✅ Connected to DB")
	await ensure_demo_accounts(app.state.pool)
	yield
	await app.state.pool.close()
	print("🛑 Disconnected from DB")


async def getDB(request: Request):
	async with request.app.state.pool.connection() as conn:
		yield conn
