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
| 📊 報價單管理 | 新增/編輯/複製/發送/接受/拒絕/轉訂單 |
| 📋 訂單管理 | 訂單狀態流（已確認→已交貨→已付款/已取消）|
| 👥 客戶管理 | CRUD + soft-delete |
| 📦 產品/服務 | CRUD + 14 筆空調種子 + import |
| 📊 儀表板 | 報價/訂單/客戶統計卡片 |
| 📈 報表分析 | 月度/客戶統計 |
| ⚙️ 系統設定 | 稅率/公司名稱/有效天數 |

## 技術

- 後端：FastAPI + SQLite（WAL 併發）
- 前端：單頁 SPA（sidebar + modal 表單）
- 安全：esc() XSS / _safe() 公式防護 / RBAC viewer 403
- 測試：91/91 pytest

## 專案結構

```
ac-quotation/
├── main.py                  # FastAPI 入口
├── app/
│   ├── routes/              # API 路由（auth/customers/products/quotes/orders/stats/report/export）
│   ├── services/            # 業務邏輯（quote 試算/order 狀態機）
│   ├── models.py            # Pydantic 模型
│   └── database.py          # SQLite 連線管理
├── static/
│   ├── js/                  # 前端 JS（app.js + modals/）
│   └── css/                 # 樣式
├── tests/                   # 91 支 pytest
├── scripts/                 # 監控 + Tailscale Funnel 腳本
├── docs/                    # 維護文件
└── .hermes/plans/           # 本地 plan（不進版控）
```
