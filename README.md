# 管院空間與排課系統（軟工期末專案）

🔗 **專案倉庫**：https://github.com/0jj123/se_final_demo

使用技術：**FastAPI**（Python 網站框架）+ **PostgreSQL**（資料庫）

---

## 👤 組員分工

| 姓名 | 學號 | GitHub 使用者名稱 | 負責的工作項目與分工內容 |
|---|---|---|---|
| 張媛淇 | 113213057 | yuanqiz827 | 模組一、網頁介面設計、系統測試、優化系統功能與使用者操作體驗、介面統整與美化 |
| 李關關 | 113213036 | guan3636 | 模組二、網頁介面設計、系統測試、優化系統功能與使用者操作體驗、介面統整與美化 |
| 張靖程 | 113213029 | 0jj123 | 模組三、系統架構建置、系統測試、優化使用者操作體驗、資料庫建置與系統整合 |

---

## 📋 分工

| 模組 | 負責人 | 你的分支名稱 | 你只改這些檔案 |
|---|---|---|---|
| 共用：帳號註冊、審核、登入 | | `feature/auth` | `routes/auth.py`、`templates/auth/` |
| 模組一：管院空間查詢 | | `feature/space` | `routes/space.py`、`templates/space/` |
| 模組二：空間/物品預約借用 | | `feature/booking` | `routes/booking.py`、`templates/booking/` |
| 模組三：排課 | | `feature/schedule` | `routes/schedule.py`、`templates/schedule/` |

> ⚠️ **只改自己模組的檔案。** 其他檔案要改之前，先在群組說。

---

## 💻 在哪裡打指令？

| 電腦 | 打開方式 |
|---|---|
| **Windows** | 用 **VS Code** 打開專案資料夾 → 上方選單 **Terminal（終端機）→ New Terminal**（預設是 PowerShell） |
| **Mac** | VS Code 同上，或開「終端機」App |

- 指令**一次打一行**，按 Enter
- 有分 **🪟 Windows** / **🍎 Mac** 的地方，照自己的電腦打；沒分的代表兩邊都一樣

---

## 🚀 安裝與執行（從零開始，照順序做）

> 這一段假設電腦上**什麼都沒裝**（沒有 PostgreSQL、Python、uv）。助教測試、新組員第一次執行都照這裡做。
> 資料庫是**本機 PostgreSQL**，不需要雲端資料庫，也不需要另外提供 `.env`（步驟 4 用範本自己建）。

### 步驟 1：安裝 PostgreSQL（資料庫）

| 電腦 | 安裝方式 |
|---|---|
| 🪟 Windows | 到 https://www.postgresql.org/download/windows/ → **Download the installer**（EDB）→ 下載 16 或 17 版 → 一直按 Next |
| 🍎 Mac（建議） | 到 https://www.postgresql.org/download/macosx/ → **Download the installer**（EDB）→ 安裝方式同 Windows |

> ⚠️ 安裝時會要你設定 **postgres 帳號的密碼**，一定要記下來，步驟 4 會用到。
> ⚠️ Port 用預設的 `5432`，不要改。最後問要不要開 Stack Builder，取消勾選即可。

**另一種 Mac 安裝方式**（已經有 Homebrew 的人）：
```bash
brew install postgresql@16
```
```bash
brew services start postgresql@16
```
> 用 Homebrew 裝的帳號是**你的 Mac 使用者名稱、沒有密碼**，步驟 4 的網址要改成 `postgresql://你的Mac使用者名稱@localhost:5432/se_final`。

✅ 確認：
- 🪟 Windows：開始選單搜尋得到 **pgAdmin 4**，「服務」裡有 `postgresql-x64-版本` 在執行
- 🍎 Mac：EDB 版搜尋得到 **pgAdmin 4**；Homebrew 版 `brew services list` 顯示 `started`

---

### 步驟 2：安裝 uv（執行 Python 用）

uv 會**自動下載需要的 Python 版本和套件**，所以不用另外安裝 Python。

