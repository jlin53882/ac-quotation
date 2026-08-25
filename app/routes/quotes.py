# -*- coding: utf-8 -*-
"""
報價單路由
==========
CRUD + 狀態流 + 複製 + 轉單冪等
"""
from datetime import datetime, date
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional, List

from app.database import get_db
from app.routes.auth import authenticate
from app.services.quote import calc_line_subtotal, calc_quote_totals, validate_transition, validate_editable, is_expired

router = APIRouter(prefix="/api/quotes", tags=["quotes"])


class QuoteItemIn(BaseModel):
    line_no: int
    name: str
    spec: str = ""
    qty: float = 1
    unit: str = "式"
    unit_price: float = 0
    price_pct: float = 0


class QuoteCreate(BaseModel):
    customer_id: int
    quote_date: str
    expiry_date: str
    project_name: str  # 必填（移除預設值）
    address: str = ""   # 新增：專案地址
    tax_rate: float = -1  # -1=用設定值, >=0=覆蓋
    discount_amount: float = 0
    discount_pct: float = 0
    remark: str = ""
    items: List[QuoteItemIn]


class QuoteUpdate(BaseModel):
    customer_id: Optional[int] = None
    quote_date: Optional[str] = None
    expiry_date: Optional[str] = None
    project_name: Optional[str] = None
    address: Optional[str] = None   # 新增
    tax_rate: Optional[float] = None  # -1=用設定值, 0=不含稅, >0=指定稅率
    discount_amount: Optional[float] = None
    discount_pct: Optional[float] = None
    remark: Optional[str] = None
    items: Optional[List[QuoteItemIn]] = None


# --- 幫助函式 ---

def _get_tax_rate(conn) -> float:
    """從 settings 讀取 tax_rate。"""
    row = conn.execute("SELECT value FROM settings WHERE key='tax_rate'").fetchone()
    if row:
        try:
            return float(row["value"])
        except (ValueError, TypeError):
            pass
    return 0.05



def _rebuild_items(conn, quote_id: int, items: List[QuoteItemIn], tax_rate: float):
    """整批覆寫明細 + 重算試算（transaction 內）。"""
    conn.execute("DELETE FROM quote_items WHERE quote_id=?", (quote_id,))
    item_dicts = []
    for item in items:
        line_sub = calc_line_subtotal(item.qty, item.unit_price, item.price_pct)
        conn.execute(
            """INSERT INTO quote_items (quote_id, line_no, name, spec, qty, unit, unit_price, discount_pct, subtotal)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (quote_id, item.line_no, item.name, item.spec, item.qty, item.unit, item.unit_price, item.price_pct, line_sub),
        )
        item_dicts.append({"qty": item.qty, "unit_price": item.unit_price, "price_pct": item.price_pct})
    return item_dicts


# --- API 端點 ---

@router.post("")
def create_quote(req: QuoteCreate, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        # FK 檢查
        cust = conn.execute("SELECT id FROM customers WHERE id=? AND is_deleted=0", (req.customer_id,)).fetchone()
        if not cust:
            raise HTTPException(status_code=400, detail="客戶不存在")
        # 空明細檢查
        if not req.items:
            raise HTTPException(status_code=400, detail="至少需要一個明細項目")
        tax_rate = req.tax_rate if req.tax_rate >= 0 else _get_tax_rate(conn)
        # 先 INSERT 取得 id
        cur = conn.execute(
            """INSERT INTO quotes (quote_no, customer_id, quote_date, expiry_date, project_name,
               address, status, discount_amount, discount_pct, tax_rate, remark, created_by)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            ("QT-PLACEHOLDER", req.customer_id, req.quote_date, req.expiry_date,
             req.project_name, req.address, "draft", req.discount_amount, req.discount_pct,
             tax_rate, req.remark, user["id"]),
        )
        qid = cur.lastrowid
        # 更新 quote_no
        quote_no = f"QT-{req.quote_date.replace('-', '')}-{qid:03d}"
        conn.execute("UPDATE quotes SET quote_no=? WHERE id=?", (quote_no, qid))
        # 寫明細 + 重算
        item_dicts = _rebuild_items(conn, qid, req.items, tax_rate)
        totals = calc_quote_totals(item_dicts, req.discount_amount, req.discount_pct, tax_rate)
        conn.execute(
            """UPDATE quotes SET subtotal=?, discount_amount=?, discount_pct=?, pre_tax=?, tax=?, total=?
               WHERE id=?""",
            (totals["subtotal"], totals["discount_amount"], totals["discount_pct"],
             totals["pre_tax"], totals["tax"], totals["total"], qid),
        )
        conn.commit()
        return {"id": qid, "quote_no": quote_no, "ok": True}
    finally:
        conn.close()


