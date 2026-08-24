# 空調報價系統

振佳空調報價管理平台。FastAPI + SQLite，可本機 + 外網使用。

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
外網啟動.bat  # Tailscale Funnel → quote.tail13203e.ts.net → :8001
```

## 功能模組

| 模組 | 說明 |
|------|------|
| 📊 報價單管理 | 新增/編輯/複製/發送/接受/拒絕/轉訂單 |
| 📋 訂單管理 | 訂單狀態流（已確認→已交貨→已付款/已取消）|
| 👥 客戶管理 | CRUD + soft-delete |
| 📦 產品/服務 | CRUD + 12 筆空調種子 + import |
| 📊 儀表板 | 報價/訂單/客戶統計卡片 |
| 📈 報表分析 | 月度/客戶統計 |
| ⚙️ 系統設定 | 稅率/公司名稱/有效天數 |

## 技術

- 後端：FastAPI + SQLite（WAL 併發）
- 前端：單頁 SPA（sidebar + modal 表單）
- 安全：esc() XSS / _safe() 公式防護 / RBAC viewer 403
- 測試：87/87 pytest
- 端口：8001（不撞 hvac 庫存 8000）