🪟 Windows（PowerShell）：
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```
🍎 Mac（終端機）：
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

> ⚠️ 裝完**關掉終端機（或 VS Code）再重開**，新指令才會生效。

✅ 確認：
```bash
uv --version
```
有顯示版本號就成功。

> 💡 不想裝 uv 的話，見下方「[不用 uv 的執行方式](#不用-uv-的執行方式)」。

---

### 步驟 3：取得專案並進入資料夾

擇一：
- **有 Git**：
  ```bash
  git clone https://github.com/0jj123/se_final_demo.git
  ```
- **沒有 Git**：GitHub 頁面點綠色 **Code → Download ZIP**（或使用繳交的壓縮檔），解壓縮

接著進入專案資料夾（之後**所有指令都在這個資料夾裡執行**）：
```bash
cd se_final_demo
```
> 🪟 Windows 也可以在檔案總管打開資料夾 → 空白處按右鍵 →「在終端機中開啟」。

✅ 確認：資料夾裡看得到 `main.py`、`schema.sql`、`seed_demo.sql`、`requirements.txt`

---

### 步驟 4：建立設定檔 `.env`

1. 複製範本：

   🪟 Windows：
   ```powershell
   Copy-Item .env.example .env
   ```
   🍎 Mac：
   ```bash
   cp .env.example .env
   ```
2. 用記事本或 VS Code 打開 `.env`，把 `你的密碼` 改成**步驟 1 設定的 postgres 密碼**，存檔。

改完應該長這樣（假設密碼是 `abc123`）：
```
DATABASE_URL=postgresql://postgres:abc123@localhost:5432/se_final
SECRET_KEY=change-me
DEMO_ACCOUNTS=true
```

> ⚠️ 密碼裡如果有 `@`，要改寫成 `%40`。例如密碼 `abc@123` → 寫成 `abc%40123`
> ⚠️ 檔名必須是 `.env`，不能是 `.env.txt`（Windows 記事本存檔時「存檔類型」選「所有檔案」）
> 🔒 `.env` 有密碼，已列在 `.gitignore`，不會上傳到 GitHub。

---

### 步驟 5：建立資料庫、資料表與測試資料

打這一行，會**自動建立資料庫 `se_final` → 匯入 `schema.sql` → 匯入 `seed_demo.sql`**：
```bash
uv run --with-requirements requirements.txt python init_db.py --demo
```

> 第一次執行會下載 Python 和套件，要等一下。不加 `--demo` 只會建資料表與教室，不會有課程和預約。

✅ 成功：
```
✅ 已建立資料庫 se_final
✅ 已匯入 schema.sql，目前的資料表： booking_items, bookings, course_schedules, courses, items, rooms, users
✅ 已匯入 seed_demo.sql，目前有 7 門課程、9 筆預約
```

❌ `密碼錯誤` → 回步驟 4 檢查 `.env` 的密碼
❌ `連不上 PostgreSQL` → PostgreSQL 沒安裝或沒啟動，回步驟 1

#### SQL 檔案與執行順序

| 順序 | 檔案 | 內容 |
|---|---|---|
| 1 | `schema.sql` | 建立所有資料表（users、rooms、bookings、items、booking_items、courses、course_schedules），匯入 34 間管院教室、可借物品、平面圖位置、教室設備 |
| 2 | `seed_demo.sql` | 測試資料：5 個帳號、7 門課程（含 3 組衝突）、9 筆各種狀態的預約；日期以**匯入當天**計算 |

- 兩個檔案都可以**重複執行**，不會重複新增資料，也不會覆蓋網站上改過的資料。
- `migrations/` 是開發時的舊檔，內容已經包含在 `schema.sql`，**不用另外執行**。
- 想用 psql 或 pgAdmin 手動匯入的話，先建立資料庫 `se_final`，再依序執行：
  ```bash
  psql -U postgres -d se_final -f schema.sql
  ```
  ```bash
  psql -U postgres -d se_final -f seed_demo.sql
  ```

---

### 步驟 6：啟動網站

1. 啟動：
   ```bash
   uv run --with-requirements requirements.txt fastapi dev main.py
   ```
2. 等到出現 `Application startup complete`
3. 打開瀏覽器，前往 👉 http://127.0.0.1:8000
4. 要關閉網站：回到終端機按 `Ctrl + C`

> 🪟 Windows 第一次啟動如果跳出防火牆視窗，按「允許」。

---

### 步驟 7：用測試帳號登入

點右上角「登入」，登入頁下方有 **Demo 測試帳號**表格，點一下就會自動填入帳密。

| 身分 | 帳號 | 密碼 | 可以測試的功能 |
|---|---|---|---|
| 管理員 | `admin` | `admin123` | 帳號審核、教室管理、預約審核與借還、全部課程、排課週日曆、排課衝突 |
| 老師 | `teacher1` | `teacher1123` | 排課（軟體工程、資料庫系統、資訊管理導論）、預約教室 |
| 老師 | `teacher2` | `teacher2123` | 排課（管理學、統計學、經濟學）；只能改自己的課 |
| 一般使用者（學生） | `user1` | `user1123` | 空間查詢、預約借用、我的借用紀錄（已有 9 筆紀錄） |
| 待審核帳號 | `newuser` | `newuser123` | 還不能登入；用 `admin` 到「帳號審核」核准後才能登入 |

> - `admin`、`teacher1`、`teacher2`、`user1` 啟動網站時也會自動建立（`demo_accounts.py`），已存在的不會被覆蓋。`newuser` 只在 `seed_demo.sql` 裡。
> - 這些都是公開的測試密碼，只能用在本機。不想自動建立時，在 `.env` 設 `DEMO_ACCOUNTS=false`。
> - 想另外建一個管理員：`uv run --with-requirements requirements.txt python create_admin.py`
> - 想同時用兩個身分（例如老師和管理員）：一個用一般視窗、一個用無痕視窗。

#### 測試資料內容（`seed_demo.sql`）

**排課**（從匯入當週起 16 週）

| 課程 | 老師 | 時間 | 教室 | 用來測試 |
|---|---|---|---|---|
| 軟體工程 | teacher1 | 週一 09:00–12:00 | 管203 | — |
| 經濟學 | teacher2 | 週一 10:00–12:00 | 管203 | **教室衝突**（和軟體工程同教室） |
| 資料庫系統 | teacher1 | 週三 13:00–16:00 | 管204 | — |
| 資訊管理導論 | teacher1 | 週三 14:00–16:00 | 管206 | **老師衝突**（和資料庫系統同老師） |
| 管理學 | teacher2 | 週二 10:00–12:00 | 管305 | **撞到已核准預約**（下週二） |
| 統計學 | teacher2 | 週四 14:00–17:00（隔週） | 管203 | 隔週上課 |
| 專題討論 | 未指派 | 週五 09:00–11:00 | 管212 | 管理員指派老師 |

**預約**（申請人 user1／王小明，學號 `111213001`）

| 狀態 | 日期 | 教室 | 用來測試 |
|---|---|---|---|
| 待審核 | 3 天後 | 管312 | 管理員核准／退件 |
| 已核准、待領取 | 5 天後 | 管316 | — |
| 今天要借出 | 今天 | 管320 | 核對學號並借出（輸入 `111213001`） |
| 逾期未還 | 昨天 | 管328 | 核對學號並歸還、填損壞 |
| 已歸還 | 3 天前 | 管329 | 借用紀錄查詢 |
| 損壞待處理 | 2 天前 | 管331 | 標記「已賠償」或「已修好」 |
| 退件 | 下週一 | 管203 | 退件意見 |
| 已取消 | 6 天後 | 管210 | — |
| 已核准 | 下週二 | 管305 | 和「管理學」衝突 |

---

### 不用 uv 的執行方式

需要先安裝 **Python 3.11 以上**（https://www.python.org/downloads/ ，🪟 Windows 安裝時要勾選 **Add python.exe to PATH**）。完成步驟 1、3、4 後：

🪟 Windows：
```powershell
py -m venv .venv
```
```powershell
.venv\Scripts\activate
```
🍎 Mac：
```bash
python3 -m venv .venv
```
```bash
source .venv/bin/activate
```

兩邊接著都一樣：
```bash
pip install -r requirements.txt
```
```bash
python init_db.py --demo
```
```bash
fastapi dev main.py
```

> 🪟 PowerShell 如果顯示「已停用指令碼執行」，先執行 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`，再重新啟用虛擬環境。

