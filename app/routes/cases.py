# -*- coding: utf-8 -*-
"""案件 / 報價 / 版本 / 決定 / 發出 / 匯出。"""
import io
import json
import sqlite3
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from app.api import audit, many, must, one, run_idempotent, staff, staff_read, today
from app.database import get_db, next_no, now_iso, tx
from app.services import quotes as qs
from app.services.pricing import totals

router = APIRouter(prefix="/api", tags=["cases"])


class CaseIn(BaseModel):
    customer_id: int
    address_id: int
    service_type: str = ""
    title: str = ""
    description: str = ""
    internal_note: str = ""
    source: str = Field(default="", max_length=20)


class CasePatch(BaseModel):
    service_type: str | None = None
    title: str | None = None
    description: str | None = None
    internal_note: str | None = None
    source: str | None = Field(default=None, max_length=20)
    address_id: int | None = None
    owner_id: int | None = None


class LineIn(BaseModel):
    kind: str = Field(default="item", pattern="^(item|adjustment)$")
    name: str = Field(min_length=1)
    description: str = ""
    qty: float = Field(default=1, gt=0, le=100000)
    unit: str = "式"
    unit_price: int | None = None
    price_state: str = Field(default="unpriced", pattern="^(priced|unpriced|free|included)$")
    state_reason: str = ""
    included_in_line_no: int | None = None
    target_system_id: int | None = None
    unit_ids: list[int] = []
    cost: int | None = None


    @field_validator("qty")
    @classmethod
    def _qty2(cls, v):
        if abs(round(v, 2) - v) > 1e-9:
            raise ValueError("數量最多兩位小數")
        return round(v, 2)


class VersionBody(BaseModel):
    valid_until: str | None = None
    tax_mode: str | None = Field(default=None, pattern="^(exclusive|inclusive|exempt)$")
    tax_rate: float | None = Field(default=None, ge=0, le=0.5)
    payment_terms: str | None = None
    warranty_text: str | None = None
    customer_note: str | None = None
    internal_note: str | None = None
    lines: list[LineIn] | None = None


class SaveBody(VersionBody):
    base_rev: str | None = None  # 編輯器載入/上次儲存時的內容指紋；不符代表別人已改過


class QuoteIn(VersionBody):
    kind: str = Field(default="base", pattern="^(base|addendum)$")
    reason: str = ""


class DecisionIn(BaseModel):
    kind: str = Field(pattern="^(accept|reject)$")
    occurred_at: str = ""
    channel: str = ""
    verbal: bool = False
    reason: str = ""


class ReasonIn(BaseModel):
    reason: str = ""


def _setting(conn, key, default=""):
    r = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def _case(conn, cid):
    return must(conn, "SELECT * FROM cases WHERE id=?", (cid,), "案件不存在")


def _open_case(conn, cid):
    c = _case(conn, cid)
    if c["status"] != "open":
        raise qs.conflict("案件已結案或取消，不能再異動；請先重新開啟")
    return c


# ---------------------------------------------------------------- 案件
@router.get("/cases")
def list_cases(q: str = "", status: str = "", stage: str = "", customer_id: int = 0, address_id: int = 0, user: dict = Depends(staff_read)):
    conn = get_db()
    try:
        sql = ("SELECT k.*,c.name AS customer_name,a.address,a.label AS address_label FROM cases k "
               "JOIN customers c ON c.id=k.customer_id JOIN addresses a ON a.id=k.address_id WHERE 1=1")
        args = []
        if status:
            sql += " AND k.status=?"
            args.append(status)
        if customer_id:
            sql += " AND k.customer_id=?"
            args.append(customer_id)
        if address_id:
            sql += " AND k.address_id=?"
            args.append(address_id)
        if q.strip():
            sql += " AND (k.case_no LIKE ? OR k.title LIKE ? OR c.name LIKE ? OR a.address LIKE ? OR EXISTS (SELECT 1 FROM quotes x WHERE x.case_id=k.id AND x.quote_no LIKE ?))"
            args += [f"%{q.strip()}%"] * 5
        sql += " ORDER BY k.id DESC LIMIT 500"
        items = many(conn, sql, args)
        out = []
        for k in items:
            k["stage"] = qs.case_stage(conn, k)
            rc = qs.case_receivable(conn, k["id"])
            k["receivable"], k["paid"], k["outstanding"] = rc["receivable"], rc["paid"], rc["outstanding"]
            lv = one(conn, "SELECT v.total_cached,v.valid_until,v.version_no,q.quote_no FROM quote_versions v JOIN quotes q ON q.id=v.quote_id "
                           "WHERE q.case_id=? ORDER BY v.id DESC LIMIT 1", (k["id"],))
            k["latest_quote"] = lv
            # 下一次施工：最早的未完成、已排日期的工單（列表卡片用；沒有就是 None）
            k["next_schedule"] = one(conn, "SELECT scheduled_date,scheduled_time,status FROM work_orders WHERE case_id=? AND scheduled_date IS NOT NULL AND scheduled_date<>'' "
                                           "AND status IN ('scheduled','in_progress','waiting_material') ORDER BY scheduled_date, scheduled_time LIMIT 1", (k["id"],))
            if not stage or k["stage"]["key"] == stage:
                out.append(k)
        return {"items": out}
    finally:
        conn.close()


