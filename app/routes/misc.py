# -*- coding: utf-8 -*-
"""常用項目 / 設定 / 總覽 / 報表與提醒 / 稽核。"""
import os
import sqlite3
from contextlib import closing
import tempfile
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from pydantic import BaseModel, Field

from app.api import admin, any_user, audit, many, must, one, staff, staff_read, today
from app import config as app_config
from app.database import SETTING_DEFAULTS, get_db, tx
from app.services import quotes as qs

router = APIRouter(prefix="/api", tags=["misc"])

SETTING_KEYS = set(SETTING_DEFAULTS) | {"company_phone", "company_address", "company_tax_id", "company_email"}


# ---------------------------------------------------------------- 常用項目
class CatalogIn(BaseModel):
    name: str = Field(min_length=1)
    service_type: str = ""
    unit: str = "式"
    default_price: int | None = Field(default=None, ge=0)
    description: str = ""
    cost: int | None = Field(default=None, ge=0)
    active: bool = True


@router.get("/catalog")
def list_catalog(q: str = "", active: int = -1, user: dict = Depends(staff_read)):
    conn = get_db()
    try:
        sql, args = "SELECT * FROM catalog_items WHERE 1=1", []
        if active in (0, 1):
            sql += " AND active=?"
            args.append(active)
        if q.strip():
            sql += " AND (name LIKE ? OR service_type LIKE ?)"
            args += [f"%{q.strip()}%"] * 2
        items = many(conn, sql + " ORDER BY service_type, name", args)
        if user["role"] == "viewer":
            for i in items:
                i.pop("cost", None)
        return {"items": items}
    finally:
        conn.close()


@router.post("/catalog", status_code=201)
def add_catalog(req: CatalogIn, user: dict = Depends(staff)):
    with tx() as conn:
        cid = conn.execute("INSERT INTO catalog_items(name,service_type,unit,default_price,description,cost,active) VALUES (?,?,?,?,?,?,?)",
                           (req.name, req.service_type, req.unit, req.default_price, req.description, req.cost, int(req.active))).lastrowid
        audit(conn, user, "catalog", cid, "create", req.name)
        return {"id": cid}


@router.put("/catalog/{cid}")
def put_catalog(cid: int, req: CatalogIn, user: dict = Depends(staff)):
    with tx() as conn:
        must(conn, "SELECT id FROM catalog_items WHERE id=?", (cid,), "項目不存在")
        conn.execute("UPDATE catalog_items SET name=?,service_type=?,unit=?,default_price=?,description=?,cost=?,active=? WHERE id=?",
                     (req.name, req.service_type, req.unit, req.default_price, req.description, req.cost, int(req.active), cid))
        audit(conn, user, "catalog", cid, "update", req.name)
        return {"ok": True}


@router.delete("/catalog/{cid}")
def del_catalog(cid: int, user: dict = Depends(staff)):
    """報價明細是複製價格，不引用目錄，所以可以直接刪除。"""
    with tx() as conn:
        must(conn, "SELECT id FROM catalog_items WHERE id=?", (cid,), "項目不存在")
        conn.execute("DELETE FROM catalog_items WHERE id=?", (cid,))
        audit(conn, user, "catalog", cid, "delete")
        return {"ok": True}


# ---------------------------------------------------------------- 設定
@router.get("/settings")
def get_settings(user: dict = Depends(any_user)):
    conn = get_db()
    try:
        return {r["key"]: r["value"] for r in conn.execute("SELECT key,value FROM settings")}
    finally:
        conn.close()


