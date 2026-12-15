# -*- coding: utf-8 -*-
"""
HTTP Middleware
==============
cache_control / csrf_origin / security_headers
"""
import re


async def cache_control_middleware(request, call_next):
    """Cache-Control：HTML no-cache，static 短快取。"""
    response = await call_next(request)
    path = request.url.path
    if path in ("/", "/login.html"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    elif path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


async def csrf_origin_middleware(request, call_next):
    """CSRF：寫入請求的 Origin/Referer 主機必須與 Host 完全相同；
    以 cookie 認證（沒有 Authorization 標頭）的寫入若兩者都沒有 → 拒絕。"""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        from urllib.parse import urlsplit
        from fastapi.responses import JSONResponse
        host = request.headers.get("host", "")
        origin = request.headers.get("origin", "")
        referer = request.headers.get("referer", "")
        src = origin or referer
        bad = False
        if src:
            bad = urlsplit(src).netloc != host
        elif request.cookies.get("sid") and not request.headers.get("authorization"):
            bad = True
        if bad:
            return JSONResponse(status_code=403, content={"detail": "CSRF origin mismatch"})
    return await call_next(request)


async def security_headers_middleware(request, call_next):
    """安全標頭。"""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response
