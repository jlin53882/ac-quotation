# -*- coding: utf-8 -*-
"""
遷移：舊版（v1：quotes/orders 平面結構）→ v2（案件為中心）
=========================================================
原則
- 客戶資料 100% 保留（含已封存的），欄位只增不改。
- 舊報價/訂單/產品表改名為 legacy_*（保留原始資料），並把舊報價轉成案件+報價版本。
- 冪等：以 schema_meta.version 判斷；外鍵關閉須在交易外；整段在 BEGIN IMMEDIATE 內，失敗整個回滾。
- 轉換前自動複製一份 quote.db.bak-pre-v2（已存在則不覆蓋）。
"""
import json
import os
import re
import shutil
import sqlite3
from datetime import datetime

from app.schema import BASE_DDL, V2_DDL, TRIGGERS, SCHEMA_VERSION
from app.services.pricing import line_amount, rnd, totals

LEGACY_TABLES = ["quote_items", "quotes", "order_items", "orders", "products_services", "product_categories"]

CUSTOMER_EXTRA_COLS = [
    ("type", "TEXT NOT NULL DEFAULT 'individual'"),
    ("phone_norm", "TEXT NOT NULL DEFAULT ''"),
    ("notes", "TEXT NOT NULL DEFAULT ''"),
    ("updated_at", "TIMESTAMP"),
]


def normalize_phone(p: str) -> str:
    d = re.sub(r"\D", "", p or "")
    if d.startswith("886"):
        d = "0" + d[3:]
    return d