---

## 👥 組員開發設定（第一次加入專案時做）

> 先完成上面的「安裝與執行」，再做這一段。

### 1. 安裝 Git

| 電腦 | 安裝方式 |
|---|---|
| 🪟 Windows | 到 https://git-scm.com/download/win 下載安裝，一直按 Next |
| 🍎 Mac | `xcode-select --install` |

✅ 確認：`git --version` 有顯示版本號

### 2. 設定 git 的名字（只需做一次）

commit 時會用這個名字記錄是誰寫的，**請用自己的 GitHub 帳號和信箱**：

```bash
git config --global user.name "你的GitHub帳號"
```
```bash
git config --global user.email "你的GitHub信箱"
```

### 3. 接受 repo 邀請

到你的**信箱**找 GitHub 寄來的邀請信，點 **Accept invitation**。

> 沒收到的話，請 repo 擁有者到 Settings → Collaborators 加你。

### 4. 用 git clone 下載專案

步驟 3 如果是下載 ZIP，要改用 `git clone` 才能上傳程式：
```bash
git clone https://github.com/0jj123/se_final_demo.git
```
> 🔑 如果跳出 GitHub 登入視窗，選 **Sign in with your browser**，在瀏覽器登入並按授權即可。只需登入一次，之後會記住。

用 VS Code 打開這個資料夾（之後都在 VS Code 的終端機打指令）：
```bash
code se_final_demo
```

