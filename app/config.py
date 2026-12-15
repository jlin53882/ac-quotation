# -*- coding: utf-8 -*-
"""
路徑與環境設定
==============
"""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "quote.db")
STATIC_DIR = os.path.join(BASE_DIR, "static")
EXPORT_DIR = os.path.join(BASE_DIR, "exports")
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
# 使用預設密碼（admin123）登入後，必須先改密碼才能使用其他功能（對外開放時的保險）
ENFORCE_PW_CHANGE = os.environ.get("AC_ENFORCE_PW_CHANGE", "1") != "0"

os.makedirs(STATIC_DIR, exist_ok=True)
os.makedirs(EXPORT_DIR, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)