@router.get("")
def list_quotes(status: str = "all", user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        sql = "SELECT q.*, c.name AS customer_name FROM quotes q LEFT JOIN customers c ON q.customer_id=c.id"
        params = []
        if status and status != "all":
            # 過期惰性判定：sent + 過期 → 視為 expired
            if status == "expired":
                sql += " WHERE (q.status='expired' OR (q.status='sent' AND q.expiry_date < date('now')))"
            elif status == "sent":
                sql += " WHERE q.status='sent' AND (q.expiry_date IS NULL OR q.expiry_date >= date('now'))"
            else:
                sql += " WHERE q.status=?"
                params.append(status)
        sql += " ORDER BY q.id DESC"
        rows = conn.execute(sql, params).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            # 過期自動更新
            if d["status"] == "sent" and is_expired(d.get("sent_at", ""), d.get("expiry_date", "")):
                conn.execute("UPDATE quotes SET status='expired' WHERE id=? AND status='sent'", (d["id"],))
                d["status"] = "expired"
            result.append(d)
        conn.commit()
        return result
    finally:
        conn.close()


@router.get("/{qid}")
def get_quote(qid: int, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT q.*, c.name AS customer_name, c.contact, c.phone, c.email FROM quotes q LEFT JOIN customers c ON q.customer_id=c.id WHERE q.id=?",
            (qid,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="報價單不存在")
        items = conn.execute("SELECT * FROM quote_items WHERE quote_id=? ORDER BY line_no", (qid,)).fetchall()
        d = dict(row)
        d["items"] = [dict(i) for i in items]
        return d
    finally:
        conn.close()


@router.patch("/{qid}")
def update_quote(qid: int, req: QuoteUpdate, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        row = conn.execute("SELECT status FROM quotes WHERE id=?", (qid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="報價單不存在")
        validate_editable(row["status"])  # 僅 draft 可改

        fields = {k: v for k, v in req.model_dump().items() if v is not None and k != "items"}
        if fields:
            sets = ", ".join(f"{k}=?" for k in fields)
            conn.execute(f"UPDATE quotes SET {sets} WHERE id=?", list(fields.values()) + [qid])

        # 有傳 items → 整批覆寫 + 重算（折扣用既有值或新值）
        if req.items is not None:
            tax_rate = req.tax_rate if req.tax_rate is not None and req.tax_rate >= 0 else _get_tax_rate(conn)
            cur_q = conn.execute("SELECT discount_amount, discount_pct FROM quotes WHERE id=?", (qid,)).fetchone()
            da = req.discount_amount if req.discount_amount is not None else (cur_q["discount_amount"] if cur_q else 0)
            dp = req.discount_pct if req.discount_pct is not None else (cur_q["discount_pct"] if cur_q else 0)
            item_dicts = _rebuild_items(conn, qid, req.items, tax_rate)
            totals = calc_quote_totals(item_dicts, da, dp, tax_rate)
            conn.execute(
                """UPDATE quotes SET subtotal=?, discount_amount=?, discount_pct=?, pre_tax=?, tax=?, total=?
                   WHERE id=?""",
                (totals["subtotal"], totals["discount_amount"], totals["discount_pct"],
                 totals["pre_tax"], totals["tax"], totals["total"], qid),
            )

        # 改折扣但沒帶 items → 也要重算
        elif req.discount_amount is not None or req.discount_pct is not None:
            tax_rate = req.tax_rate if req.tax_rate is not None and req.tax_rate >= 0 else _get_tax_rate(conn)
            cur_q = conn.execute("SELECT discount_amount, discount_pct FROM quotes WHERE id=?", (qid,)).fetchone()
            da = req.discount_amount if req.discount_amount is not None else (cur_q["discount_amount"] if cur_q else 0)
            dp = req.discount_pct if req.discount_pct is not None else (cur_q["discount_pct"] if cur_q else 0)
            existing_items = conn.execute("SELECT qty, unit_price, discount_pct FROM quote_items WHERE quote_id=?", (qid,)).fetchall()
            item_dicts = [{"qty": i["qty"], "unit_price": i["unit_price"], "discount_pct": i["discount_pct"]} for i in existing_items]
            totals = calc_quote_totals(item_dicts, da, dp, tax_rate)
            conn.execute(
                """UPDATE quotes SET subtotal=?, discount_amount=?, discount_pct=?, pre_tax=?, tax=?, total=?
                   WHERE id=?""",
                (totals["subtotal"], totals["discount_amount"], totals["discount_pct"],
                 totals["pre_tax"], totals["tax"], totals["total"], qid),
            )

        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@router.delete("/{qid}")
def delete_quote(qid: int, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        row = conn.execute("SELECT id FROM quotes WHERE id=?", (qid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="報價單不存在")
        # 連鎖刪除 quote_items + 取消關聯的訂單 quote_id
        conn.execute("DELETE FROM quote_items WHERE quote_id=?", (qid,))
        conn.execute("UPDATE orders SET quote_id=NULL WHERE quote_id=?", (qid,))
        cur = conn.execute("DELETE FROM quotes WHERE id=?", (qid,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="報價單不存在")
        return {"ok": True}
    finally:
        conn.close()


@router.post("/{qid}/send")
def send_quote(qid: int, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        row = conn.execute("SELECT status FROM quotes WHERE id=?", (qid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="報價單不存在")
        validate_transition(row["status"], "sent")
        conn.execute("UPDATE quotes SET status='sent', sent_at=datetime('now') WHERE id=?", (qid,))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@router.post("/{qid}/accept")
def accept_quote(qid: int, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        row = conn.execute("SELECT status FROM quotes WHERE id=?", (qid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="報價單不存在")
        validate_transition(row["status"], "accepted")
        conn.execute("UPDATE quotes SET status='accepted' WHERE id=?", (qid,))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@router.post("/{qid}/reject")
def reject_quote(qid: int, user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        row = conn.execute("SELECT status FROM quotes WHERE id=?", (qid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="報價單不存在")
        validate_transition(row["status"], "rejected")
        conn.execute("UPDATE quotes SET status='rejected' WHERE id=?", (qid,))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@router.post("/{qid}/revert")
def revert_quote(qid: int, user: dict = Depends(authenticate)):
    """退回編輯：sent → draft。"""
    conn = get_db()
    try:
        row = conn.execute("SELECT status FROM quotes WHERE id=?", (qid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="報價單不存在")
        validate_transition(row["status"], "draft")
        conn.execute("UPDATE quotes SET status='draft', sent_at=NULL WHERE id=?", (qid,))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@router.post("/{qid}/copy")
def copy_quote(qid: int, user: dict = Depends(authenticate)):
    """複製報價單：新 quote_no、status=draft、完整複製 items。"""
    conn = get_db()
    try:
        src = conn.execute("SELECT * FROM quotes WHERE id=?", (qid,)).fetchone()
        if not src:
            raise HTTPException(status_code=404, detail="報價單不存在")
        today = date.today().isoformat()
        cur = conn.execute(
            """INSERT INTO quotes (quote_no, customer_id, quote_date, expiry_date, project_name,
               address, status, discount_amount, discount_pct, tax_rate, remark, created_by)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            ("QT-PLACEHOLDER", src["customer_id"], today, src["expiry_date"], src["project_name"],
             src["address"], "draft", src["discount_amount"], src["discount_pct"],
             src["tax_rate"], src["remark"], user["id"]),
        )
        new_id = cur.lastrowid
        quote_no = f"QT-{today.replace('-', '')}-{new_id:03d}"
        conn.execute("UPDATE quotes SET quote_no=? WHERE id=?", (quote_no, new_id))
        # 複製 items
        old_items = conn.execute("SELECT * FROM quote_items WHERE quote_id=? ORDER BY line_no", (qid,)).fetchall()
        item_dicts = []
        for oi in old_items:
            conn.execute(
                """INSERT INTO quote_items (quote_id, line_no, name, spec, qty, unit, unit_price, discount_pct, subtotal)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (new_id, oi["line_no"], oi["name"], oi["spec"], oi["qty"], oi["unit"],
                 oi["unit_price"], oi["discount_pct"], oi["subtotal"]),
            )
            item_dicts.append({"qty": oi["qty"], "unit_price": oi["unit_price"], "discount_pct": oi["discount_pct"]})
        # 重算試算
        totals = calc_quote_totals(item_dicts, src["discount_amount"], src["discount_pct"], src["tax_rate"])
        conn.execute(
            """UPDATE quotes SET subtotal=?, discount_amount=?, discount_pct=?, pre_tax=?, tax=?, total=?
               WHERE id=?""",
            (totals["subtotal"], totals["discount_amount"], totals["discount_pct"],
             totals["pre_tax"], totals["tax"], totals["total"], new_id),
        )
        conn.commit()
        return {"id": new_id, "quote_no": quote_no, "ok": True}
    finally:
        conn.close()


@router.post("/{qid}/convert")
def convert_to_order(qid: int, user: dict = Depends(authenticate)):
    """轉訂單（冪等：已轉過 → 409）。"""
    conn = get_db()
    try:
        src = conn.execute("SELECT * FROM quotes WHERE id=?", (qid,)).fetchone()
        if not src:
            raise HTTPException(status_code=404, detail="報價單不存在")
        validate_transition(src["status"], "converted")
        # 冪等：已轉過 → 409
        existing = conn.execute("SELECT id FROM orders WHERE quote_id=?", (qid,)).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="此報價單已轉為訂單")
        # 建訂單
        today = date.today().isoformat()
        cur = conn.execute(
            """INSERT INTO orders (order_no, quote_id, customer_id, order_date, status, total, remark, created_by)
               VALUES (?,?,?,?,?,?,?,?)""",
            ("ORD-PLACEHOLDER", qid, src["customer_id"], today, "confirmed", src["total"], src["remark"], user["id"]),
        )
        oid = cur.lastrowid
        order_no = f"ORD-{today.replace('-', '')}-{oid:03d}"
        conn.execute("UPDATE orders SET order_no=? WHERE id=?", (order_no, oid))
        # 複製 items
        items = conn.execute("SELECT * FROM quote_items WHERE quote_id=? ORDER BY line_no", (qid,)).fetchall()
        for i in items:
            conn.execute(
                """INSERT INTO order_items (order_id, line_no, name, spec, qty, unit, unit_price, subtotal)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (oid, i["line_no"], i["name"], i["spec"], i["qty"], i["unit"], i["unit_price"], i["subtotal"]),
            )
        # 報價 → converted
        conn.execute("UPDATE quotes SET status='converted' WHERE id=?", (qid,))
        conn.commit()
        return {"order_id": oid, "order_no": order_no, "ok": True}
    finally:
        conn.close()