### 5. 建立你自己的分支

> 分支 = 你自己的工作區，在裡面改東西不會影響別人。

1. 建立並切換到你的分支（**名稱看最上面分工表**，下面以 `feature/booking` 為例）：
   ```bash
   git checkout -b feature/booking
   ```
2. 把分支上傳到 GitHub：
   ```bash
   git push -u origin feature/booking
   ```
   > 🔑 第一次 push 如果跳出 GitHub 登入視窗，選 **Sign in with your browser** 登入授權即可。
3. 確認目前在哪個分支：
   ```bash
   git branch
   ```
   ✅ 成功：你的分支前面有 `*` 號，例如 `* feature/booking`

> 💡 VS Code 左下角也會顯示目前所在的分支名稱。

🎉 **到這裡就完成了！之後都在自己的分支上寫程式。**

---

## 🔁 每天開發的流程

> 以下 git 指令 Windows / Mac 都一樣。

### A. 開始寫程式之前：先拿到別人的最新進度

每次開工都做一次，避免最後一次合併時衝突爆炸。

1. 切到 main：
   ```bash
   git checkout main
   ```
2. 下載最新版本：
   ```bash
   git pull
   ```
3. 切回自己的分支：
   ```bash
   git checkout feature/booking
   ```
4. 把 main 的新東西合併進來：
   ```bash
   git merge main
   ```
5. 如果有人改過 `schema.sql`，重新匯入資料表（重複執行沒關係）：
   ```bash
   uv run --with-requirements requirements.txt python init_db.py
   ```

---

### B. 寫完一小段功能：存檔上傳（commit + push）

1. 看看改了哪些檔案：
   ```bash
   git status
   ```
   > ⚠️ 如果清單裡出現 `.env`，**停下來**，不要上傳！（裡面有密碼）
2. 選擇要上傳的檔案（只加自己模組的）：
   ```bash
   git add routes/booking.py templates/booking/
   ```
3. 寫一段說明，記錄這次做了什麼：
   ```bash
   git commit -m "新增教室週借用狀況頁面"
   ```
4. 上傳到 GitHub：
   ```bash
   git push
   ```

📝 **commit 說明要寫清楚**（老師會看每個人的 commit 紀錄）：

| ❌ 不好 | ✅ 好 |
|---|---|
| `update` | `新增預約表單` |
| `push` | `修正借用時段重疊沒有擋下的問題` |
| `aaa` | `管理員審核頁面加上退件意見欄位` |

> 💡 小步 commit：做完一個小功能就 commit 一次，不要累積一整週才 commit。

---

### C. 一個功能完成：合併回 main（開 Pull Request）

1. 確認已經做完上面 B 的 push
2. 到 GitHub repo 網頁，點上方 **Pull requests**
3. 點綠色按鈕 **New pull request**
4. 左邊 `base` 選 **main**，右邊 `compare` 選**你的分支**
5. 點 **Create pull request**，寫一下做了什麼功能
6. 請一位組員看過，再按 **Merge pull request**
7. 在群組通知大家「我合併了」，大家各自做一次 **A 流程**

---

### D. 出現衝突（CONFLICT）怎麼辦

`git merge main` 時看到 `CONFLICT` 字樣，代表你和別人改到同一個地方。

1. 看是哪些檔案衝突：
   ```bash
   git status
   ```
   紅字 `both modified` 的就是衝突的檔案