@router.post("/cases", status_code=201)
def create_case(req: CaseIn, request: Request, user: dict = Depends(staff)):
    def go(conn):
        c = must(conn, "SELECT id,is_deleted FROM customers WHERE id=?", (req.customer_id,), "客戶不存在")
        if c["is_deleted"]:
            raise HTTPException(status_code=409, detail="客戶已封存")
        a = must(conn, "SELECT customer_id,archived FROM addresses WHERE id=?", (req.address_id,), "地址不存在")
        if a["customer_id"] != req.customer_id:
            raise HTTPException(status_code=422, detail="地址不屬於此客戶")
        if a["archived"]:
            raise HTTPException(status_code=409, detail="地址已封存")
        no = next_no(conn, "C", qs.day_code())
        cid = conn.execute(
            "INSERT INTO cases(case_no,customer_id,address_id,service_type,title,description,internal_note,source,owner_id,created_by,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (no, req.customer_id, req.address_id, req.service_type, req.title, req.description, req.internal_note, req.source, user["id"], user["id"], now_iso())).lastrowid
        audit(conn, user, "case", cid, "create", no)
        return {"id": cid, "case_no": no}
    return run_idempotent(request, user, "cases.create", req.model_dump(), go)


@router.get("/cases/{cid}")
def get_case(cid: int, user: dict = Depends(staff_read)):
    conn = get_db()
    try:
        k = _case(conn, cid)
        k["customer"] = one(conn, "SELECT id,name,type,contact,phone,email FROM customers WHERE id=?", (k["customer_id"],))
        k["address"] = one(conn, "SELECT * FROM addresses WHERE id=?", (k["address_id"],))
        k["rev"] = qs.case_rev(conn, cid)
        k["stage"] = qs.case_stage(conn, k)
        k["quotes"] = [qs.quote_summary(conn, q, include_lines=True, with_cost=(user["role"] != "viewer")) for q in many(conn, "SELECT * FROM quotes WHERE case_id=? ORDER BY id", (cid,))]
        for q in k["quotes"]:
            q["deliveries"] = many(conn, "SELECT d.* FROM deliveries d JOIN quote_versions v ON v.id=d.version_id WHERE v.quote_id=? ORDER BY d.id", (q["id"],))
        k["money"] = qs.case_receivable(conn, cid)
        k["payments"] = many(conn, "SELECT p.*,u.display_name AS by_name FROM payments p LEFT JOIN users u ON u.id=p.recorded_by WHERE case_id=? ORDER BY id", (cid,))
        voided = {p["voids_payment_id"] for p in k["payments"] if p["voids_payment_id"]}
        for p in k["payments"]:
            p["voided"] = p["id"] in voided
        k["work_orders"] = many(conn, "SELECT w.*,u.display_name AS tech_name,"
                                "(SELECT COUNT(*) FROM attachment_links l WHERE l.work_order_id=w.id) AS photo_count "
                                "FROM work_orders w LEFT JOIN users u ON u.id=w.tech_id WHERE w.case_id=? ORDER BY w.id", (cid,))
        k["allocation"] = qs.allocation(conn, cid)
        k["timeline"] = many(conn, "SELECT at,action,detail,entity,entity_id FROM audit_log WHERE (entity='case' AND entity_id=?) ORDER BY id DESC LIMIT 100", (cid,))
        k["photos"] = many(conn, "SELECT l.id AS link_id,l.attachment_id,l.category,l.caption,l.work_order_id,l.created_at FROM attachment_links l WHERE l.case_id=? ORDER BY l.id", (cid,))
        return k
    finally:
        conn.close()


@router.patch("/cases/{cid}")
def patch_case(cid: int, req: CasePatch, user: dict = Depends(staff)):
    with tx() as conn:
        c = _open_case(conn, cid)
        data = req.model_dump(exclude_none=True)
        if "address_id" in data:
            a = must(conn, "SELECT customer_id FROM addresses WHERE id=?", (data["address_id"],), "地址不存在")
            if a["customer_id"] != c["customer_id"]:
                raise HTTPException(status_code=422, detail="地址不屬於此客戶")
            if conn.execute("SELECT COUNT(*) n FROM quote_versions v JOIN quotes q ON q.id=v.quote_id WHERE q.case_id=? AND v.status<>'draft'", (cid,)).fetchone()["n"]:
                raise qs.conflict("已有發出的報價，不能更換服務地址")
            if conn.execute("SELECT COUNT(*) n FROM quote_lines l JOIN quote_versions v ON v.id=l.version_id JOIN quotes q ON q.id=v.quote_id "
                            "JOIN systems s ON s.id=l.target_system_id WHERE q.case_id=? AND s.address_id<>?", (cid, data["address_id"])).fetchone()["n"]:
                raise qs.conflict("草稿中已連結原地址的系統，請先移除這些系統連結再更換服務地址")
            if conn.execute("SELECT COUNT(*) n FROM quote_line_units qu JOIN quote_lines l ON l.id=qu.line_id JOIN quote_versions v ON v.id=l.version_id JOIN quotes q ON q.id=v.quote_id "
                            "JOIN units u ON u.id=qu.unit_id WHERE q.case_id=? AND u.address_id<>?", (cid, data["address_id"])).fetchone()["n"]:
                raise qs.conflict("草稿中已連結原地址的設備，請先移除這些設備連結再更換服務地址")
        if data:
            conn.execute(f"UPDATE cases SET {', '.join(k + '=?' for k in data)}, updated_at=? WHERE id=?", [*data.values(), now_iso(), cid])
        audit(conn, user, "case", cid, "update", ",".join(data))
        return {"ok": True}


@router.post("/cases/{cid}/close")
def close_case(cid: int, req: ReasonIn, user: dict = Depends(staff)):
    with tx() as conn:
        c = _open_case(conn, cid)
        rc = qs.case_receivable(conn, cid)
        active = conn.execute("SELECT COUNT(*) n FROM work_orders WHERE case_id=? AND status NOT IN ('done','cancelled')", (cid,)).fetchone()["n"]
        if active:
            raise qs.conflict("還有未完成的工單", "has_open_workorders")
        undone = conn.execute("SELECT COUNT(*) n FROM work_order_lines wl JOIN work_orders w ON w.id=wl.work_order_id WHERE w.case_id=? AND w.status='done' AND wl.done=0", (cid,)).fetchone()["n"]
        if undone and not req.reason.strip():
            raise qs.conflict(f"完工的工單中有 {undone} 個項目未標記完成；若仍要結案請填寫原因", "incomplete_lines")
        left = [a for a in qs.allocation(conn, cid) if a["qty"] - a["allocated"] > 1e-9]
        if left and not req.reason.strip():
            raise qs.conflict("還有已接受的項目沒有派工（" + "、".join(a["name"] for a in left[:3]) + "…）；若仍要結案請填寫原因", "unallocated")
        if rc["outstanding"] > 0 and not req.reason.strip():
            raise qs.conflict(f"尚有未收款 NT$ {rc['outstanding']:,}；若仍要結案請填寫原因", "outstanding")
        if rc["outstanding"] < 0 and not req.reason.strip():
            raise qs.conflict("收款超過應收，請先處理退款或填寫原因", "overpaid")
        conn.execute("UPDATE cases SET status='closed', closed_at=?, updated_at=? WHERE id=?", (now_iso(), now_iso(), cid))
        audit(conn, user, "case", cid, "close", req.reason)
        return {"ok": True}


@router.post("/cases/{cid}/cancel")
def cancel_case(cid: int, req: ReasonIn, user: dict = Depends(staff)):
    if not req.reason.strip():
        raise HTTPException(status_code=422, detail="請填寫取消原因")
    with tx() as conn:
        _open_case(conn, cid)
        if conn.execute("SELECT COUNT(*) n FROM work_orders WHERE case_id=? AND status NOT IN ('cancelled','pending','scheduled')", (cid,)).fetchone()["n"]:
            raise qs.conflict("已有施工中或完工的工單，不能取消案件")
        rc = qs.case_receivable(conn, cid)
        if rc["paid"] != 0:
            raise qs.conflict("已有收款紀錄，請先退款（使淨收款為 0）再取消", "has_payments")
        conn.execute("UPDATE work_orders SET status='cancelled' WHERE case_id=? AND status IN ('pending','scheduled')", (cid,))
        conn.execute("UPDATE cases SET status='cancelled', cancel_reason=?, closed_at=?, updated_at=? WHERE id=?", (req.reason, now_iso(), now_iso(), cid))
        audit(conn, user, "case", cid, "cancel", req.reason)
        return {"ok": True}


@router.post("/cases/{cid}/reopen")
def reopen_case(cid: int, user: dict = Depends(staff)):
    with tx() as conn:
        c = _case(conn, cid)
        if c["status"] == "open":
            raise qs.conflict("案件已經是進行中")
        conn.execute("UPDATE cases SET status='open', closed_at=NULL, cancel_reason='', updated_at=? WHERE id=?", (now_iso(), cid))
        audit(conn, user, "case", cid, "reopen")
        return {"ok": True}


@router.delete("/cases/{cid}")
def delete_case(cid: int, expected_rev: str | None = None, user: dict = Depends(staff)):
    """只有從未發出報價、沒有工單/收款/附件的案件才能刪除；其餘請取消。
    expected_rev（選填）= GET /cases/{id} 回傳的 rev；草稿在確認期間被改過就 409。"""
    with tx() as conn:
        _case(conn, cid)
        if expected_rev is not None and qs.case_rev(conn, cid) != expected_rev:
            raise qs.conflict("案件內的草稿在您確認刪除前已被修改，請重新整理確認後再刪除", "draft_changed")
        issued = conn.execute("SELECT COUNT(*) n FROM quote_versions v JOIN quotes q ON q.id=v.quote_id WHERE q.case_id=? AND v.status<>'draft'", (cid,)).fetchone()["n"]
        other = conn.execute("SELECT (SELECT COUNT(*) FROM work_orders WHERE case_id=?)+(SELECT COUNT(*) FROM payments WHERE case_id=?)+(SELECT COUNT(*) FROM attachment_links WHERE case_id=?) n", (cid, cid, cid)).fetchone()["n"]
        if issued or other:
            raise qs.conflict("已有發出的報價或後續紀錄，無法刪除；請改用取消案件")
        for q in many(conn, "SELECT id FROM quotes WHERE case_id=?", (cid,)):
            _delete_quote_tree(conn, q["id"])
        audit(conn, user, "case", cid, "delete")
        conn.execute("DELETE FROM cases WHERE id=?", (cid,))
        return {"ok": True}


def _delete_quote_tree(conn, qid):
    for v in many(conn, "SELECT id FROM quote_versions WHERE quote_id=?", (qid,)):
        conn.execute("DELETE FROM quote_line_costs WHERE line_id IN (SELECT id FROM quote_lines WHERE version_id=?)", (v["id"],))
        conn.execute("DELETE FROM quote_line_units WHERE line_id IN (SELECT id FROM quote_lines WHERE version_id=?)", (v["id"],))
        conn.execute("DELETE FROM quote_lines WHERE version_id=?", (v["id"],))
        conn.execute("DELETE FROM quote_versions WHERE id=?", (v["id"],))
    conn.execute("DELETE FROM quotes WHERE id=?", (qid,))


# ---------------------------------------------------------------- 報價 / 版本
def _apply_header(conn, vid, body: VersionBody):
    data = body.model_dump(exclude_none=True, exclude={"lines"})
    if data:
        conn.execute(f"UPDATE quote_versions SET {', '.join(k + '=?' for k in data)}, updated_at=? WHERE id=?", [*data.values(), now_iso(), vid])


@router.post("/cases/{cid}/quotes", status_code=201)
def create_quote(cid: int, req: QuoteIn, request: Request, user: dict = Depends(staff)):
    def go(conn):
        case = _open_case(conn, cid)
        parent = None
        if req.kind == "addendum":
            base = one(conn, "SELECT * FROM quotes WHERE case_id=? AND kind='base'", (cid,))
            if not base:
                raise qs.conflict("尚無主報價單，不能開追加單")
            eff = conn.execute("SELECT COUNT(*) n FROM quote_versions v JOIN decisions d ON d.version_id=v.id WHERE v.quote_id=? AND d.kind='accept' AND d.revoked_at IS NULL", (base["id"],)).fetchone()["n"]
            if not eff:
                raise qs.conflict("主報價單尚未被客戶接受，請直接修改主報價單；追加單用於客戶接受後才發現的新項目")
            parent = base["id"]
            if not req.reason.strip():
                raise HTTPException(status_code=422, detail="追加報價請填寫追加原因")
        elif one(conn, "SELECT id FROM quotes WHERE case_id=? AND kind='base'", (cid,)):
            raise qs.conflict("此案件已有主報價單")
        no = next_no(conn, "Q", qs.day_code())
        try:
            qid = conn.execute("INSERT INTO quotes(case_id,quote_no,kind,parent_quote_id,reason,created_by) VALUES (?,?,?,?,?,?)",
                               (cid, no, req.kind, parent, req.reason, user["id"])).lastrowid
        except sqlite3.IntegrityError:
            raise qs.conflict("此案件已有主報價單")
        days = int(_setting(conn, "default_validity_days", "7") or 7)
        vid = conn.execute(
            "INSERT INTO quote_versions(quote_id,version_no,status,valid_until,tax_mode,tax_rate,payment_terms,warranty_text,customer_note,created_by) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (qid, 1, "draft", req.valid_until or (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d"),
             req.tax_mode or "exclusive", req.tax_rate if req.tax_rate is not None else float(_setting(conn, "tax_rate", "0.05")),
             req.payment_terms if req.payment_terms is not None else _setting(conn, "default_payment_terms"),
             req.warranty_text if req.warranty_text is not None else _setting(conn, "default_warranty_text"),
             req.customer_note if req.customer_note is not None else _setting(conn, "default_customer_note"), user["id"])).lastrowid
        if req.lines:
            qs.replace_draft_lines(conn, vid, [ln.model_dump() for ln in req.lines], case)
        audit(conn, user, "case", cid, "quote_create", no)
        return {"quote_id": qid, "quote_no": no, "version_id": vid}
    return run_idempotent(request, user, "quotes.create", {"cid": cid, **req.model_dump()}, go)


