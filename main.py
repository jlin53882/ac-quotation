# -*- coding: utf-8 -*-
"""
空調報價系統 - 後端入口
========================
FastAPI 薄壳：建 app + 掛 router + 靜態 + 版本號自動化
Port: 8001
"""
import datetime
import os
import re

from fastapi import Depends, FastAPI
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

import app.config as app_config
from app.config import STATIC_DIR
from app.middleware import cache_control_middleware, csrf_origin_middleware, security_headers_middleware
from app.database import get_db, init_db
from app.routes.auth import router as auth_router, authenticate, require_write
from app.routes import customers, products_services, settings, quotes, orders, stats, report, export, categories
from app.services.auth import cleanup_expired


# --- lifespan: 啟動初始化 ---
from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    cleanup_expired()
    yield


app = FastAPI(title="空調報價系統", version="1.7.0", lifespan=lifespan)

# --- middleware ---
app.middleware("http")(cache_control_middleware)
app.middleware("http")(csrf_origin_middleware)
app.middleware("http")(security_headers_middleware)


# --- 健康檢查 ---
@app.get("/health")
def health():
    return {"status": "ok", "time": datetime.datetime.now().isoformat()}


# --- 掛載路由 ---
# auth：login 公開，me/logout/password 需登入（內部自行 authenticate）
app.include_router(auth_router)

# 所有 API 路由：需登入
for _r in (customers.router, products_services.router, settings.router, quotes.router, orders.router, stats.router, report.router, export.router, categories.router):
    app.include_router(_r, dependencies=[Depends(authenticate)])


# --- 靜態資源版本化（mtime 自動版本號）---
_STATIC_RE = re.compile(r'(/static/[^"\'? >]+?)(\?v=[^"\' >]*)?(?=["\' >])')

def _versioned_html(path: str) -> Response:
    """回傳 HTML，static 資源 ?v=N 動態換成 mtime。"""
    with open(path, encoding="utf-8") as fh:
        html = fh.read()
    def _swap(m):
        url = m.group(1)
        fp = os.path.join(STATIC_DIR, url[len("/static/"):])
        if os.path.exists(fp):
            return f"{url}?v={int(os.path.getmtime(fp))}"
        return m.group(0)
    html = _STATIC_RE.sub(_swap, html)
    return Response(html, media_type="text/html")


@app.get("/")
def index():
    idx = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(idx):
        return _versioned_html(idx)
    return Response("<h1>空調報價系統 API</h1><p>前端尚未建立</p>", media_type="text/html")


@app.get("/login.html")
def login_page():
    idx = os.path.join(STATIC_DIR, "login.html")
    if os.path.exists(idx):
        return _versioned_html(idx)
    return Response("<h1>登入頁不存在</h1>", media_type="text/html")


# --- 靜態目錄（放在最後）---
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