2. 在 VS Code 打開那個檔案，會看到類似這樣：
   ```
   <<<<<<< HEAD
   你寫的內容
   =======
   別人寫的內容
   >>>>>>> main
   ```
   VS Code 上方會出現按鈕：**Accept Current**（留你的）/ **Accept Incoming**（留別人的）/ **Accept Both**（兩個都留）
3. 選好之後存檔
4. 告訴 git 已經解決：
   ```bash
   git add 衝突的檔案名稱
   ```
5. 完成合併：
   ```bash
   git commit -m "合併 main，解決衝突"
   ```

> ⚠️ 不確定要留哪段，**先問寫那段的組員**，不要直接刪掉別人的程式。

---

## 📁 專案結構

```
se_final_demo/
├── main.py            ← 把各模組接起來（共用，盡量不改）
├── db.py              ← 連資料庫（共用）
├── init_db.py         ← 建資料庫 + 匯入資料表（步驟 5 用；加 --demo 匯入測試資料）
├── schema.sql         ← 所有資料表 + 教室、物品初始資料（共用，各自在自己模組的區塊加表）
├── seed_demo.sql      ← 測試資料：帳號、課程、排課、預約
├── demo_accounts.py   ← demo 測試帳號（啟動時自動建立）
├── create_admin.py    ← 另外建立管理員帳號
├── errors.py          ← 共用錯誤頁（未登入、權限不足、找不到）
├── migrations/        ← 開發時的舊檔，已併入 schema.sql，不用執行
├── requirements.txt   ← 需要的 Python 套件
├── .env.example       ← 設定檔範本
├── .env               ← 你自己的密碼（不會上傳，每人自己建）
├── routes/            ← 後端程式
│   ├── auth.py        ← 登入登出
│   ├── space.py       ← 模組一
│   ├── booking.py     ← 模組二
│   └── schedule.py    ← 模組三
├── templates/         ← 網頁畫面（HTML）
│   ├── base.html      ← 全站共用：導覽列、配色
│   ├── index.html     ← 首頁
│   ├── auth/  space/  booking/  schedule/   ← 各模組自己的頁面
└── static/            ← CSS、圖片
```

### 網站、程式、資料庫的關係

```
瀏覽器 http://127.0.0.1:8000    ← 使用者看到的網站
          ↓
FastAPI（main.py、routes/）      ← 步驟 6 啟動的程式
          ↓
PostgreSQL 資料庫 se_final       ← 存資料的地方
          ↑
pgAdmin / Adminer / psql        ← 用來看資料表的工具（不是資料庫本身）
```

- **資料庫在每個人自己的電腦上**，GitHub 只存程式碼，所以每人都要做步驟 5
- 「DB 共用」= 大家用同一份 `schema.sql`；demo 時用一台電腦跑整合版
- 🪟 Windows 想看資料表：開 **pgAdmin 4** → Servers → PostgreSQL → Databases → `se_final` → Schemas → public → Tables

---

## 🛠️ 寫程式會用到的共用工具

### 檢查登入、權限
```python
from routes.auth import get_current_user, require_login

user = get_current_user(request)                    # 沒登入會得到 None
user = require_login(request)                       # 沒登入 → 擋下（401）
user = require_login(request, roles=("admin",))     # 不是管理員 → 擋下（403）
```

- 登入資訊格式：`{"id": 1, "username": "xxx", "role": "teacher"}`
- 角色只有三種：`admin`（管理員）、`teacher`（老師）、`user`（一般使用者）
- 帳號狀態：`pending`（待審核）、`approved`（已通過）

### 新增資料表
- 寫在 `schema.sql` 裡**自己模組的區塊**，用 `CREATE TABLE IF NOT EXISTS`
- 加完執行 `uv run --with-requirements requirements.txt python init_db.py` 更新
- 別人的資料表**只能讀取（SELECT）**，不要新增、修改或刪除

### 新增網頁
在 `templates/你的模組/` 建 HTML 檔，開頭固定這樣寫，就會自動套用共用導覽列：
```html
{% extends "base.html" %}
{% block title %}頁面標題{% endblock %}
{% block head %}<!-- 只給這頁用的 CSS -->{% endblock %}
{% block content %}
  <!-- 頁面內容寫這裡 -->
{% endblock %}
{% block scripts %}<!-- 只給這頁用的 JavaScript -->{% endblock %}
```