def _draft_version(conn, vid):
    v = must(conn, "SELECT * FROM quote_versions WHERE id=?", (vid,), "報價版本不存在")
    if v["status"] != "draft":
        raise qs.conflict("此版本已發出，內容不可修改；請建立新版本", "immutable")
    q = one(conn, "SELECT * FROM quotes WHERE id=?", (v["quote_id"],))
    case = _open_case(conn, q["case_id"])
    return v, q, case


@router.put("/quote-versions/{vid}")
def save_version(vid: int, req: SaveBody, user: dict = Depends(staff)):
    with tx() as conn:
        v, q, case = _draft_version(conn, vid)
        if req.base_rev is not None and qs.version_rev(conn, vid) != req.base_rev:
            raise qs.conflict("這份草稿已被其他人修改，請重新整理後再編輯（避免覆蓋對方的修改）", "draft_changed")
        _apply_header(conn, vid, VersionBody(**{k: getattr(req, k) for k in ("valid_until", "tax_mode", "tax_rate", "payment_terms", "warranty_text", "customer_note", "internal_note")}))
        if req.lines is not None:
            qs.replace_draft_lines(conn, vid, [ln.model_dump() for ln in req.lines], case)
        audit(conn, user, "case", case["id"], "quote_save", q["quote_no"])
        v = one(conn, "SELECT * FROM quote_versions WHERE id=?", (vid,))
        return {"ok": True, "problems": qs.completeness(conn, v, case), "totals": totals(qs.version_lines(conn, vid), v["tax_mode"], v["tax_rate"]), "rev": qs.version_rev(conn, vid)}


