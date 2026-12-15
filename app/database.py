# -*- coding: utf-8 -*-
"""
資料庫層
========
get_db(): 開啟 SQLite 連線（isolation_level=None，交易由 tx() 明確控制）
tx():     寫入交易（BEGIN IMMEDIATE，例外自動 ROLLBACK，一律 close）
init_db(): 建立/遷移 schema + seed
"""
import contextlib
import os
import sqlite3
from datetime import datetime

import app.config as app_config


def _connect(path=None):
    conn = sqlite3.connect(path or app_config.DB_PATH, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA recursive_triggers = ON")  # 讓 INSERT OR REPLACE 也會觸發 DELETE trigger
    return conn


def get_db():
    """唯讀連線。一開始就 BEGIN：同一個請求內的所有讀取共用同一個資料庫快照（WAL），
    不會讀到「前半段是舊資料、後半段是新資料」的混合結果。呼叫端須 close（會回滾）。寫入請改用 tx()。"""
    conn = _connect()
    conn.execute("BEGIN")
    return conn


@contextlib.contextmanager
def tx():
    """寫入交易：BEGIN IMMEDIATE 先取得寫鎖，讀取驗證與寫入在同一個鎖內，避免競態。"""
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def next_no(conn, prefix: str, day: str) -> str:
    """產生編號 PREFIX-YYMMDD-NNN（需在 tx() 內呼叫；計數器與資料同交易，不會重號）。"""
    name = f"{prefix}:{day}"
    conn.execute("INSERT OR IGNORE INTO counters(name, value) VALUES (?, 0)", (name,))
    conn.execute("UPDATE counters SET value = value + 1 WHERE name = ?", (name,))
    n = conn.execute("SELECT value FROM counters WHERE name = ?", (name,)).fetchone()["value"]
    return f"{prefix}-{day}-{n:03d}"


def init_db():
    """建立所有資料表（含 v1→v2 遷移）與 seed。"""
    from app.migrate import migrate
    migrate(app_config.DB_PATH)
    conn = _connect()
    try:
        _seed(conn)
    finally:
        conn.close()


SETTING_DEFAULTS = {
    "tax_rate": "0.05",
    "company_name": "振佳空調",
    "default_validity_days": "7",
    "default_payment_terms": "完工後付款",
    "default_warranty_text": "清洗與保養項目無保固",
    "default_customer_note": "到府時依現場狀況，如需追加項目，另行報價並經您確認後才施工。",
    "followup_months": "9",
    "photo_categories": "設備外觀,銘牌,安裝環境,現勘,故障,施工前,施工中,施工後,驗收,其他",
    "service_types": "清洗,維修,新機安裝,定期保養,檢測",
    "units": "式,台,套,片,次,組,米",
}


def _seed(conn):
    for key, val in SETTING_DEFAULTS.items():
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, val))
    # 只有「完全沒有任何帳號」時才建立預設管理員（刪掉 admin 後不會再復活）
    row = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()
    if row["c"] == 0:
        from app.security import hash_password
        conn.execute(
            "INSERT INTO users (username, password_hash, display_name, role, must_change_pw) VALUES (?,?,?,?,1)",
            ("admin", hash_password("admin123"), "管理者", "admin"),
        )