---

## 🎨 美編（畫面樣式）

| 想改什麼 | 改哪個檔案 | 影響範圍 |
|---|---|---|
| 首頁內容 | `templates/index.html` | 只有首頁 |
| 導覽列、全站配色、字體 | `templates/base.html` | ⚠️ **全站所有頁面** |
| 自己模組頁面的樣式 | 自己 HTML 的 `{% block head %}` | 只有自己的頁面 |
| 圖片、logo、CSS 檔 | 放進 `static/` | 看哪頁引用 |

- `base.html`、`index.html` 指定**一個人**負責，改之前在群組說
- 建議等功能都差不多完成，再統一調整整體風格
- 全站按鈕統一為**圓角**（`static/css/common.css` 的 `.ui-btn`），各模組不用再自己覆寫

---

## 🏫 模組一：空間查詢與教室平面圖（負責：yuanqiz827）

### 功能
- **教室查詢**（`/space/`，不用登入）
  - 一個搜尋框同時找教室編號、名稱、說明與**設備**（例如搜「音響」），符合的設備標籤會變深綠色。
  - 可依樓層、容量、「現在有空／今天整天有空」篩選，條件可以疊加、記在網址上（重新整理不會不見、可以分享）。
  - 每張卡片顯示照片、設備、即時狀態（「使用中，至 HH:MM（課名）」／「現在有空，至 HH:MM」）與今天已登記的時段。
  - **整張卡片都可以點**進詳細頁；「平面圖位置」「預約這間」按鈕各自跳轉。
- **教室詳細頁**（`/space/{id}`）
  - 教室照片（直式照片自動用白底完整顯示）、樓層、容量、設備、說明。
  - **教室位置**：直接顯示所在樓層的平面圖，藍色外框標出這間教室，不用另開平面圖頁。
  - **本週使用狀況**：紫色上課（含課名）、黃色待審核、粉紅已核准；可切換上下週。**點任一天就直接到預約頁**，教室和日期都已選好；過去的日子不能點。
  - 360° 全景（Pannellum），可拖曳、縮放、全螢幕。
- **管院平面圖**（`/space/map`）
  - B1～5F 官方平面圖，只顯示主要區域（隱藏圖例與空間一覽）以放大顯示；工具列可切換樓層、大小（適合寬度／150%／200%），也能開啟完整原圖。
  - 每間教室用外框標示，滑鼠移上去顯示名稱，選取後變藍框並在右側顯示照片與資訊。
  - 下方「本層教室」卡片顯示容量與即時狀態；「在圖上顯示」直接選取並捲到該教室。
- **教室管理**（`/space/admin/rooms`，管理員）
  - **目前借用狀況**：現在有空／使用中幾間、幾筆預約待審核，點一下只看那些教室。
  - **資料待補**：未標記平面圖／沒有照片／沒有設備幾間，點一下只看那些教室，卡片上有「去標記」「去設定」捷徑。
  - 卡片式清單，依樓層再依編號排序；可搜尋編號、名稱、說明、設備。
  - 新增、修改教室（含**設備**與**照片上傳**），刪除前要重新輸入教室編號；有預約或排課紀錄的教室不能刪除。
  - **設定平面圖位置**：在平面圖上按住拖曳框出教室範圍（只點一下會用預設大小的框）。
- **共用錯誤頁**（`errors.py`）：未登入會帶去登入、登入後回到原頁；權限不足、找不到資料都顯示清楚的提示頁。

### 資料表
- `rooms`：模組一負責新增、修改、刪除，其他模組只讀。
  - `map_x`、`map_y`、`map_floor`：平面圖位置（0～100 的百分比，-1 代表 B1）；`map_w`、`map_h`：拖曳出的框大小（空的代表用內建或預設大小）。
  - `equipment`（文字陣列）：教室設備；空的代表還沒設定。
  - `photo`、`photo_type`、`photo_version`：管理員上傳的照片（存在資料庫）；沒上傳的教室沿用 `static/js/room-photos.js`。
  - `pano_url`：360 全景照片網址。
- 「使用狀況」只**讀取**模組二的 `bookings` 與模組三的 `course_schedules`，不會修改。