@router.get("/quote-versions/{vid}")
def get_version(vid: int, user: dict = Depends(staff_read)):
    """編輯器用：版本 + 明細（含內部成本）+ 案件/客戶/地址 + 可選的設備與系統 + 完整性檢查。"""
    conn = get_db()  # get_db 已開啟讀取快照
    try:
        v = must(conn, "SELECT * FROM quote_versions WHERE id=?", (vid,), "報價版本不存在")
        q = one(conn, "SELECT * FROM quotes WHERE id=?", (v["quote_id"],))
        case = _case(conn, q["case_id"])
        summ = qs.quote_summary(conn, q, include_lines=False)
        ver = next(x for x in summ["versions"] if x["id"] == vid)
        ver["lines"] = qs.version_lines(conn, vid, with_cost=(user["role"] != "viewer"))
        id2no = {ln["id"]: ln["line_no"] for ln in ver["lines"]}
        for ln in ver["lines"]:
            ln["included_in_line_no"] = id2no.get(ln["included_in_line_id"])
        return {
            "quote": {k: q[k] for k in ("id", "quote_no", "kind", "reason", "case_id")}, "version": ver,
            "case": {"id": case["id"], "case_no": case["case_no"], "title": case["title"], "service_type": case["service_type"], "status": case["status"]},
            "customer": one(conn, "SELECT id,name,phone,contact FROM customers WHERE id=?", (case["customer_id"],)),
            "address": one(conn, "SELECT id,address,label FROM addresses WHERE id=?", (case["address_id"],)),
            "units": many(conn, "SELECT id,unit_type,location,brand,model,system_id,status FROM units WHERE address_id=? AND status<>'retired'", (case["address_id"],)),
            "systems": many(conn, "SELECT id,name,kind FROM systems WHERE address_id=? AND status='active'", (case["address_id"],)),
            "problems": qs.completeness(conn, v, case) if v["status"] == "draft" else [],
            "rev": qs.version_rev(conn, vid) if v["status"] == "draft" else None,
            "totals": ver["totals"],
        }
    finally:
        conn.close()


