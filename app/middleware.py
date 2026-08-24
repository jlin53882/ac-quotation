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
        response.headers["Cache-Control"] = "public, max-age=3600"
    return response


async def csrf_origin_middleware(request, call_next):
    """CSRF Origin 檢查（write 端點）。"""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("origin", "")
        referer = request.headers.get("referer", "")
        host = request.headers.get("host", "")
        if origin and host not in origin and referer and host not in referer:
            from fastapi.responses import JSONResponse
            return JSONResponse(status_code=403, content={"detail": "CSRF origin mismatch"})
    return await call_next(request)


async def security_headers_middleware(request, call_next):
    """安全標頭。"""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response