### 小細節
- 平面圖座標存「整張圖的百分比」，所以放大、縮小、只顯示主要區域都不會跑位。
- 上傳照片只接受 JPG、PNG、WebP、GIF（檢查檔案內容，不只看副檔名），最大 5 MB；只有管理員能上傳。
- 搜尋使用 SQL 參數，避免 SQL injection；管理功能在後端檢查權限並有 CSRF 保護。

### 初始資料
- `schema.sql` 的「模組一」區塊：補上 34 間管院教室的平面圖位置、範例全景照片，並依教室類型填入**範例設備**（一般教室：投影機、投影布幕、白板、麥克風、冷氣等），管理員可再修改。
- 只補「還沒設定」的值，不會覆蓋大家在網站上調整過的資料。
- pull 新版本後執行一次 `uv run --with-requirements requirements.txt python init_db.py`。

### 注意
- 全景照片目前是 Pannellum 官方範例圖，管理員可在修改教室頁換成實拍照片。

---

## 📦 模組二：預約借用（負責：guan3636）

### 功能
- **教室預約**（`/booking/`）：選教室、日期、時段，可加借物品（投影筆、筆電）；送出前有確認視窗。申請時需填**申請人學號與姓名**（下次會自動帶入）。
- **我的借用紀錄**（`/booking/history`）：可修改待審核的預約、取消預約；可用關鍵字（教室、物品、編號、日期）與狀態按鈕**查詢**自己的紀錄。
  - 狀態以**借用人的角度**顯示：待審核、待領取、已領取・待歸還、已歸還；超過使用時間還沒歸還會提醒「請盡快歸還」，歸還時有損壞會提醒「請聯絡系辦處理」。
- **預約管理**（`/booking/admin`，管理員）
  - **待處理**：待審核、今天要借出、借出中、逾期未還、損壞待處理的筆數，點一下只看那類。
  - **物品庫存**：每種物品「可借 N / 總數」，並顯示借出中（含逾期）、損壞／遺失的數量。
  - 卡片式清單：待處理的在上、已結束的在下；每張卡片一個下一步按鈕（審核／核對並借出／核對並歸還），點了跳出表單視窗。

### 預約規則
- 開始時間 24 小時前可直接申請；3～24 小時可申請但需另外聯絡系辦；不足 3 小時請洽系辦。
- 教室在該時段有課時不能送出、修改或核准（上課優先）。
- 待審核的預約可在開始前取消；已核准的需在開始前 12 小時取消，之後請洽系辦。
- 每間教室都配有一把鑰匙，**教室鑰匙不另外借用**，不會出現在借用物品與物品庫存中；需要多把鑰匙請洽系辦。

### 借還身分核對（yuanqiz827 新增）
- **借出**：管理員看學生證輸入學號，必須與申請人學號相同才能借出；不符會擋下並顯示原因。
- **歸還**：同樣核對學號，必須是借用人本人。
- 系統記錄領取、歸還的時間與學號（`checkout_student_id`、`return_student_id`），事後可查。
- 功能上線前的舊預約沒有學號，借出時會一併登記學號與姓名。

### 物品數量規則（yuanqiz827 新增）
- **同時段的申請**（待審核、已核准、還沒借出）會先佔數量，所以同一時段所有申請加起來不會超過總數；退件、取消後數量會還回來。
- **借出後到管理員按下「確認歸還」之前**，物品在所有時段都不能借；過了使用時間仍未歸還會標成「逾期未還」。提早歸還會立刻恢復。
- **借出時再檢查一次架上實際數量**，不夠就不能借出（例如前一位逾期未還）。

### 損壞處理（yuanqiz827 新增）
- 歸還時每種物品可填**損壞**與**遺失**數量（加起來不能超過借出數）和損壞說明。
- 有損壞或遺失時列入「損壞待處理」，**負責人為申請人**（顯示姓名、學號、帳號）。
- 損壞或遺失的物品會從可借數量扣除，直到管理員按「已賠償」或「已修好」才恢復。

### 資料表
- `bookings`：預約；狀態 `pending`／`approved`／`rejected`／`cancelled`，借還時間 `checked_out_at`、`returned_at`。
  - 新增：`applicant_student_id`、`applicant_name`（申請人）、`checkout_student_id`、`return_student_id`（借出／歸還時核對的學號）、`damage_note`、`damage_status`（`pending` 待處理／`compensated` 已賠償／`repaired` 已修好）。
- `items`：可借物品與總數量。
- `booking_items`：每筆預約借的物品與數量；新增 `damaged_quantity`、`lost_quantity`。

