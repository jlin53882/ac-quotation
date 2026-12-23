# -*- coding: utf-8 -*-
"""工單（分派數量/排程/狀態）、完工報告、收款。"""
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from app.api import any_user, audit, many, must, one, run_idempotent, staff, staff_read, today
from app.database import get_db, next_no, now_iso, tx
from app.services import quotes as qs
from app.services.equipment import expand_system_unit_ids, work_order_date

router = APIRouter(prefix="/api", tags=["work"])

WO_STATUSES = ("pending", "scheduled", "in_progress", "waiting_material", "done", "cancelled")
# 允許的狀態轉移（staff 可全部；tech 僅限 TECH_MOVES）
MOVES = {
    "pending": {"scheduled", "cancelled"},
    "scheduled": {"in_progress", "waiting_material", "pending", "cancelled"},
    "in_progress": {"waiting_material", "done", "scheduled"},
    "waiting_material": {"in_progress", "scheduled", "cancelled"},
    "done": {"in_progress"},
    "cancelled": {"pending"},
}
TECH_MOVES = {("scheduled", "in_progress"), ("in_progress", "waiting_material"), ("waiting_material", "in_progress"), ("in_progress", "done")}


class WoLineIn(BaseModel):
    quote_line_id: int
    qty: float = Field(gt=0, le=100000)
    unit_ids: list[int] = []
    note: str = ""

    @field_validator("qty")
    @classmethod
    def _qty2(cls, v):
        if abs(round(v, 2) - v) > 1e-9:
            raise ValueError("數量最多兩位小數")
        return round(v, 2)


class WoIn(BaseModel):
    scheduled_date: str | None = None
    scheduled_time: str = ""
    tech_id: int | None = None
    notes: str = ""
    materials_ready: bool = True
    lines: list[WoLineIn] = Field(min_length=1)


class WoPatch(BaseModel):
    scheduled_date: str | None = None
    scheduled_time: str | None = None
    tech_id: int | None = None
    notes: str | None = None
    materials_ready: bool | None = None
    lines: list[WoLineIn] | None = None
    clear_schedule: bool = False


class WorkOrderUnitIn(BaseModel):
    work_order_line_id: int
    unit_ids: list[int]
    base_unit_ids: list[int] | None = None


class WorkOrderUnitsIn(BaseModel):
    lines: list[WorkOrderUnitIn] = Field(min_length=1)


class StatusIn(BaseModel):
    status: str
    summary: str | None = None
    done_line_ids: list[int] | None = None


class ReasonIn(BaseModel):
    reason: str = ""


