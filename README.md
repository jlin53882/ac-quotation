# 空調報價系統

空調工程報價管理平台。FastAPI + SQLite，可本機 + 外網使用。

## 快速開始

```bash
# 首次安裝
setup.bat

# 啟動（port 8001）
start.bat

# 測試
env -u PYTHONPATH .venv/Scripts/python.exe -m pytest tests/ -v
```

- 本機：`http://127.0.0.1:8001`
- 預設帳號：admin / admin123

## 外網

```bash
外網啟動.bat  # Tailscale Funnel → https://node.tail13203e.ts.net:8443
```

### Discord 通知設定（選用）

複製 `webhook.local.ps1.example` 為 `webhook.local.ps1`，填入你的 Discord webhook URL：

```powershell
# webhook.local.ps1
$env:DISCORD_WEBHOOK_URL = "https://discord.com/api/webhooks/你的ID/你的TOKEN"
```

設定後，外網啟動時會自動推播通知到 Discord 頻道。

## 功能模組

| 模組 | 說明 |
|------|------|
| 📊 報價單管理 | 新增/編輯/複製/發送/退回/接受/拒絕/轉訂單/查看詳情/刪除 |
| 📋 訂單管理 | 查看詳情/狀態流（已確認→已交貨→已付款/已取消）/刪除 |
| 👥 客戶管理 | CRUD + 連鎖刪除（含關聯報價/訂單確認） |
| 📦 產品/服務 | CRUD + 空調種子資料 + import |
| 📂 產品分類 | CRUD + 自動建立去重 |
| 📊 儀表板 | 報價/訂單/客戶統計卡片 |
| 📈 報表分析 | 月度/客戶統計 + Excel 匯出 |
| ⚙️ 系統設定 | 稅率/公司名稱/有效天數/產品分類管理 |

## 報價單狀態流程

```
草稿(draft) → 發送(sent) → 客戶接受(accepted) → 轉成訂單(converted)
                          ↘ 退回編輯 → 回到 draft
                          → 客戶拒絕(rejected)
                          → 過期(expired)
```

| 狀態 | 意思 | 可執行操作 |
|------|------|-----------|
| **草稿** draft | 還在編輯中，沒給客戶看 | 編輯明細、換客戶、發送、刪除 |
| **已發送** sent | 已經給客戶看了 | 退回編輯、接受、拒絕 |
| **已接受** accepted | 客戶同意這個報價 | 轉成訂單、刪除 |
| **已轉訂單** converted | 已經變成正式訂單 | 終態，不能再改 |
| **已拒絕** rejected | 客戶不要了 | 終態 |
| **已失效** expired | 超過有效期客戶沒回覆 | 終態（自動判定） |

### 轉成訂單

點「📋 轉訂單」時，系統自動：
1. 建立一筆訂單（orders 表）— 帶上客戶、日期、來源報價單
2. 複製所有明細（order_items 表）— 從 quote_items 複製過來
3. 報價單狀態改為 `converted` — 不能再改了
4. 訂單出現在訂單管理頁 — 可以追蹤交貨/付款狀態

## 含稅設定

報價表單底部有「🏷️ 含稅 5%：ON/OFF」切換開關：
- **ON**（預設）：總計 = 小計 + 5% 稅金
- **OFF**：總計 = 小計（不含稅）

切換後數值即時計算，送出時同步存進資料庫。

## 自動建立規則

- **新增客戶**：輸入不存在的客戶名稱 → 自動建立
- **新增分類**：輸入不存在的分類名稱 → 自動建立
- **重複處理**：名稱已存在 → 回傳已有 ID，不重複建立

## 刪除規則

| 對象 | 規則 |
|------|------|
| 客戶 | 顯示關聯確認（N 張報價單、M 張訂單）→ 確認後連鎖刪除 |
| 報價單 | 任何狀態都可刪除（連鎖刪除明細 + 取消訂單關聯）|
| 訂單 | 任何狀態都可刪除（連鎖刪除明細）|

## 技術

- 後端：FastAPI + SQLite（WAL 併發）
- 前端：單頁 SPA（sidebar + modal 表單）
- 安全：esc() XSS / _safe() 公式防護 / RBAC viewer 403
- 測試：110/110 pytest

## 專案結構

```
ac-quotation/
├── main.py                  # FastAPI 入口
├── app/
│   ├── routes/              # API 路由
│   │   ├── auth.py          # 登入/改密碼
│   │   ├── customers.py     # 客戶 CRUD + 連鎖刪除
│   │   ├── products_services.py  # 產品/服務 CRUD
│   │   ├── categories.py    # 產品分類 CRUD
│   │   ├── quotes.py        # 報價單 CRUD + 狀態機 + 試算
│   │   ├── orders.py        # 訂單 CRUD + 狀態流
│   │   ├── settings.py      # 系統設定
│   │   ├── stats.py         # 儀表板統計
│   │   ├── report.py        # 報表分析
│   │   └── export.py        # Excel 匯出
│   ├── services/            # 業務邏輯
│   │   ├── quote.py         # 試算公式 + 狀態機守衛
│   │   └── auth.py          # 認證邏輯
│   ├── models.py            # Pydantic 模型
│   ├── database.py          # SQLite 連線管理
│   └── middleware.py        # 中間件
├── static/
│   ├── js/
│   │   ├── app.js           # 主 JS（列表+操作+詳情 Modal）
│   │   ├── modals/
│   │   │   └── quote-form.js  # 報價表單（含稅開關+即時計算）
│   │   ├── settings.js      # 設定頁
│   │   ├── api.js           # API 呼叫工具
│   │   └── auth.js          # 登入
│   └── css/                 # 樣式
├── tests/                   # 110 支 pytest
├── scripts/                 # 監控 + Tailscale Funnel 腳本
├── docs/                    # 維護文件
├── data/                    # 種子資料
└── .hermes/plans/           # 本地 plan（不進版控）
```