@router.get("/quote-versions/{vid}/check")
def check_version(vid: int, user: dict = Depends(staff_read)):
    conn = get_db()
    try:
        v = must(conn, "SELECT * FROM quote_versions WHERE id=?", (vid,), "報價版本不存在")
        q = one(conn, "SELECT * FROM quotes WHERE id=?", (v["quote_id"],))
        case = _case(conn, q["case_id"])
        return {"problems": qs.completeness(conn, v, case)}
    finally:
        conn.close()


class IssueIn(BaseModel):
    expected_rev: str | None = None  # 編輯器確認當下的內容指紋；與伺服器目前草稿不同代表期間被別人改過（API 腳本可省略）


@router.post("/quote-versions/{vid}/issue")
def issue(vid: int, req: IssueIn = None, user: dict = Depends(staff)):
    with tx() as conn:
        v, q, case = _draft_version(conn, vid)
        if req and req.expected_rev is not None and qs.version_rev(conn, vid) != req.expected_rev:
            raise qs.conflict("草稿內容在您確認後已被修改，請重新整理並重新確認", "draft_changed")
        snap = qs.issue_version(conn, user, v, q, case)
        audit(conn, user, "case", case["id"], "quote_issue", f"{q['quote_no']} v{v['version_no']}")
        return {"ok": True, "issued_at": snap["issued_at"], "total": snap["totals"]["total"]}


