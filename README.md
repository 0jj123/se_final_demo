# 管院空間與排課系統（軟工期末專案）

使用技術：**FastAPI**（Python 網站框架）+ **PostgreSQL**（資料庫）

---

## 📋 分工

| 模組 | 負責人 | 使用的分支 | 主要檔案 |
|---|---|---|---|
| 共用：專案骨架、資料庫初始化 | JJJ | `jj` | `main.py`、`db.py`、`init_db.py`、`schema.sql` |
| 共用：帳號註冊、審核、登入 | JJJ、anita | `feature/auth`、`feature/booking` | `routes/auth.py`、`templates/auth/` |
| 模組一：空間查詢與教室平面圖 | yuanchi | `feature/space-*` | `routes/space.py`、`routes/space_map.py`、`templates/space/` |
| 模組二：空間／物品預約借用 | anita（yuanchi 協助預約管理改版） | `feature/booking` | `routes/booking.py`、`templates/booking/` |
| 模組三：排課 | JJJ | `jj` | `routes/schedule.py`、`templates/schedule/` |
| 全站美編 | anita、JJJ | | `static/css/common.css`、`templates/base.html`、`templates/index.html` |

### 各組員負責內容

**yuanchi（GitHub：yuanqiz827）**
- 模組一全部：教室查詢（搜尋、樓層／容量／可用時間篩選、即時狀態）、教室詳細頁（本週使用狀況、教室位置、360° 全景）、管院平面圖、教室管理（設備、照片上傳、拖曳設定位置、借用狀況與資料待補統計）。
- 共用錯誤頁（`errors.py`）：未登入導向登入並回到原頁、權限不足與找不到資料的提示頁。
- 協助模組二預約管理改版：卡片式介面、借還學號核對、物品庫存與數量規則、損壞處理、借用紀錄查詢。
- README 模組一、模組二說明。

**anita（GitHub：李關關）**
- 模組二全部：預約週曆、借用物品選擇、預約申請、管理員審核、借出歸還、個人借用紀錄、修改與取消預約、提前預約時間限制。
- 帳號註冊、登入介面與帳號審核流程。
- 全站美編統一風格（首頁、登入註冊、管理頁面），以及排課介面優化。

**JJJ（GitHub：0jj123）**
- 專案骨架、資料庫初始化、demo 測試帳號、未登入導向登入頁。
- 模組三全部：課程與上課時段新增修改刪除、每週／隔週固定時段、排課週日曆（拖拉修改時間）、排課衝突清單。
- 排課與預約整合：雙向檢查撞期。
- 平面圖教室外框、教室資料整理（只保留 34 間管院教室、教室照片）、共用樣式 `common.css`。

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

## 🚀 第一次開始（新組員照順序做）

### 步驟 1：安裝需要的工具

| 工具 | 用途 | 🪟 Windows 安裝 | 🍎 Mac 安裝 |
|---|---|---|---|
| **PostgreSQL** | 資料庫 | 到 https://www.postgresql.org/download/windows/ 下載安裝檔，一直按 Next | `brew install postgresql@16` 再 `brew services start postgresql@16` |
| **Git** | 版本控制 | 到 https://git-scm.com/download/win 下載安裝，一直按 Next | `xcode-select --install` |
| **uv** | 執行 Python | 在 PowerShell 打下面那行 ⬇️ | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |

🪟 Windows 安裝 uv：
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

> ⚠️ **Windows 裝 PostgreSQL 時會要你設定密碼，一定要記下來！** 步驟 5 會用到。Port 用預設的 `5432` 不要改。
>
> ⚠️ 全部裝完後，**關掉 VS Code / 終端機再重開**，新指令才會生效。

**確認安裝成功**：依序打這兩行，都要顯示版本號：
```bash
git --version
```
```bash
uv --version
```

PostgreSQL 確認方式：
- 🪟 Windows：開始選單搜尋得到 **pgAdmin 4** 就代表有裝
- 🍎 Mac：`psql --version` 有顯示版本號

---

### 步驟 2：設定 git 的名字（只需做一次）

commit 時會用這個名字記錄是誰寫的，**請用自己的 GitHub 帳號和信箱**：

```bash
git config --global user.name "你的GitHub帳號"
```
```bash
git config --global user.email "你的GitHub信箱"
```

---

### 步驟 3：接受 repo 邀請

到你的**信箱**找 GitHub 寄來的邀請信，點 **Accept invitation**。

> 沒收到的話，請 repo 擁有者到 Settings → Collaborators 加你。

---

### 步驟 4：把專案下載到電腦

1. 移動到你想放專案的資料夾（例如「文件」）：
   ```bash
   cd ~/Documents
   ```
