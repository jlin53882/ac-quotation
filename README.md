# 空調報價系統

振佳空調報價管理平台。FastAPI + SQLite，可本機 + 外網使用。

## 啟動

```
setup.bat   # 首次安裝（建立 venv + 安裝套件）
start.bat   # 啟動系統（port 8001）
```

- 本機：`http://127.0.0.1:8001`
- 預設帳號：admin / admin123

## 外網

```
外網啟動.bat  # Tailscale Funnel → quote.tail13203e.ts.net → :8001
```

## 測試

```
.venv\Scripts\python.exe -m pytest tests/ -v
```

## 技術

- 後端：FastAPI + SQLite（WAL 併發）
- 前端：單頁 SPA（static/index.html + JS 模組）
- 端口：8001（不撞 hvac 庫存 8000）