def _check_tech(conn, wo, user):
    if user["role"] == "tech" and wo["tech_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="這不是您的工單")
    if user["role"] == "viewer":
        raise HTTPException(status_code=403, detail="檢視者無法異動")


def _validate_unit_ids(conn, case_id, unit_ids):
    for uid in unit_ids:
        u = one(conn, "SELECT u.id FROM units u JOIN cases k ON k.address_id=u.address_id WHERE u.id=? AND k.id=?", (uid, case_id))
        if not u:
            raise HTTPException(status_code=422, detail="設備不屬於此案件地址")


def _validate_lines(conn, case_id, lines, exclude_wo=0):
    alloc = {a["line_id"]: a for a in qs.allocation(conn, case_id, exclude_wo)}
    seen = set()
    for ln in lines:
        a = alloc.get(ln.quote_line_id)
        if not a:
            raise HTTPException(status_code=422, detail="只能派工「客戶已接受」的報價項目")
        if ln.quote_line_id in seen:
            raise HTTPException(status_code=422, detail=f"「{a['name']}」重複")
        seen.add(ln.quote_line_id)
        if ln.qty > a["remaining"] + 1e-9:
            raise qs.conflict(f"「{a['name']}」最多只能再派 {a['remaining']} {a['unit']}", "over_allocation")
        _validate_unit_ids(conn, case_id, ln.unit_ids)


def _write_lines(conn, wid, lines):
    date = work_order_date(one(conn, "SELECT scheduled_date,completed_at,created_at FROM work_orders WHERE id=?", (wid,)))
    conn.execute("DELETE FROM work_order_lines WHERE work_order_id=?", (wid,))
    for ln in lines:
        wl = conn.execute("INSERT INTO work_order_lines(work_order_id,quote_line_id,qty,note) VALUES (?,?,?,?)", (wid, ln.quote_line_id, ln.qty, ln.note)).lastrowid
        for uid in expand_system_unit_ids(conn, ln.unit_ids, date):
            conn.execute("INSERT INTO work_order_units(work_order_line_id,unit_id) VALUES (?,?)", (wl, uid))


def _wo_view(conn, w: dict, user: dict, full=False):
    case = one(conn, "SELECT id,case_no,title,service_type,address_id,customer_id FROM cases WHERE id=?", (w["case_id"],))
    cust = one(conn, "SELECT name,phone,contact FROM customers WHERE id=?", (case["customer_id"],))
    addr = one(conn, "SELECT id,address,access_note,contact_name,contact_phone FROM addresses WHERE id=?", (case["address_id"],))
    w = dict(w)
    w["case"] = case
    w["customer"] = cust
    w["address"] = addr
    w["tech_name"] = (one(conn, "SELECT display_name FROM users WHERE id=?", (w["tech_id"],)) or {}).get("display_name") if w["tech_id"] else None
    lines = many(conn, "SELECT wl.*,ql.name,ql.unit,ql.description FROM work_order_lines wl JOIN quote_lines ql ON ql.id=wl.quote_line_id WHERE wl.work_order_id=? ORDER BY wl.id", (w["id"],))
    for ln in lines:
        linked = [r["unit_id"] for r in conn.execute("SELECT unit_id FROM work_order_units WHERE work_order_line_id=?", (ln["id"],))]
        ln["unit_ids"] = expand_system_unit_ids(conn, linked, work_order_date(w))
        placeholders = ",".join("?" for _ in ln["unit_ids"])
        ln["units"] = many(conn, f"SELECT id,unit_type,location,brand,model,status FROM units WHERE id IN ({placeholders}) ORDER BY id", ln["unit_ids"]) if ln["unit_ids"] else []
    if user["role"] == "tech":
        for ln in lines:  # 報價說明是自由文字，可能含價格：技師一律看不到，只看項目名稱、數量、設備與工單備註
            ln.pop("description", None)
    w["lines"] = lines
    if full:
        w["photos"] = many(conn, "SELECT l.id AS link_id,l.attachment_id,l.category,l.caption,l.created_at FROM attachment_links l WHERE l.work_order_id=? ORDER BY l.id", (w["id"],))
        w["report"] = one(conn, "SELECT * FROM completion_reports WHERE work_order_id=?", (w["id"],))
        if w["report"]:
            w["report"]["photos"] = many(conn, "SELECT attachment_id,caption,sort,row_no FROM completion_report_photos WHERE report_id=? ORDER BY sort", (w["report"]["id"],))
        w["report_rev"] = _report_rev(conn, w["id"])
    return w


@router.get("/workorders")
def list_workorders(date_from: str = "", date_to: str = "", tech_id: int = 0, status: str = "", case_id: int = 0, active: int = 0, limit: int = 500, address_id: int = 0, user: dict = Depends(any_user)):
    conn = get_db()
    try:
        sql, args = "SELECT * FROM work_orders w WHERE 1=1", []
        if user["role"] == "tech":
            sql += " AND w.tech_id=?"
            args.append(user["id"])
        elif tech_id:
            sql += " AND w.tech_id=?"
            args.append(tech_id)
        if date_from:
            sql += " AND w.scheduled_date>=?"
            args.append(date_from)
        if date_to:
            sql += " AND w.scheduled_date<=?"
            args.append(date_to)
        if status:
            sql += " AND w.status=?"
            args.append(status)
        if active:
            sql += " AND w.status NOT IN ('done','cancelled')"
        if case_id:
            sql += " AND w.case_id=?"
            args.append(case_id)
        if address_id:
            sql += " AND w.case_id IN (SELECT id FROM cases WHERE address_id=?)"
            args.append(address_id)
        order = "COALESCE(w.completed_at,'') DESC, w.id DESC" if status == "done" else "COALESCE(w.scheduled_date,'9999'), w.scheduled_time, w.id"
        sql += f" ORDER BY {order} LIMIT ?"
        args.append(max(1, min(limit, 500)))
        return {"items": [_wo_view(conn, w, user) for w in many(conn, sql, args)]}
    finally:
        conn.close()


@router.get("/workorders/unscheduled")
def unscheduled(user: dict = Depends(staff_read)):
    """待排程清單：已接受但還有可派數量的案件 + 尚未排日期的工單。"""
    conn = get_db()
    try:
        pend = [_wo_view(conn, w, user) for w in many(conn, "SELECT * FROM work_orders WHERE status='pending' ORDER BY id")]
        cases = []
        for k in many(conn, "SELECT id,case_no,title,customer_id,address_id FROM cases WHERE status='open'"):
            al = qs.allocation(conn, k["id"])
            rem = [a for a in al if a["remaining"] > 0]
            if rem:
                k["customer_name"] = one(conn, "SELECT name FROM customers WHERE id=?", (k["customer_id"],))["name"]
                k["remaining_lines"] = len(rem)
                cases.append(k)
        return {"pending_workorders": pend, "cases_with_remaining": cases}
    finally:
        conn.close()


@router.post("/cases/{cid}/workorders", status_code=201)
def create_wo(cid: int, req: WoIn, request: Request, user: dict = Depends(staff)):
    def go(conn):
        c = must(conn, "SELECT * FROM cases WHERE id=?", (cid,), "案件不存在")
        if c["status"] != "open":
            raise qs.conflict("案件已結案或取消")
        lines = [ln if "unit_ids" in ln.model_fields_set else ln.model_copy(update={
            "unit_ids": [r["unit_id"] for r in many(conn, "SELECT unit_id FROM quote_line_units WHERE line_id=?", (ln.quote_line_id,))]
        }) for ln in req.lines]
        _validate_lines(conn, cid, lines)
        if req.tech_id:
            must(conn, "SELECT id FROM users WHERE id=? AND role IN ('tech','staff','admin') AND active=1", (req.tech_id,), "技師不存在或帳號已停用")
        no = next_no(conn, "W", qs.day_code())
        status = "scheduled" if req.scheduled_date else "pending"
        wid = conn.execute(
            "INSERT INTO work_orders(wo_no,case_id,scheduled_date,scheduled_time,tech_id,status,notes,materials_ready,created_by) VALUES (?,?,?,?,?,?,?,?,?)",
            (no, cid, req.scheduled_date, req.scheduled_time, req.tech_id, status, req.notes, 1 if req.materials_ready else 0, user["id"])).lastrowid
        _write_lines(conn, wid, lines)
        audit(conn, user, "case", cid, "workorder_create", no)
        return {"id": wid, "wo_no": no}
    payload = req.model_dump()
    for data, line in zip(payload["lines"], req.lines):
        if "unit_ids" not in line.model_fields_set:
            data["unit_ids"] = None  # 與明確選擇不關聯機組區分
    return run_idempotent(request, user, "workorders.create", {"cid": cid, **payload}, go)


@router.get("/workorders/{wid}")
def get_wo(wid: int, user: dict = Depends(any_user)):
    conn = get_db()
    try:
        w = must(conn, "SELECT * FROM work_orders WHERE id=?", (wid,), "工單不存在")
        _check_tech(conn, w, user) if user["role"] == "tech" else None
        return _wo_view(conn, w, user, full=True)
    finally:
        conn.close()


@router.patch("/workorders/{wid}")
def patch_wo(wid: int, req: WoPatch, user: dict = Depends(staff)):
    with tx() as conn:
        w = must(conn, "SELECT * FROM work_orders WHERE id=?", (wid,), "工單不存在")
        if w["status"] in ("done", "cancelled"):
            raise qs.conflict("已完工或取消的工單不能修改")
        data = req.model_dump(exclude_none=True, exclude={"lines", "clear_schedule"})
        if "tech_id" in req.model_fields_set and req.tech_id is None:
            data["tech_id"] = None  # 明確傳 null = 取消指派
        if "materials_ready" in data:
            data["materials_ready"] = 1 if data["materials_ready"] else 0
        if req.tech_id:   # 沿用原本已指派的人（即使之後被停用）不擋；改派給新的人才要求帳號啟用中
            must(conn, "SELECT id FROM users WHERE id=? AND role IN ('tech','staff','admin')" + ("" if req.tech_id == w["tech_id"] else " AND active=1"), (req.tech_id,), "技師不存在或帳號已停用")
        if req.lines is not None:
            if w["status"] in ("in_progress",):
                raise qs.conflict("施工中不能更動派工項目")
            _validate_lines(conn, w["case_id"], req.lines, exclude_wo=wid)
            _write_lines(conn, wid, req.lines)
        if req.clear_schedule:
            data["scheduled_date"] = None
            data["scheduled_time"] = ""
        if data:
            conn.execute(f"UPDATE work_orders SET {', '.join(k + '=?' for k in data)}, updated_at=? WHERE id=?", [*data.values(), now_iso(), wid])
        if w["status"] in ("pending", "scheduled"):
            cur = one(conn, "SELECT scheduled_date FROM work_orders WHERE id=?", (wid,))
            conn.execute("UPDATE work_orders SET status=? WHERE id=?", ("scheduled" if cur["scheduled_date"] else "pending", wid))
        audit(conn, user, "case", w["case_id"], "workorder_update", w["wo_no"])
        return {"ok": True}


@router.put("/workorders/{wid}/units")
def set_workorder_units(wid: int, req: WorkOrderUnitsIn, user: dict = Depends(staff)):
    with tx() as conn:
        w = must(conn, "SELECT case_id,wo_no,status,scheduled_date,completed_at,created_at FROM work_orders WHERE id=?", (wid,), "工單不存在")
        if w["status"] == "cancelled":
            raise qs.conflict("已取消的工單不能關聯機組")
        seen = set()
        changed = False
        for line in req.lines:
            lid = line.work_order_line_id
            if lid in seen or not one(conn, "SELECT id FROM work_order_lines WHERE id=? AND work_order_id=?", (lid, wid)):
                raise HTTPException(status_code=422, detail="工單項目不存在或重複")
            seen.add(lid)
            _validate_unit_ids(conn, w["case_id"], line.unit_ids)
            date = work_order_date(w)
            selected = set(expand_system_unit_ids(conn, line.unit_ids, date))
            current = {r["unit_id"] for r in many(conn, "SELECT unit_id FROM work_order_units WHERE work_order_line_id=?", (lid,))}
            if current == selected:
                continue
            if line.base_unit_ids is not None and set(expand_system_unit_ids(conn, current, date)) != set(expand_system_unit_ids(conn, line.base_unit_ids, date)):
                raise qs.conflict("工單機組關聯已被修改，請重新整理後再編輯")
            conn.execute("DELETE FROM work_order_units WHERE work_order_line_id=?", (lid,))
            conn.executemany("INSERT INTO work_order_units(work_order_line_id,unit_id) VALUES (?,?)", ((lid, uid) for uid in sorted(selected)))
            changed = True
        if changed:
            conn.execute("UPDATE work_orders SET updated_at=? WHERE id=?", (now_iso(), wid))
            audit(conn, user, "case", w["case_id"], "workorder_update", f"{w['wo_no']}（機組關聯）")
        return {"ok": True}


@router.post("/workorders/{wid}/status")
def set_status(wid: int, req: StatusIn, user: dict = Depends(any_user)):
    if req.status not in WO_STATUSES:
        raise HTTPException(status_code=422, detail="狀態不正確")
    with tx() as conn:
        w = must(conn, "SELECT * FROM work_orders WHERE id=?", (wid,), "工單不存在")
        _check_tech(conn, w, user)
        if user["role"] == "tech" and (w["status"], req.status) not in TECH_MOVES:
            raise HTTPException(status_code=403, detail="技師無法執行此狀態變更")
        if one(conn, "SELECT status FROM cases WHERE id=?", (w["case_id"],))["status"] != "open":
            raise qs.conflict("案件已結案或取消，請先重新開啟案件")
        if req.status not in MOVES.get(w["status"], set()):
            raise qs.conflict(f"無法從「{w['status']}」改為「{req.status}」")
        if w["status"] == "cancelled":
            # 恢復已取消的工單：必須重新驗證接受狀態與剩餘可派數量（取消時數量已釋放給別張工單）
            cur = [WoLineIn(quote_line_id=r["quote_line_id"], qty=r["qty"]) for r in many(conn, "SELECT quote_line_id,qty FROM work_order_lines WHERE work_order_id=?", (wid,))]
            _validate_lines(conn, w["case_id"], cur, exclude_wo=wid)
        sets, args = ["status=?", "updated_at=?"], [req.status, now_iso()]
        if req.status == "in_progress" and not w["started_at"]:
            sets.append("started_at=?")
            args.append(now_iso())
        if req.status == "scheduled" and not w["scheduled_date"]:
            raise qs.conflict("請先設定施工日期")
        if req.status == "done":
            if req.done_line_ids is not None:
                if not req.done_line_ids:
                    raise HTTPException(status_code=422, detail="請至少勾選一個已完成的項目（都沒做請改為取消工單或標記待料）")
                conn.execute("UPDATE work_order_lines SET done=0 WHERE work_order_id=?", (wid,))
                for lid in req.done_line_ids:
                    conn.execute("UPDATE work_order_lines SET done=1 WHERE id=? AND work_order_id=?", (lid, wid))
            else:
                conn.execute("UPDATE work_order_lines SET done=1 WHERE work_order_id=?", (wid,))
            if req.summary is not None:
                sets.append("summary=?")
                args.append(req.summary)
            sets.append("completed_at=?")
            args.append(now_iso())
        if w["status"] == "done" and req.status != "done":
            sets.append("completed_at=NULL")
        if req.status == "cancelled":
            if conn.execute("SELECT COUNT(*) n FROM attachment_links WHERE work_order_id=?", (wid,)).fetchone()["n"]:
                raise qs.conflict("已有施工照片，不能取消工單")
        conn.execute(f"UPDATE work_orders SET {', '.join(sets)} WHERE id=?", [*args, wid])
        audit(conn, user, "case", w["case_id"], "workorder_" + req.status, w["wo_no"])
        return {"ok": True}


@router.post("/workorders/{wid}/cancel")
def cancel_wo(wid: int, req: ReasonIn, user: dict = Depends(staff)):
    return set_status(wid, StatusIn(status="cancelled"), user)


class AcceptIn(BaseModel):
    method: str = Field(min_length=1)


@router.post("/workorders/{wid}/customer-accept")
def customer_accept(wid: int, req: AcceptIn, user: dict = Depends(staff)):
    with tx() as conn:
        w = must(conn, "SELECT * FROM work_orders WHERE id=?", (wid,), "工單不存在")
        if w["status"] != "done":
            raise qs.conflict("工單尚未完工")
        conn.execute("UPDATE work_orders SET accepted_at=?, accepted_method=? WHERE id=?", (now_iso(), req.method, wid))
        audit(conn, user, "case", w["case_id"], "workorder_customer_accept", w["wo_no"])
        return {"ok": True}


# ---------------------------------------------------------------- 完工報告
class ReportPhoto(BaseModel):
    attachment_id: int
    caption: str = ""
    row_no: int | None = Field(default=None, ge=0)


def _report_rev(conn, wid: int) -> str:
    import hashlib
    rep = one(conn, "SELECT id,summary,advice,show_signature,show_price FROM completion_reports WHERE work_order_id=?", (wid,))
    if not rep:
        return "none"
    photos = [[r["attachment_id"], r["caption"], r["sort"], r["row_no"]] for r in conn.execute("SELECT attachment_id,caption,sort,row_no FROM completion_report_photos WHERE report_id=? ORDER BY sort", (rep["id"],))]
    return hashlib.sha1(json.dumps([dict(rep), photos], ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


class ReportIn(BaseModel):
    base_rev: str | None = None  # 開啟編輯時的 report_rev；不符代表別人已改過（避免互相覆蓋照片勾選/價格顯示）
    summary: str = ""
    advice: str = ""
    show_signature: bool = True
    show_price: bool = False
    photos: list[ReportPhoto] = []

    @field_validator("photos")
    @classmethod
    def validate_photo_rows(cls, photos):
        if not any(photo.row_no is not None for photo in photos):
            return photos
        row_no, count = -1, 0
        seen = set()
        for photo in photos:
            if photo.row_no == row_no + 1:
                row_no, count = photo.row_no, 0
            if photo.row_no != row_no or count == 4 or photo.attachment_id in seen:
                raise ValueError("自訂排版每排須有 1 至 4 張照片，且照片不可重複")
            count += 1
            seen.add(photo.attachment_id)
        return photos


@router.put("/workorders/{wid}/report")
def save_report(wid: int, req: ReportIn, user: dict = Depends(any_user)):
    with tx() as conn:
        w = must(conn, "SELECT * FROM work_orders WHERE id=?", (wid,), "工單不存在")
        _check_tech(conn, w, user)
        if user["role"] == "tech" and req.show_price:
            raise HTTPException(status_code=403, detail="技師無法設定顯示價格")
        if req.base_rev is not None and _report_rev(conn, wid) != req.base_rev:
            raise qs.conflict("完工報告已被其他人修改，請重新整理後再編輯", "report_changed")
        rep = one(conn, "SELECT id FROM completion_reports WHERE work_order_id=?", (wid,))
        if rep:
            rid = rep["id"]
            conn.execute("UPDATE completion_reports SET summary=?,advice=?,show_signature=?,show_price=?,updated_at=? WHERE id=?",
                         (req.summary, req.advice, int(req.show_signature), int(req.show_price), now_iso(), rid))
        else:
            rid = conn.execute("INSERT INTO completion_reports(work_order_id,summary,advice,show_signature,show_price,created_by) VALUES (?,?,?,?,?,?)",
                               (wid, req.summary, req.advice, int(req.show_signature), int(req.show_price), user["id"])).lastrowid
        conn.execute("DELETE FROM completion_report_photos WHERE report_id=?", (rid,))
        for i, p in enumerate(req.photos):
            ok = one(conn, "SELECT 1 x FROM attachment_links WHERE attachment_id=? AND work_order_id=?", (p.attachment_id, wid))
            if not ok:
                raise HTTPException(status_code=422, detail="只能選用此工單的照片")
            conn.execute("INSERT OR REPLACE INTO completion_report_photos(report_id,attachment_id,caption,sort,row_no) VALUES (?,?,?,?,?)", (rid, p.attachment_id, p.caption, i, p.row_no))
        audit(conn, user, "case", w["case_id"], "report_save", w["wo_no"])
        return {"id": rid}


@router.get("/workorders/{wid}/report-view")
def report_view(wid: int, user: dict = Depends(staff_read)):
    """給客戶看的報告資料：只含被選取的照片；除非設定 show_price 否則不含任何金額。"""
    conn = get_db()
    try:
        w = must(conn, "SELECT * FROM work_orders WHERE id=?", (wid,), "工單不存在")
        rep = must(conn, "SELECT * FROM completion_reports WHERE work_order_id=?", (wid,), "尚未建立完工報告")
        v = _wo_view(conn, w, user)
        out = {
            "wo_no": w["wo_no"], "completed_at": w["completed_at"], "customer": v["customer"], "address": v["address"]["address"],
            "case_no": v["case"]["case_no"], "title": v["case"]["title"], "tech_name": v["tech_name"],
            "summary": rep["summary"], "advice": rep["advice"], "show_signature": bool(rep["show_signature"]),
            "items": [{"name": ln["name"], "qty": ln["qty"], "unit": ln["unit"], "done": bool(ln["done"]), "units": ln["units"]} for ln in v["lines"]],
            "photos": many(conn, "SELECT p.attachment_id,p.caption,p.row_no,l.category FROM completion_report_photos p "
                                 "JOIN attachment_links l ON l.attachment_id=p.attachment_id AND l.work_order_id=? WHERE p.report_id=? ORDER BY p.sort", (wid, rep["id"])),
            "company": {r["key"]: r["value"] for r in conn.execute("SELECT key,value FROM settings WHERE key LIKE 'company_%'")},
        }
        if rep["show_price"]:
            out["money"] = qs.case_receivable(conn, w["case_id"])
        return out
    finally:
        conn.close()


# ---------------------------------------------------------------- 收款
class PaymentIn(BaseModel):
    kind: str = Field(pattern="^(deposit|final|refund)$")
    amount: int = Field(gt=0)
    method: str = ""
    paid_at: str = ""
    note: str = ""


@router.post("/cases/{cid}/payments", status_code=201)
def add_payment(cid: int, req: PaymentIn, request: Request, user: dict = Depends(staff)):
    def go(conn):
        c = must(conn, "SELECT * FROM cases WHERE id=?", (cid,), "案件不存在")
        if c["status"] != "open":
            raise qs.conflict("案件已結案或取消，請先重新開啟")
        rc = qs.case_receivable(conn, cid)
        paid_at = req.paid_at or today()
        if paid_at > today():
            raise HTTPException(status_code=422, detail="收款日期不能是未來")
        if req.kind == "refund":
            if req.amount > rc["paid"]:
                raise qs.conflict(f"退款不可超過已收金額 NT$ {rc['paid']:,}")
            if not req.note.strip():
                raise HTTPException(status_code=422, detail="退款請填寫原因")
        else:
            if rc["receivable"] <= 0:
                raise qs.conflict("客戶尚未接受報價，沒有應收款")
            if req.amount > rc["outstanding"]:
                raise qs.conflict(f"超過未收金額 NT$ {rc['outstanding']:,}", "overpay")
        pid = conn.execute("INSERT INTO payments(case_id,kind,amount,method,paid_at,note,recorded_by) VALUES (?,?,?,?,?,?,?)",
                           (cid, req.kind, req.amount, req.method, paid_at, req.note, user["id"])).lastrowid
        audit(conn, user, "case", cid, "payment_" + req.kind, f"{req.amount}")
        return {"id": pid}
    return run_idempotent(request, user, "payments.create", {"cid": cid, **req.model_dump()}, go)


@router.post("/payments/{pid}/void", status_code=201)
def void_payment(pid: int, req: ReasonIn, user: dict = Depends(staff)):
    if not req.reason.strip():
        raise HTTPException(status_code=422, detail="請填寫作廢原因")
    with tx() as conn:
        p = must(conn, "SELECT * FROM payments WHERE id=?", (pid,), "收款不存在")
        if p["kind"] == "refund":
            raise qs.conflict("退款紀錄不能作廢")
        if one(conn, "SELECT id FROM payments WHERE voids_payment_id=?", (pid,)):
            raise qs.conflict("此筆已作廢")
        c = one(conn, "SELECT status FROM cases WHERE id=?", (p["case_id"],))
        if c["status"] != "open":
            raise qs.conflict("案件已結案或取消，請先重新開啟")
        net = qs.case_receivable(conn, p["case_id"])["paid"]
        if net - p["amount"] < 0:
            raise qs.conflict("作廢後淨收款會變成負數（這筆款項已被部分退款），請改以退款處理", "void_after_refund")
        rid = conn.execute("INSERT INTO payments(case_id,kind,amount,method,paid_at,note,voids_payment_id,recorded_by) VALUES (?,?,?,?,?,?,?,?)",
                           (p["case_id"], "refund", p["amount"], p["method"], today(), f"作廢：{req.reason}", pid, user["id"])).lastrowid
        audit(conn, user, "case", p["case_id"], "payment_void", f"#{pid} {req.reason}")
        return {"id": rid}


@router.get("/receivables")
def receivables(user: dict = Depends(staff_read)):
    conn = get_db()
    try:
        out, recent = [], []
        for k in many(conn, "SELECT k.id,k.case_no,k.title,k.status,c.name AS customer_name FROM cases k JOIN customers c ON c.id=k.customer_id ORDER BY k.id DESC"):
            rc = qs.case_receivable(conn, k["id"])
            if rc["receivable"] or rc["paid"]:
                k.update({"receivable": rc["receivable"], "paid": rc["paid"], "outstanding": rc["outstanding"]})
                last = one(conn, "SELECT MAX(paid_at) d FROM payments WHERE case_id=? AND kind<>'refund'", (k["id"],))
                k["last_paid_at"] = last["d"]
                stage = qs.case_stage(conn, k | {"status": k["status"]})
                k["stage"] = stage
                if rc["outstanding"] != 0:
                    out.append(k)
        recent = many(conn, "SELECT p.*,k.case_no,c.name AS customer_name FROM payments p JOIN cases k ON k.id=p.case_id JOIN customers c ON c.id=k.customer_id ORDER BY p.id DESC LIMIT 50")
        voided = {p["voids_payment_id"] for p in recent if p["voids_payment_id"]}
        for p in recent:
            p["voided"] = p["id"] in voided
        return {"outstanding": out, "recent": recent, "total_outstanding": sum(x["outstanding"] for x in out if x["outstanding"] > 0)}
    finally:
        conn.close()