---

## 📅 模組三：排課（負責：0jj123）

### 功能
- **課程管理**（`/schedule/`，老師、管理員）：新增、修改、刪除課程，每門課可以有多個上課時段（星期、時間、教室）。排課時，其他已經排好的課會以灰色顯示。老師只能看到和修改自己的課；管理員可以調整全部課程，並指派授課老師。
- **排課週日曆**（`/schedule/calendar`，管理員）：以週為單位檢視所有排課，可依教室、老師篩選；用滑鼠拖拉可以改星期與時間（整學期一起移動），有衝突的時段顯示紅色。
- **排課衝突**（`/schedule/conflicts`，管理員）：列出所有時間衝突的課程，以及撞到已核准預約的課程。
- **名稱**：原本叫「志願排課」，但目前是老師直接排入固定時段，沒有填志願順序與分配流程，所以統一改名為「**排課**」（首頁卡片：課程登記、時段設定、排課週日曆）。

### 資料表
- `courses`：課程名稱與授課老師。`teacher_id` 可以是空的，代表還沒指派老師。
- `course_schedules`：每門課的上課時段，一週一筆。刪除課程時，底下的時段會一起刪除。

### 排課規則
- 只能排 08:00～21:00，以半小時為單位。
- 排一次就是固定時間上課，從**當週開始排 16 週**，可選每週或隔週（隔週可從本週或下週開始）（`routes/schedule.py` 的 `SEMESTER_WEEKS`）；修改、刪除、拖拉都是整組一起。
- 同一位老師不能有兩門同名的課程。
- **衝突的定義**：同一天、時間重疊，而且是同一間教室或同一位老師。
- 排課有衝突時**仍然可以儲存**，但會顯示警告，由管理員之後調整。

### 與預約借用的整合
- 教室在該時段有課時，不能送出、修改或核准預約（上課優先）。
- 排課撞到**已核准**的預約時會顯示警告；待審核的預約不會提示。
- 預約頁的「本週借用狀況」會顯示上課時段。

---

## ✅ 規則總整理

1. **不要直接在 main 上改**，在自己的 `feature/xxx` 分支開發
2. **只改自己模組的檔案**，共用檔案（`main.py`、`db.py`、`schema.sql`、`base.html`、`index.html`）改之前先在群組說
3. **`.env` 絕對不要上傳**（`git status` 看到 `.env` 就停下來）
4. **每次開工先做「A. 拿到別人的最新進度」**
5. **commit 小步、說明寫清楚**

---

## ❓ 常見問題

| 錯誤訊息 | 原因 | 解法 |
|---|---|---|
| `git` / `uv` 不是內部或外部命令（Windows）<br>`command not found`（Mac） | 沒安裝，或裝完沒重開 | 看步驟 2（uv）或組員開發設定 1（Git），裝完**關掉終端機重開** |
| `Repository not found` / `Permission denied` / `403` | 沒接受邀請，或登入成別的 GitHub 帳號 | 看組員開發設定 3；Windows 到「認證管理員」→ Windows 認證 → 刪掉 `git:https://github.com` 再重新登入 |
| `密碼錯誤` / `password authentication failed` | `.env` 密碼錯 | 看步驟 4 |
| `連不上 PostgreSQL` | PostgreSQL 沒裝或沒啟動 | 看步驟 1；🪟 Windows 開「服務」確認 `postgresql` 在執行中 |
| `database "se_final" does not exist` | 沒建資料庫 | 看步驟 5 |
| `KeyError: 'DATABASE_URL'` | 沒有 `.env` 檔 | 看步驟 4 |
| `Please tell me who you are` | git 沒設定名字 | 看組員開發設定 2 |
| `Address already in use` | 網站已經在跑 | 去另一個終端機按 `Ctrl + C`，或關掉 VS Code 重開 |
| 網頁改了沒變 | 瀏覽器快取 | `Ctrl + Shift + R`（Mac：`Cmd + Shift + R`）強制重新整理 |
| 登入顯示帳號待審核 | 帳號還沒被核准（例如 `newuser`） | 用 `admin` 登入 → 帳號審核 → 核准 |
| 週日曆、衝突清單是空的 | 沒有匯入測試資料 | 執行 `uv run --with-requirements requirements.txt python init_db.py --demo` |