2. 下載專案：
   ```bash
   git clone https://github.com/0jj123/se_final_demo.git
   ```
   > 🔑 如果跳出 GitHub 登入視窗，選 **Sign in with your browser**，在瀏覽器登入並按授權即可。只需登入一次，之後會記住。
3. 進入專案資料夾：
   ```bash
   cd se_final_demo
   ```
4. 用 VS Code 打開這個資料夾（之後都在 VS Code 的終端機打指令）：
   ```bash
   code .
   ```

✅ 成功：VS Code 左邊看得到 `main.py`、`README.md`、`routes` 等檔案

> 📌 **之後所有指令都要在 `se_final_demo` 資料夾裡執行。**VS Code 打開這個資料夾後，新開的終端機就會自動在這裡。

---

### 步驟 5：建立自己的設定檔 `.env`

1. 複製範本：

   🪟 Windows：
   ```powershell
   Copy-Item .env.example .env
   ```
   🍎 Mac：
   ```bash
   cp .env.example .env
   ```

2. 在 VS Code 左邊檔案列表點開 `.env`

3. 把 `你的密碼` 改成**步驟 1 安裝 PostgreSQL 時設定的密碼**，`Ctrl+S` / `Cmd+S` 存檔

改完應該長這樣（假設密碼是 `abc123`）：
```
DATABASE_URL=postgresql://postgres:abc123@localhost:5432/se_final
SECRET_KEY=change-me
```

> ⚠️ 密碼裡如果有 `@`，要改寫成 `%40`。例如密碼 `abc@123` → 寫成 `abc%40123`
>
> ⚠️ 檔名必須是 `.env`，不能是 `.env.txt`（不要用記事本另存新檔）

---

### 步驟 6：建立資料庫

打這一行就會自動**建立資料庫 + 匯入所有資料表**：
```bash
uv run --with-requirements requirements.txt python init_db.py
```

> 第一次執行會下載套件，要等一下。

✅ 成功：
```
✅ 已建立資料庫 se_final
✅ 已匯入 schema.sql，目前的資料表： rooms, users
```

❌ `密碼錯誤` → 回步驟 5 檢查 `.env` 的密碼

❌ `連不上 PostgreSQL` → PostgreSQL 沒安裝或沒啟動，回步驟 1

---

### 步驟 7：啟動網站確認能跑

1. 啟動：
   ```bash
   uv run --with-requirements requirements.txt fastapi dev main.py
   ```
2. 等到出現 `Application startup complete`
3. 打開瀏覽器，前往 👉 http://127.0.0.1:8000
4. 確認上方導覽列「首頁、空間查詢、預約借用、排課」都點得開
5. 點右上角「登入」，登入頁下方有 **Demo 測試帳號**表格，點一下就會自動填入帳密：

   | 身分 | 帳號 | 密碼 |
   |---|---|---|
   | 管理員 | `admin` | `admin123` |
   | 老師 | `teacher1` | `teacher1123` |
   | 老師 | `teacher2` | `teacher2123` |
   | 一般使用者 | `user1` | `user1123` |

   > 這些帳號是**第一次啟動網站時自動建立**的（終端機會顯示 `✅ 已建立 demo 帳號`），已經存在的同名帳號不會被覆蓋。帳密清單在 `demo_accounts.py`。
   > 想另外建一個自己的管理員：`uv run --with-requirements requirements.txt python create_admin.py`
6. 回到終端機按 `Ctrl + C` 關閉網站

> 🪟 Windows 第一次啟動如果跳出防火牆視窗，按「允許」。

---

### 步驟 8：建立你自己的分支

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
├── init_db.py         ← 建資料庫 + 匯入資料表（步驟 6 用）
├── schema.sql         ← 所有資料表（共用，各自在自己模組的區塊加表）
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
FastAPI（main.py、routes/）      ← 步驟 7 啟動的程式
          ↓
PostgreSQL 資料庫 se_final       ← 存資料的地方
          ↑
