# -*- coding: utf-8 -*-
"""
資料庫層
========
get_db(): 開啟 SQLite 連線（四項 PRAGMA + timeout 併發調校）
init_db(): 建立資料表 + schema migration + seed data
"""
import json
import os
import sqlite3

from app.config import DB_PATH


def get_db():
    """開啟 SQLite 連線（row_factory=Row + 啟用外鍵 + WAL 併發調校）。

    四項 PRAGMA + timeout（hvac-inventory v11 實戰根治 database is locked）：
    - connect timeout=10: 連線逾時
    - foreign_keys=ON: FK 約束生效
    - journal_mode=WAL: 讀寫不互擋（持久設定，重複執行無害）
    - busy_timeout=10000: 鎖競爭等 10 秒不直接拋
    - synchronous=NORMAL: WAL 下 NORMAL 已安全，寫入更快

    鐵則：所有寫入端點一律 try/finally conn.close()，例外時也要 close。"""
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def init_db():
    """建立所有資料表與索引 + seed data。"""
    conn = get_db()
    try:
        _exec_init(conn)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _exec_init(conn):
    """init_db 主體（conn 已開）：schema + migration + seed。"""
    conn.executescript("""
    -- 帳號
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        display_name TEXT DEFAULT '',
        role TEXT NOT NULL DEFAULT 'admin',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        token TEXT UNIQUE NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        expires_at TIMESTAMP NOT NULL
    );
    -- 系統設定（key-value）
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    -- 客戶
    CREATE TABLE IF NOT EXISTS customers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        contact TEXT DEFAULT '',
        phone TEXT DEFAULT '',
        email TEXT DEFAULT '',
        address TEXT DEFAULT '',
        is_deleted INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    -- 產品/服務
    CREATE TABLE IF NOT EXISTS products_services (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        spec TEXT DEFAULT '',
        unit TEXT NOT NULL DEFAULT '式',
        unit_price REAL NOT NULL DEFAULT 0,
        category TEXT DEFAULT '',
        is_service INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    -- 報價單主檔
    CREATE TABLE IF NOT EXISTS quotes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        quote_no TEXT UNIQUE NOT NULL,
        customer_id INTEGER NOT NULL REFERENCES customers(id),
        quote_date TEXT NOT NULL,
        expiry_date TEXT NOT NULL,
        project_name TEXT DEFAULT '',
        status TEXT NOT NULL DEFAULT 'draft',
        subtotal REAL NOT NULL DEFAULT 0,
        discount_amount REAL NOT NULL DEFAULT 0,
        discount_pct REAL NOT NULL DEFAULT 0,
        pre_tax REAL NOT NULL DEFAULT 0,
        tax_rate REAL NOT NULL DEFAULT 0.05,
        tax REAL NOT NULL DEFAULT 0,
        total REAL NOT NULL DEFAULT 0,
        remark TEXT DEFAULT '',
        created_by INTEGER REFERENCES users(id),
        sent_at TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS quote_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        quote_id INTEGER NOT NULL REFERENCES quotes(id) ON DELETE CASCADE,
        line_no INTEGER NOT NULL,
        name TEXT NOT NULL,
        spec TEXT DEFAULT '',
        qty REAL NOT NULL DEFAULT 1,
        unit TEXT NOT NULL DEFAULT '式',
        unit_price REAL NOT NULL DEFAULT 0,
        discount_pct REAL NOT NULL DEFAULT 0,
        subtotal REAL NOT NULL DEFAULT 0
    );
    -- 訂單
    CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_no TEXT UNIQUE NOT NULL,
        quote_id INTEGER REFERENCES quotes(id),
        customer_id INTEGER NOT NULL REFERENCES customers(id),
        order_date TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'confirmed',
        total REAL NOT NULL DEFAULT 0,
        remark TEXT DEFAULT '',
        created_by INTEGER REFERENCES users(id),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_quote_unique
        ON orders(quote_id) WHERE quote_id IS NOT NULL;
    CREATE TABLE IF NOT EXISTS order_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
        line_no INTEGER NOT NULL,
        name TEXT NOT NULL,
        spec TEXT DEFAULT '',
        qty REAL NOT NULL DEFAULT 1,
        unit TEXT DEFAULT '式',
        unit_price REAL NOT NULL DEFAULT 0,
        subtotal REAL NOT NULL DEFAULT 0
    );
    -- 產品分類
    CREATE TABLE IF NOT EXISTS product_categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE NOT NULL,
        sort_order INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)
    conn.commit()

    # --- migration: quotes.address ---
    cols = [r[1] for r in conn.execute("PRAGMA table_info(quotes)").fetchall()]
    if "address" not in cols:
        conn.execute("ALTER TABLE quotes ADD COLUMN address TEXT DEFAULT ''")
    conn.commit()

    # Seed settings（單一 seed 來源，init_db 寫入）
    _seed_settings(conn)
    # Seed products
    _seed_products(conn)
    # Seed categories
    _seed_categories(conn)
    # Seed admin user（若無）
    _seed_admin(conn)


def _seed_settings(conn):
    """種子設定（Phase 1 即提供稅率/公司名供 Phase 3 報價使用）。"""
    defaults = {
        "tax_rate": "0.05",
        "company_name": "振佳空調",
        "default_validity_days": "30",
    }
    for key, val in defaults.items():
        conn.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            (key, val),
        )
    conn.commit()


def _seed_products(conn):
    """種子空調產品/服務（唯一 seed 來源 data/seed_products.json）。"""
    # 若已存在產品則跳過
    row = conn.execute("SELECT COUNT(*) AS cnt FROM products_services").fetchone()
    if row["cnt"] > 0:
        return

    seed_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "data",
        "seed_products.json",
    )
    if not os.path.exists(seed_path):
        return

    with open(seed_path, encoding="utf-8") as f:
        items = json.load(f)

    for item in items:
        conn.execute(
            """INSERT INTO products_services
               (name, spec, unit, unit_price, category, is_service)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                item["name"],
                item.get("spec", ""),
                item.get("unit", "式"),
                item.get("unit_price", 0),
                item.get("category", ""),
                1 if item.get("is_service") else 0,
            ),
        )
    conn.commit()


def _seed_categories(conn):
    """預設分類清單（已有則跳過）。"""
    row = conn.execute("SELECT COUNT(*) AS cnt FROM product_categories").fetchone()
    if row["cnt"] > 0:
        return
    defaults = [
        ("冷氣主機", 1), ("室內機", 2), ("冷媒配管", 3),
        ("排水系統", 4), ("電氣材料", 5), ("安裝工程", 6),
        ("維修保養", 7), ("其他", 99),
    ]
    for name, order in defaults:
        conn.execute(
            "INSERT INTO product_categories (name, sort_order) VALUES (?, ?)",
            (name, order),
        )
    conn.commit()


def _seed_admin(conn):
    """若無 admin 帳號則建立（hvac-inventory 預設 admin/admin123）。"""
    row = conn.execute("SELECT COUNT(*) AS cnt FROM users WHERE username='admin'").fetchone()
    if row["cnt"] > 0:
        return

    import hashlib

    pw_hash = hashlib.sha256("admin123".encode()).hexdigest()
    conn.execute(
        "INSERT INTO users (username, password_hash, display_name, role) VALUES (?, ?, ?, ?)",
        ("admin", pw_hash, "管理員", "admin"),
    )
    conn.commit()