def _tables(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _cols(conn, table):
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def _version(conn) -> int:
    if "schema_meta" not in _tables(conn):
        return 0
    row = conn.execute("SELECT value FROM schema_meta WHERE key='version'").fetchone()
    return int(row[0]) if row else 0


def _flag_default_pw(conn):
    """仍使用預設密碼的帳號：標記必須改密碼，並清掉其既有登入狀態。"""
    from app.security import verify_password
    for r in conn.execute("SELECT id,password_hash FROM users").fetchall():
        if verify_password("admin123", r[1]):
            conn.execute("UPDATE users SET must_change_pw=1 WHERE id=?", (r[0],))
            conn.execute("DELETE FROM sessions WHERE user_id=?", (r[0],))


def _fix_users(conn):
    """既有 v2 的相容補強（單一交易）：補欄、舊角色轉換、預設密碼標記。"""
    if "users" not in _tables(conn):
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        if "must_change_pw" not in _cols(conn, "users"):
            conn.execute("ALTER TABLE users ADD COLUMN must_change_pw INTEGER NOT NULL DEFAULT 0")
        if not conn.execute("SELECT 1 FROM schema_meta WHERE key='pwflag_done'").fetchone():
            _flag_default_pw(conn)  # 以獨立記號控管：只掃一次（含「欄位已存在但從未掃過」的資料庫）
            conn.execute("INSERT INTO schema_meta(key,value) VALUES('pwflag_done','1')")
        conn.execute("UPDATE users SET role='staff' WHERE role IS NULL OR role NOT IN ('admin','staff','tech','viewer')")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def _ensure_user_cols(conn):
    if "must_change_pw" not in _cols(conn, "users"):
        conn.execute("ALTER TABLE users ADD COLUMN must_change_pw INTEGER NOT NULL DEFAULT 0")
    if "active" not in _cols(conn, "users"):
        conn.execute("ALTER TABLE users ADD COLUMN active INTEGER NOT NULL DEFAULT 1")
    if "last_login_at" not in _cols(conn, "users"):
        conn.execute("ALTER TABLE users ADD COLUMN last_login_at TIMESTAMP")


def _ensure_case_cols(conn):
    if "cases" in _tables(conn) and "source" not in _cols(conn, "cases"):
        conn.execute("ALTER TABLE cases ADD COLUMN source TEXT NOT NULL DEFAULT ''")


def _ensure_customer_cols(conn):
    have = _cols(conn, "customers")
    for name, ddl in CUSTOMER_EXTRA_COLS:
        if name not in have:
            conn.execute(f"ALTER TABLE customers ADD COLUMN {name} {ddl}")
    conn.execute("UPDATE customers SET updated_at = COALESCE(updated_at, created_at, datetime('now'))")
    for r in conn.execute("SELECT id, phone FROM customers WHERE phone_norm = '' AND phone <> ''").fetchall():
        conn.execute("UPDATE customers SET phone_norm=? WHERE id=?", (normalize_phone(r["phone"]), r["id"]))
    conn.execute("CREATE INDEX IF NOT EXISTS ix_customers_phone ON customers(phone_norm)")


def _ensure_additive_cols(conn):
    """已是目前版本的資料庫：只補「新增欄位」（單一交易、冪等、不動既有資料）。"""
    need = ("users" in _tables(conn) and not {"active", "last_login_at"} <= set(_cols(conn, "users"))) or \
           ("cases" in _tables(conn) and "source" not in _cols(conn, "cases")) or \
           ("completion_report_photos" in _tables(conn) and "row_no" not in _cols(conn, "completion_report_photos"))
    if not need:
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        if "users" in _tables(conn):
            _ensure_user_cols(conn)
        _ensure_case_cols(conn)
        if "completion_report_photos" in _tables(conn) and "row_no" not in _cols(conn, "completion_report_photos"):
            conn.execute("ALTER TABLE completion_report_photos ADD COLUMN row_no INTEGER CHECK (row_no IS NULL OR row_no >= 0)")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def migrate(db_path: str):
    existed = os.path.exists(db_path) and os.path.getsize(db_path) > 0
    conn = sqlite3.connect(db_path, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout = 10000")
        conn.execute("PRAGMA journal_mode = WAL")
        if _version(conn) > SCHEMA_VERSION:
            raise RuntimeError(f"資料庫版本 {_version(conn)} 比此程式（{SCHEMA_VERSION}）新，請升級程式，拒絕啟動以免覆寫規則")
        if _version(conn) == SCHEMA_VERSION:
            _fix_users(conn)
            _ensure_additive_cols(conn)
            _refresh_triggers(conn)  # trigger 定義可能隨版本更新；DROP/CREATE 冪等
            return
        legacy = "quotes" in _tables(conn) and "case_id" not in _cols(conn, "quotes")
        if existed and legacy:
            bak = db_path + ".bak-pre-v2"
            if os.path.exists(bak):  # 既有備份可能是舊的：保留為 .prev，永遠以「遷移當下」的內容重新備份
                os.replace(bak, bak + ".prev-" + datetime.now().strftime("%Y%m%d%H%M%S"))
            _backup(conn, bak)

        conn.execute("PRAGMA foreign_keys = OFF")  # 必須在交易外
        conn.execute("BEGIN IMMEDIATE")
        try:
            if _version(conn) >= SCHEMA_VERSION:  # 取得寫鎖後重查
                conn.execute("ROLLBACK")
                return
            tabs = _tables(conn)
            if legacy:
                for t in LEGACY_TABLES:
                    if t in tabs:
                        conn.execute(f"ALTER TABLE {t} RENAME TO legacy_{t}")
            for stmt in _split(BASE_DDL):
                conn.execute(stmt)
            _ensure_customer_cols(conn)
            _ensure_user_cols(conn)
            for stmt in _split(V2_DDL):
                conn.execute(stmt)
            _ensure_case_cols(conn)
            for stmt in _split_triggers(TRIGGERS):
                conn.execute(stmt)
            if legacy:
                _convert_legacy(conn)
                conn.execute("DELETE FROM sessions")  # 舊登入狀態一律作廢，重新登入才會套用新規則
            _flag_default_pw(conn)
            conn.execute("INSERT INTO schema_meta(key,value) VALUES('pwflag_done','1') ON CONFLICT(key) DO NOTHING")
            conn.execute("UPDATE users SET role='staff' WHERE role IS NULL OR role NOT IN ('admin','staff','tech','viewer')")
            conn.execute(
                "INSERT INTO schema_meta(key,value) VALUES('version',?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(SCHEMA_VERSION),))
            bad = conn.execute("PRAGMA foreign_key_check").fetchall()
            if bad:
                raise RuntimeError(f"migration foreign_key_check failed: {[tuple(b) for b in bad][:5]}")
            import hashlib
            conn.execute("INSERT INTO schema_meta(key,value) VALUES('triggers_hash',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                         (hashlib.sha256(TRIGGERS.encode("utf-8")).hexdigest(),))
            conn.execute("COMMIT")
        except BaseException:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
    finally:
        conn.close()


def _backup_ok(conn, path: str) -> bool:
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return False
    try:
        chk = sqlite3.connect(path)
        try:
            return (chk.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                    and chk.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
                    == conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0])
        finally:
            chk.close()
    except sqlite3.Error:
        return False


def _backup(conn, dest: str):
    """用 SQLite Backup API 做一致性備份（含 WAL 內已提交資料），並驗證可讀、客戶筆數一致。"""
    tmp = dest + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    out = sqlite3.connect(tmp)
    try:
        conn.backup(out)
    finally:
        out.close()
    chk = sqlite3.connect(tmp)
    try:
        ok = chk.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        n_bak = chk.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        n_src = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
    finally:
        chk.close()
    if not ok or n_bak != n_src:
        os.remove(tmp)
        raise RuntimeError("migration backup verification failed")
    os.replace(tmp, dest)


def _refresh_triggers(conn):
    import hashlib
    digest = hashlib.sha256(TRIGGERS.encode("utf-8")).hexdigest()
    row = conn.execute("SELECT value FROM schema_meta WHERE key='triggers_hash'").fetchone()
    if row and row[0] == digest:
        return  # 定義沒變，不取寫鎖
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("INSERT INTO schema_meta(key,value) VALUES('triggers_hash',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (digest,))
        for stmt in _split_triggers(TRIGGERS):
            conn.execute(stmt)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def _split(ddl: str):
    return [s.strip() for s in ddl.split(";\n") if s.strip()]


def _split_triggers(ddl: str):
    """trigger 內含分號，以 'END;' / 單行 DROP 切分。"""
    out, buf = [], []
    for line in ddl.splitlines():
        if not line.strip() and not buf:
            continue
        buf.append(line)
        s = line.strip()
        if s.upper().startswith("DROP TRIGGER") or s.upper().endswith("END;"):
            out.append("\n".join(buf).strip().rstrip(";"))
            buf = []
    return [o for o in out if o]


# ---------------------------------------------------------------- 舊資料轉換

def _convert_legacy(conn):
    now = datetime.now().isoformat(timespec="seconds")
    # 1) 客戶地址
    for c in conn.execute("SELECT id, address, contact, phone FROM customers").fetchall():
        if (c["address"] or "").strip():
            conn.execute(
                "INSERT OR IGNORE INTO addresses(customer_id,label,address,contact_name,contact_phone,legacy_customer_id) "
                "VALUES (?,?,?,?,?,?)",
                (c["id"], "主要地址", c["address"].strip(), c["contact"] or "", c["phone"] or "", c["id"]),
            )
    # 2) 產品 → 常用項目
    cats = {}
    if "legacy_product_categories" in _tables(conn):
        cats = {r["name"]: 1 for r in conn.execute("SELECT name FROM legacy_product_categories")}
    for p in conn.execute("SELECT * FROM legacy_products_services").fetchall():
        name = p["name"] + (f"（{p['spec']}）" if p["spec"] else "")
        conn.execute(
            "INSERT OR IGNORE INTO catalog_items(name,service_type,unit,default_price,legacy_product_id) VALUES (?,?,?,?,?)",
            (name, p["category"] or "", p["unit"] or "式", rnd(p["unit_price"]) if p["unit_price"] is not None else None, p["id"]),
        )
    # 3) 舊報價 → 案件 + 報價 + v1
    order_by_quote = {}
    if "legacy_orders" in _tables(conn):
        for o in conn.execute("SELECT * FROM legacy_orders").fetchall():
            order_by_quote[o["quote_id"]] = o
    for q in conn.execute("SELECT * FROM legacy_quotes ORDER BY id").fetchall():
        cust = conn.execute("SELECT * FROM customers WHERE id=?", (q["customer_id"],)).fetchone()
        if not cust:
            continue
        addr_text = (q["address"] or "").strip() or (cust["address"] or "").strip() or "（舊資料未填地址）"
        arow = conn.execute(
            "SELECT id FROM addresses WHERE customer_id=? AND address=? ORDER BY id LIMIT 1", (cust["id"], addr_text)
        ).fetchone()
        if arow:
            addr_id = arow["id"]
        else:
            addr_id = conn.execute(
                "INSERT INTO addresses(customer_id,label,address) VALUES (?,?,?)", (cust["id"], "舊報價地址", addr_text)
            ).lastrowid
        day = (q["quote_date"] or now[:10]).replace("-", "")[2:8]
        case_no = f"C-{day}-L{q['id']:03d}"
        status = q["status"]
        case_status = "open"
        conn.execute(
            "INSERT INTO cases(case_no,customer_id,address_id,service_type,title,description,status,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (case_no, cust["id"], addr_id, "", q["project_name"] or "", f"由舊版報價 {q['quote_no']} 轉入", case_status,
             q["created_at"] or now, q["updated_at"] or now),
        )
        case_id = conn.execute("SELECT id FROM cases WHERE case_no=?", (case_no,)).fetchone()["id"]
        qid = conn.execute(
            "INSERT INTO quotes(case_id,quote_no,kind,created_at) VALUES (?,?,?,?)",
            (case_id, q["quote_no"], "base", q["created_at"] or now),
        ).lastrowid
        # 明細
        items = conn.execute("SELECT * FROM legacy_quote_items WHERE quote_id=? ORDER BY line_no", (q["id"],)).fetchall()
        lines = []
        for it in items:
            pct = it["discount_pct"] or 0  # 舊版：這欄實際存「價格百分比」，0 = 不打折
            price = it["unit_price"] or 0
            if 0 < pct < 100:
                price = price * pct / 100
            q0 = it["qty"] if it["qty"] is not None else 1
            desc = it["spec"] or ""
            unit = it["unit"] or "式"
            if 0 < pct < 100:
                # 單行折扣：保留舊版「整行小計」（qty×單價×折扣%，四捨五入到元），避免先取整單價造成誤差
                qty, unit = 1, "式"
                from decimal import ROUND_HALF_UP, Decimal
                uprice = int((Decimal(str(max(q0, 0))) * Decimal(str(it["unit_price"] or 0)) * Decimal(str(pct)) / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
                desc = (desc + "（舊單折扣項目，金額已含折扣）").strip()  # 原始單價/折扣只留在 legacy_* 表，不放進技師看得到的欄位
            elif q0 > 0 and abs(round(q0, 2) - q0) < 1e-9 and round(q0, 2) >= 0.01 and abs(price - round(price)) < 1e-9:
                qty, uprice = round(q0, 2), rnd(price)
            else:
                # 無法精確表示的數量（0、負數、超過兩位小數）：改成 1 式並保留原金額，避免金額與派工量失真
                from decimal import ROUND_HALF_UP, Decimal
                qty, unit = 1, "式"
                uprice = int((Decimal(str(max(q0, 0))) * Decimal(str(price))).quantize(Decimal(1), rounding=ROUND_HALF_UP))
                desc = (desc + f"（原數量 {q0:g} {it['unit'] or ''}，遷移時換算為 1 式以保留金額）").strip()
            lines.append({"kind": "item", "name": it["name"], "description": desc, "qty": qty,
                          "unit": unit, "unit_price": uprice, "price_state": "priced", "state_reason": ""})
        sub_now = sum(rnd(ln["qty"] * ln["unit_price"]) for ln in lines)
        disc = q["discount_amount"] or 0
        if not disc and 0 < (q["discount_pct"] or 0) < 100:
            disc = sub_now * (100 - q["discount_pct"]) / 100  # 舊版 discount_pct = 保留的價格百分比（65 = 付 65%）
        if disc:
            lines.append({"kind": "adjustment", "name": "折讓", "description": "", "qty": 1, "unit": "式",
                          "unit_price": -rnd(disc), "price_state": "priced", "state_reason": ""})
        rate = q["tax_rate"] if (q["tax_rate"] or 0) > 0 else 0.0
        if rate == 0 and (q["tax"] or 0) > 0:
            rate = 0.05
        tax_mode = "exclusive" if rate > 0 else "exempt"
        issued = status != "draft"
        issued_at = (q["sent_at"] or q["created_at"] or now) if issued else None
        tot = totals(lines, tax_mode, rate)
        snapshot = None
        if issued:
            # 已發出的舊單：以舊版記錄的成交金額為準（逐件取整重算可能差 1 元），差額以明細行揭露，不改變應收
            tgt_pre = rnd(q["pre_tax"]) if q["pre_tax"] is not None else None
            if tgt_pre is not None and tgt_pre != tot["subtotal"]:
                lines.append({"kind": "adjustment", "name": "舊資料取整差額", "description": "遷移時為保持原成交金額而加入", "qty": 1,
                              "unit": "式", "unit_price": tgt_pre - tot["subtotal"], "price_state": "priced", "state_reason": ""})
                tot = totals(lines, tax_mode, rate)
            if q["total"] is not None:
                tot = {**tot, "subtotal": tgt_pre if tgt_pre is not None else tot["subtotal"], "tax": rnd(q["tax"] or 0),
                       "total": rnd(q["total"]), "net": tgt_pre if tgt_pre is not None else tot["subtotal"]}
        for i, ln in enumerate(lines, 1):
            ln["line_no"] = i
            ln["amount"] = line_amount(ln)
        if issued:
            snapshot = json.dumps({
                "quote_no": q["quote_no"], "kind": "base", "version_no": 1, "issued_at": issued_at,
                "case_no": case_no, "case_title": q["project_name"] or "", "service_type": "",
                "customer": {"id": cust["id"], "name": cust["name"], "contact": cust["contact"], "phone": cust["phone"], "email": cust["email"]},
                "address": {"id": addr_id, "address": addr_text, "contact_name": "", "contact_phone": ""},
                "valid_until": q["expiry_date"] or "", "tax_mode": tax_mode, "tax_rate": rate, "payment_terms": "", "warranty_text": "",
                "customer_note": q["remark"] or "", "lines": lines, "totals": tot, "legacy": True,
            }, ensure_ascii=False)
        vid = conn.execute(
            "INSERT INTO quote_versions(quote_id,version_no,status,valid_until,tax_mode,tax_rate,customer_note,"
            "issued_at,snapshot_json,total_cached,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (qid, 1, "draft", q["expiry_date"] or "", tax_mode, rate, q["remark"] or "", None, None, None,
             q["created_at"] or now, q["updated_at"] or now),
        ).lastrowid
        for i, ln in enumerate(lines, 1):
            conn.execute(
                "INSERT INTO quote_lines(version_id,line_no,kind,name,description,qty,unit,unit_price,price_state) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (vid, i, ln["kind"], ln["name"], ln["description"], ln["qty"], ln["unit"], ln["unit_price"], "priced"),
            )
        if issued:
            conn.execute(
                "UPDATE quote_versions SET status='issued', issued_at=?, snapshot_json=?, total_cached=? WHERE id=?",
                (issued_at, snapshot, tot["total"], vid),
            )
            if status in ("accepted", "converted"):
                o = order_by_quote.get(q["id"])
                when = (o["created_at"] if o else None) or q["updated_at"] or now
                conn.execute(
                    "INSERT INTO decisions(version_id,kind,verbal,occurred_at,recorded_at,channel,reason) VALUES (?,?,?,?,?,?,?)",
                    (vid, "accept", 0, when, now, "舊版資料轉入", ""),
                )
            elif status == "rejected":
                conn.execute(
                    "INSERT INTO decisions(version_id,kind,verbal,occurred_at,recorded_at,channel,reason) VALUES (?,?,?,?,?,?,?)",
                    (vid, "reject", 0, q["updated_at"] or now, now, "舊版資料轉入", ""),
                )