@router.post("/quote-versions/{vid}/withdraw")
def withdraw(vid: int, req: ReasonIn, user: dict = Depends(staff)):
    with tx() as conn:
        v = must(conn, "SELECT * FROM quote_versions WHERE id=?", (vid,), "報價版本不存在")
        q = one(conn, "SELECT * FROM quotes WHERE id=?", (v["quote_id"],))
        _open_case(conn, q["case_id"])
        if v["status"] != "issued":
            raise qs.conflict("只有已發出的版本可以撤回")
        if qs.effective_accept(conn, vid):
            raise qs.conflict("客戶已有決定，請先撤銷決定")
        conn.execute("UPDATE quote_versions SET status='withdrawn', withdrawn_at=? WHERE id=?", (now_iso(), vid))
        audit(conn, user, "case", q["case_id"], "quote_withdraw", f"{q['quote_no']} v{v['version_no']} {req.reason}")
        return {"ok": True}


@router.post("/quotes/{qid}/new-version", status_code=201)
def new_version(qid: int, user: dict = Depends(staff)):
    with tx() as conn:
        q = must(conn, "SELECT * FROM quotes WHERE id=?", (qid,), "報價不存在")
        _open_case(conn, q["case_id"])
        last = one(conn, "SELECT * FROM quote_versions WHERE quote_id=? ORDER BY version_no DESC LIMIT 1", (qid,))
        if last["status"] == "issued" and qs.effective_accept(conn, last["id"]):
            d = qs.effective_accept(conn, last["id"])
            if d["kind"] == "accept":
                raise qs.conflict("此版本已被客戶接受，不能改版；新增項目請開追加報價單", "accepted")
        vid = qs.new_draft_from(conn, user, qid)
        audit(conn, user, "case", q["case_id"], "quote_new_version", q["quote_no"])
        return {"version_id": vid}