pgAdmin / Adminer / psql        ← 用來看資料表的工具（不是資料庫本身）
```

- **資料庫在每個人自己的電腦上**，GitHub 只存程式碼，所以每人都要做步驟 6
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

---

## 🏫 模組一：空間查詢與教室平面圖（負責：yuanchi）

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

## 📦 模組二：預約借用（負責：anita）

### 功能
- **教室預約**（`/booking/`）：選教室、日期、時段，可加借物品（投影筆、筆電）；送出前有確認視窗。申請時需填**申請人學號與姓名**（下次會自動帶入）。
- **我的借用紀錄**（`/booking/history`）：可修改待審核的預約、取消預約；可用關鍵字（教室、物品、編號、日期）與狀態按鈕**查詢**自己的紀錄。
- **預約管理**（`/booking/admin`，管理員）
  - **待處理**：待審核、今天要借出、借出中、逾期未還、損壞待處理的筆數，點一下只看那類。
  - **物品庫存**：每種物品「可借 N / 總數」，並顯示借出中（含逾期）、損壞／遺失的數量。
  - 卡片式清單：待處理的在上、已結束的在下；每張卡片一個下一步按鈕（審核／核對並借出／核對並歸還），點了跳出表單視窗。

### 預約規則
- 開始時間 24 小時前可直接申請；3～24 小時可申請但需另外聯絡系辦；不足 3 小時請洽系辦。
- 教室在該時段有課時不能送出、修改或核准（上課優先）。
- 待審核的預約可在開始前取消；已核准的需在開始前 12 小時取消，之後請洽系辦。
- 每間教室都配有一把鑰匙，**教室鑰匙不另外借用**，不會出現在借用物品與物品庫存中；需要多把鑰匙請洽系辦。

### 借還身分核對（yuanchi 新增）
- **借出**：管理員看學生證輸入學號，必須與申請人學號相同才能借出；不符會擋下並顯示原因。
- **歸還**：同樣核對學號，必須是借用人本人。
- 系統記錄領取、歸還的時間與學號（`checkout_student_id`、`return_student_id`），事後可查。
- 功能上線前的舊預約沒有學號，借出時會一併登記學號與姓名。

### 物品數量規則（yuanchi 新增）
- **同時段的申請**（待審核、已核准、還沒借出）會先佔數量，所以同一時段所有申請加起來不會超過總數；退件、取消後數量會還回來。
- **借出後到管理員按下「確認歸還」之前**，物品在所有時段都不能借；過了使用時間仍未歸還會標成「逾期未還」。提早歸還會立刻恢復。
- **借出時再檢查一次架上實際數量**，不夠就不能借出（例如前一位逾期未還）。

### 損壞處理（yuanchi 新增）
- 歸還時每種物品可填**損壞**與**遺失**數量（加起來不能超過借出數）和損壞說明。
- 有損壞或遺失時列入「損壞待處理」，**負責人為申請人**（顯示姓名、學號、帳號）。
- 損壞或遺失的物品會從可借數量扣除，直到管理員按「已賠償」或「已修好」才恢復。

### 資料表
- `bookings`：預約；狀態 `pending`／`approved`／`rejected`／`cancelled`，借還時間 `checked_out_at`、`returned_at`。
  - 新增：`applicant_student_id`、`applicant_name`（申請人）、`checkout_student_id`、`return_student_id`（借出／歸還時核對的學號）、`damage_note`、`damage_status`（`pending` 待處理／`compensated` 已賠償／`repaired` 已修好）。
- `items`：可借物品與總數量。
- `booking_items`：每筆預約借的物品與數量；新增 `damaged_quantity`、`lost_quantity`。

---

## 📅 模組三：排課（負責：JJ）

### 功能
- **課程管理**（`/schedule/`，老師、管理員）：新增、修改、刪除課程，每門課可以有多個上課時段（星期、時間、教室）。排課時，其他已經排好的課會以灰色顯示。老師只能看到和修改自己的課；管理員可以調整全部課程，並指派授課老師。
- **排課週日曆**（`/schedule/calendar`，管理員）：以週為單位檢視所有排課，可依教室、老師篩選；用滑鼠拖拉可以改星期與時間（整學期一起移動），有衝突的時段顯示紅色。
- **排課衝突**（`/schedule/conflicts`，管理員）：列出所有時間衝突的課程，以及撞到已核准預約的課程。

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
| `git` / `uv` 不是內部或外部命令（Windows）<br>`command not found`（Mac） | 沒安裝，或裝完沒重開 | 看步驟 1，裝完**關掉 VS Code 重開** |
| `Repository not found` / `Permission denied` / `403` | 沒接受邀請，或登入成別的 GitHub 帳號 | 看步驟 3；Windows 到「認證管理員」→ Windows 認證 → 刪掉 `git:https://github.com` 再重新登入 |
| `密碼錯誤` / `password authentication failed` | `.env` 密碼錯 | 看步驟 5 |
| `連不上 PostgreSQL` | PostgreSQL 沒裝或沒啟動 | 看步驟 1；🪟 Windows 開「服務」確認 `postgresql` 在執行中 |
| `database "se_final" does not exist` | 沒建資料庫 | 看步驟 6 |
| `KeyError: 'DATABASE_URL'` | 沒有 `.env` 檔 | 看步驟 5 |
| `Please tell me who you are` | git 沒設定名字 | 看步驟 2 |
| `Address already in use` | 網站已經在跑 | 去另一個終端機按 `Ctrl + C`，或關掉 VS Code 重開 |
| 網頁改了沒變 | 瀏覽器快取 | `Ctrl + Shift + R`（Mac：`Cmd + Shift + R`）強制重新整理 |