@router.put("/settings")
def put_settings(req: dict, user: dict = Depends(admin)):
    bad = [k for k in req if k not in SETTING_KEYS]
    if bad:
        raise HTTPException(status_code=422, detail=f"不支援的設定：{', '.join(bad)}")
    if "tax_rate" in req:
        try:
            if not 0 <= float(req["tax_rate"]) <= 0.5:
                raise ValueError
        except ValueError:
            raise HTTPException(status_code=422, detail="稅率需介於 0 ~ 0.5")
    with tx() as conn:
        for k, v in req.items():
            conn.execute("INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, str(v)))
        audit(conn, user, "settings", None, "update", ",".join(req))
        return {"ok": True}


@router.get("/audit")
def audit_log(entity: str = "", limit: int = 100, user: dict = Depends(admin)):
    conn = get_db()
    try:
        sql, args = "SELECT a.*,u.display_name FROM audit_log a LEFT JOIN users u ON u.id=a.user_id WHERE 1=1", []
        if entity:
            sql += " AND a.entity=?"
            args.append(entity)
        return {"items": many(conn, sql + " ORDER BY a.id DESC LIMIT ?", [*args, min(limit, 500)])}
    finally:
        conn.close()


# ---------------------------------------------------------------- 總覽
@router.get("/dashboard")
def dashboard(user: dict = Depends(staff_read)):
    conn = get_db()
    try:
        t = today()
        week_end = (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d")
        soon = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d")

        def wo_rows(where, args):
            return many(conn, "SELECT w.id,w.wo_no,w.scheduled_date,w.scheduled_time,w.status,w.materials_ready,k.title,k.case_no,k.id AS case_id,w.tech_id,"
                              "c.name AS customer_name,a.address,u.display_name AS tech_name FROM work_orders w JOIN cases k ON k.id=w.case_id "
                              "JOIN customers c ON c.id=k.customer_id JOIN addresses a ON a.id=k.address_id LEFT JOIN users u ON u.id=w.tech_id "
                              f"WHERE {where} ORDER BY w.scheduled_date,w.scheduled_time", args)

        awaiting, expiring, to_schedule = [], [], []
        for k in many(conn, "SELECT k.id,k.case_no,k.title,c.name AS customer_name FROM cases k JOIN customers c ON c.id=k.customer_id WHERE k.status='open'"):
            st = qs.case_stage(conn, k | {"status": "open"})
            k["stage"] = st
            if st["key"] == "awaiting":
                v = one(conn, "SELECT v.id,v.valid_until,v.issued_at,v.total_cached,v.version_no FROM quote_versions v JOIN quotes q ON q.id=v.quote_id "
                              "WHERE q.case_id=? AND v.status='issued' ORDER BY v.id DESC LIMIT 1", (k["id"],))
                k["quote"] = v
                days = (datetime.now() - datetime.fromisoformat(v["issued_at"])).days if v and v["issued_at"] else 0
                k["days_waiting"] = days
                awaiting.append(k)
                if v and v["valid_until"] and t <= v["valid_until"] <= soon:
                    expiring.append(k)
            elif st["key"] == "to_schedule":
                to_schedule.append(k)
        recv = many(conn, "SELECT id,case_no,title FROM cases WHERE status='open'")
        outstanding_total, outstanding_cases = 0, []
        for k in recv:
            rc = qs.case_receivable(conn, k["id"])
            if rc["outstanding"] > 0:
                outstanding_total += rc["outstanding"]
                outstanding_cases.append({**k, **{x: rc[x] for x in ("receivable", "paid", "outstanding")}})
        return {
            "today": wo_rows("w.scheduled_date=? AND w.status<>'cancelled'", [t]),
            "week": wo_rows("w.scheduled_date>? AND w.scheduled_date<=? AND w.status<>'cancelled'", [t, week_end]),
            "overdue": wo_rows("w.scheduled_date<? AND w.status IN ('scheduled','pending')", [t]),
            "awaiting_reply": awaiting, "expiring": expiring, "to_schedule": to_schedule,
            "outstanding_total": outstanding_total, "outstanding_cases": outstanding_cases[:10],
            "followups": followups(conn)[:10],
        }
    finally:
        conn.close()


def followups(conn):
    months = int((one(conn, "SELECT value FROM settings WHERE key='followup_months'") or {"value": "9"})["value"] or 9)
    cutoff = (datetime.now() - timedelta(days=int(months * 30.4))).strftime("%Y-%m-%d")
    rows = many(conn,
        "SELECT a.id AS address_id,a.address,c.id AS customer_id,c.name AS customer_name,c.phone,MAX(w.scheduled_date) AS last_service "
        "FROM work_orders w JOIN cases k ON k.id=w.case_id JOIN addresses a ON a.id=k.address_id JOIN customers c ON c.id=a.customer_id "
        "WHERE w.status='done' AND c.is_deleted=0 AND a.archived=0 GROUP BY a.id HAVING MAX(w.scheduled_date) < ? ORDER BY last_service", (cutoff,))
    out = []
    for r in rows:
        if conn.execute("SELECT COUNT(*) n FROM cases WHERE address_id=? AND status='open'", (r["address_id"],)).fetchone()["n"]:
            continue
        r["months_since"] = round((datetime.now() - datetime.fromisoformat(r["last_service"])).days / 30.4, 1)
        out.append(r)
    return out


@router.get("/reports/summary")
def report_summary(months: int = 6, user: dict = Depends(staff_read)):
    conn = get_db()
    try:
        months = max(1, min(months, 24))
        res = []
        base = datetime.now().replace(day=1)
        for i in range(months - 1, -1, -1):
            y, m = base.year, base.month - i
            while m <= 0:
                m += 12
                y -= 1
            key = f"{y:04d}-{m:02d}"
            issued = conn.execute("SELECT COUNT(DISTINCT quote_id) n, COALESCE(SUM(total_cached),0) s FROM quote_versions WHERE status<>'draft' AND substr(issued_at,1,7)=? AND version_no=1", (key,)).fetchone()
            acc = conn.execute("SELECT COUNT(DISTINCT q.id) n, COALESCE(SUM(v.total_cached),0) s FROM decisions d JOIN quote_versions v ON v.id=d.version_id "
                               "JOIN quotes q ON q.id=v.quote_id JOIN cases k ON k.id=q.case_id "
                               "WHERE k.status<>'cancelled' AND d.kind='accept' AND d.revoked_at IS NULL AND substr(d.occurred_at,1,7)=?", (key,)).fetchone()
            coll = conn.execute("SELECT COALESCE(SUM(CASE WHEN kind='refund' THEN -amount ELSE amount END),0) s FROM payments WHERE substr(paid_at,1,7)=?", (key,)).fetchone()["s"]
            done = conn.execute("SELECT COUNT(*) n FROM work_orders WHERE status='done' AND substr(scheduled_date,1,7)=?", (key,)).fetchone()["n"]
            res.append({"month": key, "issued_count": issued["n"], "issued_amount": issued["s"], "accepted_count": acc["n"],
                        "accepted_amount": acc["s"], "collected": coll, "completed_workorders": done,
                        "conversion": round(acc["n"] / issued["n"], 2) if issued["n"] and acc["n"] <= issued["n"] else None})
        by_type = many(conn, "SELECT COALESCE(NULLIF(k.service_type,''),'未分類') AS service_type, COUNT(*) AS n, COALESCE(SUM(v.total_cached),0) AS amount "
                             "FROM decisions d JOIN quote_versions v ON v.id=d.version_id JOIN quotes q ON q.id=v.quote_id JOIN cases k ON k.id=q.case_id "
                             "WHERE k.status<>'cancelled' AND d.kind='accept' AND d.revoked_at IS NULL GROUP BY 1 ORDER BY amount DESC")
        return {"months": res, "by_service_type": by_type, "followups": followups(conn)}
    finally:
        conn.close()


@router.get("/backup")
def backup_db(user: dict = Depends(admin)):
    """下載資料庫完整備份（SQLite 線上備份，一致性快照；不含照片檔案）。只有管理者；會寫入稽核紀錄。"""
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        with closing(sqlite3.connect(app_config.DB_PATH, timeout=10)) as src, closing(sqlite3.connect(tmp)) as dst:
            src.backup(dst)
        with tx() as conn:
            audit(conn, user, "system", 0, "backup", "download")
    except BaseException:
        try:   # 失敗不能留下含完整資料的暫存檔
            os.remove(tmp)
        except OSError:
            pass
        raise
    name = "ac-quotation-backup-" + datetime.now().strftime("%Y%m%d-%H%M") + ".db"
    return FileResponse(tmp, media_type="application/octet-stream", filename=name, background=BackgroundTask(os.remove, tmp))