@router.delete("/quote-versions/{vid}")
def delete_draft(vid: int, expected_rev: str | None = None, user: dict = Depends(staff)):
    with tx() as conn:
        v, q, case = _draft_version(conn, vid)
        if expected_rev is not None and qs.version_rev(conn, vid) != expected_rev:
            raise qs.conflict("草稿在您確認刪除前已被其他人修改，請重新整理確認後再刪除", "draft_changed")
        others = conn.execute("SELECT COUNT(*) n FROM quote_versions WHERE quote_id=? AND id<>?", (q["id"], vid)).fetchone()["n"]
        if others == 0:
            if one(conn, "SELECT 1 x FROM quotes WHERE parent_quote_id=?", (q["id"],)):
                raise qs.conflict("已有追加單")
            _delete_quote_tree(conn, q["id"])
        else:
            conn.execute("DELETE FROM quote_line_costs WHERE line_id IN (SELECT id FROM quote_lines WHERE version_id=?)", (vid,))
            conn.execute("DELETE FROM quote_line_units WHERE line_id IN (SELECT id FROM quote_lines WHERE version_id=?)", (vid,))
            conn.execute("DELETE FROM quote_lines WHERE version_id=?", (vid,))
            conn.execute("DELETE FROM quote_versions WHERE id=?", (vid,))
        audit(conn, user, "case", case["id"], "quote_delete_draft", q["quote_no"])
        return {"ok": True}


# ---------------------------------------------------------------- 決定 / 交付
@router.post("/quote-versions/{vid}/decisions", status_code=201)
def add_decision(vid: int, req: DecisionIn, request: Request, user: dict = Depends(staff)):
    def go(conn):
        v = must(conn, "SELECT * FROM quote_versions WHERE id=?", (vid,), "報價版本不存在")
        q = one(conn, "SELECT * FROM quotes WHERE id=?", (v["quote_id"],))
        _open_case(conn, q["case_id"])
        when = req.occurred_at or now_iso()
        if when[:10] > today():
            raise HTTPException(status_code=422, detail="發生時間不能晚於今天")
        if req.kind == "reject" and not req.reason.strip():
            raise HTTPException(status_code=422, detail="請填寫拒絕原因")
        if req.kind == "accept" and req.verbal and not req.channel.strip():
            raise HTTPException(status_code=422, detail="口頭同意請註明管道（電話/LINE/現場）")
        did = qs.record_decision(conn, user, v, req.kind, when, req.channel, req.verbal, req.reason)
        audit(conn, user, "case", q["case_id"], "decision_" + req.kind, f"{q['quote_no']} v{v['version_no']} {req.channel}")
        return {"id": did}
    return run_idempotent(request, user, "decisions.create", {"vid": vid, **req.model_dump()}, go)


@router.post("/decisions/{did}/revoke")
def revoke(did: int, req: ReasonIn, user: dict = Depends(staff)):
    if not req.reason.strip():
        raise HTTPException(status_code=422, detail="請填寫撤銷原因")
    with tx() as conn:
        d = must(conn, "SELECT * FROM decisions WHERE id=?", (did,), "決定不存在")
        v = one(conn, "SELECT * FROM quote_versions WHERE id=?", (d["version_id"],))
        q = one(conn, "SELECT * FROM quotes WHERE id=?", (v["quote_id"],))
        _open_case(conn, q["case_id"])
        qs.revoke_decision(conn, user, d, req.reason)
        audit(conn, user, "case", q["case_id"], "decision_revoke", f"{q['quote_no']} v{v['version_no']} {req.reason}")
        return {"ok": True}


class DeliveryIn(BaseModel):
    method: str = Field(min_length=1)
    note: str = ""


@router.post("/quote-versions/{vid}/deliveries", status_code=201)
def add_delivery(vid: int, req: DeliveryIn, user: dict = Depends(staff)):
    with tx() as conn:
        v = must(conn, "SELECT * FROM quote_versions WHERE id=?", (vid,), "報價版本不存在")
        if v["status"] != "issued":
            raise qs.conflict("只有已發出的版本可以記錄交付")
        did = conn.execute("INSERT INTO deliveries(version_id,method,note,at,by_user) VALUES (?,?,?,?,?)", (vid, req.method, req.note, now_iso(), user["id"])).lastrowid
        return {"id": did}


@router.get("/quote-versions/{vid}/snapshot")
def get_snapshot(vid: int, user: dict = Depends(staff_read)):
    conn = get_db()
    try:
        v = must(conn, "SELECT * FROM quote_versions WHERE id=?", (vid,), "報價版本不存在")
        if not v["snapshot_json"]:
            raise HTTPException(status_code=409, detail="草稿尚無正式內容，請先發出")
        snap = qs.normalize_snapshot(json.loads(v["snapshot_json"]))
        snap["case_id"] = one(conn, "SELECT case_id FROM quotes WHERE id=?", (v["quote_id"],))["case_id"]
        snap["state"] = qs.version_state(conn, v)
        snap["company"] = {r["key"]: r["value"] for r in conn.execute("SELECT key,value FROM settings WHERE key LIKE 'company_%'")}
        return snap
    finally:
        conn.close()


def _safe(v):
    s = "" if v is None else str(v)
    return "'" + s if s.lstrip()[:1] in ("=", "+", "-", "@") else s


@router.get("/quote-versions/{vid}/excel")
def export_excel(vid: int, user: dict = Depends(staff_read)):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    conn = get_db()
    try:
        v = must(conn, "SELECT * FROM quote_versions WHERE id=?", (vid,), "報價版本不存在")
        if not v["snapshot_json"]:
            raise HTTPException(status_code=409, detail="草稿尚無正式內容，請先發出")
        s = qs.normalize_snapshot(json.loads(v["snapshot_json"]))
    finally:
        conn.close()
    wb = Workbook()
    ws = wb.active
    ws.title = "報價單"
    ws.append(["報價單", _safe(s["quote_no"]), f"v{s['version_no']}"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append(["客戶", _safe(s["customer"]["name"])])
    ws.append(["地址", _safe((s["address"] or {}).get("address", ""))])
    ws.append(["有效期限", _safe(s["valid_until"])])
    ws.append([])
    ws.append(["#", "項目", "說明", "數量", "單位", "單價", "金額"])
    for c in ws[6]:
        c.font = Font(bold=True)
    for ln in s["lines"]:
        note = {"free": "（免費）", "included": "（包含於其他項目）"}.get(ln["price_state"], "")
        ws.append([ln["line_no"], _safe(ln["name"]), _safe(ln["description"] + note), ln["qty"], _safe(ln["unit"]), ln["unit_price"], ln["amount"]])
    t = s["totals"]
    ws.append([])
    ws.append(["", "", "", "", "", "小計", t["subtotal"]])
    ws.append(["", "", "", "", "", "稅額", t["tax"]])
    ws.append(["", "", "", "", "", "總計", t["total"]])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename={s['quote_no']}-v{s['version_no']}.xlsx"})
