# -*- coding: utf-8 -*-
"""客戶 / 服務地址 / 設備（系統、機組）/ 匯入匯出。"""
import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api import admin, audit, many, must, one, run_idempotent, staff, staff_read, any_user, today
from app.database import get_db, now_iso, tx
from app.migrate import normalize_phone
from app.services.equipment import SHARED_UNIT_FIELDS, eligible_system_ids, system_members, work_order_date

router = APIRouter(prefix="/api", tags=["customers"])


class CustomerIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    type: str = "individual"
    contact: str = ""
    phone: str = ""
    email: str = ""
    notes: str = ""
    address: str = ""          # 新增時可一併建立第一個服務地址
    confirm_duplicate: bool = False


class CustomerPatch(BaseModel):
    name: str | None = None
    type: str | None = None
    contact: str | None = None
    phone: str | None = None
    email: str | None = None
    notes: str | None = None


class AddressIn(BaseModel):
    label: str = ""
    address: str = Field(min_length=1)
    access_note: str = ""
    contact_name: str = ""
    contact_phone: str = ""


class AddressPatch(BaseModel):
    label: str | None = None
    address: str | None = None
    access_note: str | None = None
    contact_name: str | None = None
    contact_phone: str | None = None


def _dupes(conn, phone_norm: str, name: str, exclude: int = 0):
    out = []
    if phone_norm:
        out += many(conn, "SELECT id,name,phone,is_deleted FROM customers WHERE phone_norm=? AND id<>?", (phone_norm, exclude))
    return out


# ---------------------------------------------------------------- 客戶
@router.get("/customers")
def list_customers(q: str = "", archived: int = 0, user: dict = Depends(staff_read)):
    conn = get_db()
    try:
        sql = ("SELECT c.id,c.name,c.type,c.contact,c.phone,c.email,c.is_deleted,"
               "(SELECT COUNT(*) FROM addresses a WHERE a.customer_id=c.id AND a.archived=0) AS address_count,"
               "(SELECT COUNT(*) FROM cases k WHERE k.customer_id=c.id) AS case_count,"
               "(SELECT COUNT(*) FROM units u JOIN addresses a ON a.id=u.address_id WHERE a.customer_id=c.id AND u.status='active') AS unit_count,"
               "(SELECT MAX(w.scheduled_date) FROM work_orders w JOIN cases k ON k.id=w.case_id WHERE k.customer_id=c.id AND w.status='done') AS last_service "
               "FROM customers c WHERE c.is_deleted=?")
        args = [1 if archived else 0]
        if q.strip():
            like = f"%{q.strip()}%"
            sql += " AND (c.name LIKE ? OR c.phone LIKE ? OR c.phone_norm LIKE ? OR c.contact LIKE ? OR EXISTS (SELECT 1 FROM addresses a WHERE a.customer_id=c.id AND a.address LIKE ?))"
            args += [like, like, f"%{normalize_phone(q)}%" if normalize_phone(q) else like, like, like]
        sql += " ORDER BY c.name"
        return {"items": many(conn, sql, args)}
    finally:
        conn.close()


@router.post("/customers", status_code=201)
def create_customer(req: CustomerIn, request: Request, user: dict = Depends(staff)):
    pn = normalize_phone(req.phone)

    def go(conn):
        d = _dupes(conn, pn, req.name)
        if d and not req.confirm_duplicate:
            raise HTTPException(status_code=409, detail={"code": "duplicate", "message": "電話與既有客戶重複", "duplicates": d})
        cid = conn.execute(
            "INSERT INTO customers(name,type,contact,phone,phone_norm,email,notes,address,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (req.name.strip(), req.type, req.contact, req.phone, pn, req.email, req.notes, req.address, now_iso())).lastrowid
        aid = None
        if req.address.strip():
            aid = conn.execute(
                "INSERT INTO addresses(customer_id,label,address,contact_name,contact_phone) VALUES (?,?,?,?,?)",
                (cid, "主要地址", req.address.strip(), req.contact, req.phone)).lastrowid
        audit(conn, user, "customer", cid, "create", req.name)
        return {"id": cid, "address_id": aid}
    return run_idempotent(request, user, "customers.create", req.model_dump(), go)


@router.get("/customers/{cid}")
def get_customer(cid: int, user: dict = Depends(staff_read)):
    conn = get_db()
    try:
        c = must(conn, "SELECT * FROM customers WHERE id=?", (cid,), "客戶不存在")
        c["addresses"] = many(conn, "SELECT a.*,(SELECT COUNT(*) FROM units u WHERE u.address_id=a.id AND u.status='active') AS unit_count "
                                     "FROM addresses a WHERE customer_id=? ORDER BY archived, id", (cid,))
        c["cases"] = many(conn, "SELECT id,case_no,title,service_type,status,address_id,created_at FROM cases WHERE customer_id=? ORDER BY id DESC", (cid,))
        return c
    finally:
        conn.close()


@router.patch("/customers/{cid}")
def patch_customer(cid: int, req: CustomerPatch, user: dict = Depends(staff)):
    with tx() as conn:
        must(conn, "SELECT id FROM customers WHERE id=?", (cid,), "客戶不存在")
        data = req.model_dump(exclude_none=True)
        if "name" in data and not data["name"].strip():
            raise HTTPException(status_code=422, detail="客戶名稱不可空白")
        if "phone" in data:
            data["phone_norm"] = normalize_phone(data["phone"])
        if data:
            sets = ", ".join(f"{k}=?" for k in data)
            conn.execute(f"UPDATE customers SET {sets}, updated_at=? WHERE id=?", [*data.values(), now_iso(), cid])
        audit(conn, user, "customer", cid, "update", ",".join(data))
        return {"ok": True}


@router.post("/customers/{cid}/archive")
def archive_customer(cid: int, user: dict = Depends(staff)):
    with tx() as conn:
        must(conn, "SELECT id FROM customers WHERE id=?", (cid,), "客戶不存在")
        open_cases = conn.execute("SELECT COUNT(*) c FROM cases WHERE customer_id=? AND status='open'", (cid,)).fetchone()["c"]
        if open_cases:
            raise HTTPException(status_code=409, detail=f"尚有 {open_cases} 件進行中的案件，無法封存")
        conn.execute("UPDATE customers SET is_deleted=1, updated_at=? WHERE id=?", (now_iso(), cid))
        audit(conn, user, "customer", cid, "archive")
        return {"ok": True}


@router.post("/customers/{cid}/restore")
def restore_customer(cid: int, user: dict = Depends(staff)):
    with tx() as conn:
        must(conn, "SELECT id FROM customers WHERE id=?", (cid,), "客戶不存在")
        conn.execute("UPDATE customers SET is_deleted=0, updated_at=? WHERE id=?", (now_iso(), cid))
        audit(conn, user, "customer", cid, "restore")
        return {"ok": True}


@router.delete("/customers/{cid}")
def delete_customer(cid: int, user: dict = Depends(admin)):
    """只有完全沒有關聯資料才能真正刪除；其餘請封存。"""
    with tx() as conn:
        must(conn, "SELECT id FROM customers WHERE id=?", (cid,), "客戶不存在")
        n = conn.execute("SELECT (SELECT COUNT(*) FROM cases WHERE customer_id=?) + "
                         "(SELECT COUNT(*) FROM units u JOIN addresses a ON a.id=u.address_id WHERE a.customer_id=?) c", (cid, cid)).fetchone()["c"]
        if n:
            raise HTTPException(status_code=409, detail="已有案件或設備紀錄，無法刪除，請改為封存")
        conn.execute("DELETE FROM addresses WHERE customer_id=?", (cid,))
        conn.execute("DELETE FROM customers WHERE id=?", (cid,))
        audit(conn, user, "customer", cid, "delete")
        return {"ok": True}


class MergeIn(BaseModel):
    into_id: int


@router.post("/customers/{cid}/merge")
def merge_customer(cid: int, req: MergeIn, user: dict = Depends(admin)):
    """把 cid（重複的）併入 into_id：地址、案件移轉，來源封存。"""
    if cid == req.into_id:
        raise HTTPException(status_code=422, detail="不能併入自己")
    with tx() as conn:
        must(conn, "SELECT id FROM customers WHERE id=?", (cid,), "來源客戶不存在")
        must(conn, "SELECT id FROM customers WHERE id=?", (req.into_id,), "目標客戶不存在")
        conn.execute("UPDATE addresses SET customer_id=? WHERE customer_id=?", (req.into_id, cid))
        conn.execute("UPDATE cases SET customer_id=? WHERE customer_id=?", (req.into_id, cid))
        conn.execute("UPDATE customers SET is_deleted=1, notes=notes||?, updated_at=? WHERE id=?",
                     (f"\n[已併入客戶 #{req.into_id}]", now_iso(), cid))
        audit(conn, user, "customer", cid, "merge", f"into {req.into_id}")
        return {"ok": True}


# ---------------------------------------------------------------- 服務地址
@router.post("/customers/{cid}/addresses", status_code=201)
def add_address(cid: int, req: AddressIn, user: dict = Depends(staff)):
    with tx() as conn:
        must(conn, "SELECT id FROM customers WHERE id=?", (cid,), "客戶不存在")
        aid = conn.execute(
            "INSERT INTO addresses(customer_id,label,address,access_note,contact_name,contact_phone) VALUES (?,?,?,?,?,?)",
            (cid, req.label, req.address.strip(), req.access_note, req.contact_name, req.contact_phone)).lastrowid
        audit(conn, user, "address", aid, "create")
        return {"id": aid}


@router.patch("/addresses/{aid}")
def patch_address(aid: int, req: AddressPatch, user: dict = Depends(staff)):
    with tx() as conn:
        must(conn, "SELECT id FROM addresses WHERE id=?", (aid,), "地址不存在")
        data = req.model_dump(exclude_none=True)
        if "address" in data and not data["address"].strip():
            raise HTTPException(status_code=422, detail="地址不可空白")
        if data:
            conn.execute(f"UPDATE addresses SET {', '.join(k + '=?' for k in data)} WHERE id=?", [*data.values(), aid])
        audit(conn, user, "address", aid, "update")
        return {"ok": True}


@router.post("/addresses/{aid}/archive")
def archive_address(aid: int, user: dict = Depends(staff)):
    with tx() as conn:
        must(conn, "SELECT id FROM addresses WHERE id=?", (aid,), "地址不存在")
        n = conn.execute("SELECT COUNT(*) c FROM cases WHERE address_id=? AND status='open'", (aid,)).fetchone()["c"]
        if n:
            raise HTTPException(status_code=409, detail="此地址仍有進行中的案件")
        conn.execute("UPDATE addresses SET archived=1 WHERE id=?", (aid,))
        audit(conn, user, "address", aid, "archive")
        return {"ok": True}


@router.post("/addresses/{aid}/restore")
def restore_address(aid: int, user: dict = Depends(staff)):
    with tx() as conn:
        must(conn, "SELECT id FROM addresses WHERE id=?", (aid,), "地址不存在")
        conn.execute("UPDATE addresses SET archived=0 WHERE id=?", (aid,))
        return {"ok": True}


# ---------------------------------------------------------------- 設備
class UnitIn(BaseModel):
    unit_type: str = Field(pattern="^(indoor|outdoor|standalone)$")
    location: str = ""
    floor: str = ""
    brand: str = ""
    model: str = ""
    serial: str = ""
    refrigerant: str = ""
    capacity: str = ""
    installed_on: str = ""
    warranty_until: str = ""
    status: str = "active"
    notes: str = ""


class SystemIn(BaseModel):
    name: str = Field(min_length=1)
    kind: str = Field(default="one_to_one", pattern="^(one_to_one|one_to_two|multi)$")
    notes: str = ""
    units: list[UnitIn] = []


class UnitPatch(BaseModel):
    location: str | None = None
    floor: str | None = None
    brand: str | None = None
    model: str | None = None
    serial: str | None = None
    refrigerant: str | None = None
    capacity: str | None = None
    installed_on: str | None = None
    warranty_until: str | None = None
    status: str | None = Field(default=None, pattern="^(active|inactive|unverified)$")
    notes: str | None = None
    system_id: int | None = None


class RetireIn(BaseModel):
    reason: str = ""


class UnitInSystem(UnitIn):
    system_id: int | None = None


_UNIT_COLS = ("unit_type", "location", "floor", "brand", "model", "serial", "refrigerant", "capacity", "installed_on",
              "warranty_until", "status", "notes")


def _insert_unit(conn, address_id, system_id, u: UnitIn):
    if u.unit_type == "standalone":
        system_id = None
    elif system_id is None:
        raise HTTPException(status_code=422, detail="室內機/室外機必須屬於某個系統")
    vals = [getattr(u, c) for c in _UNIT_COLS]
    return conn.execute(
        f"INSERT INTO units(address_id,system_id,{','.join(_UNIT_COLS)}) VALUES (?,?,{','.join('?' * len(_UNIT_COLS))})",
        [address_id, system_id, *vals]).lastrowid


@router.get("/addresses")
def list_addresses(q: str = "", units: str = "", limit: int = 300, user: dict = Depends(staff_read)):
    """units=with（有使用中機組）/ without（尚無）；q 可搜客戶、地址、標籤，以及機組品牌／型號／位置、系統名稱。"""
    conn = get_db()
    try:
        limit = max(1, min(limit, 1000))
        base = ("FROM addresses a JOIN customers c ON c.id=a.customer_id WHERE a.archived=0 AND c.is_deleted=0")
        has_u = "EXISTS (SELECT 1 FROM units u WHERE u.address_id=a.id AND u.status='active')"
        args = []
        where = ""
        if q.strip():
            where += (" AND (a.address LIKE ? OR c.name LIKE ? OR a.label LIKE ? OR EXISTS (SELECT 1 FROM units u WHERE u.address_id=a.id "
                      "AND (u.brand LIKE ? OR u.model LIKE ? OR u.location LIKE ?)) OR EXISTS (SELECT 1 FROM systems s WHERE s.address_id=a.id AND s.name LIKE ?))")
            args += [f"%{q.strip()}%"] * 7
        if units == "with":
            where += f" AND {has_u}"
        elif units == "without":
            where += f" AND NOT {has_u}"
        sql = ("SELECT a.id,a.label,a.address,a.archived,c.id AS customer_id,c.name AS customer_name,"
               "(SELECT COUNT(*) FROM units u WHERE u.address_id=a.id AND u.status='active') AS unit_count,"
               "(SELECT COUNT(*) FROM systems s WHERE s.address_id=a.id AND s.status='active') AS system_count,"
               "(SELECT GROUP_CONCAT(s.name, '、') FROM systems s WHERE s.address_id=a.id AND s.status='active') AS system_names,"
               "(SELECT MAX(w.scheduled_date) FROM work_orders w JOIN cases k ON k.id=w.case_id WHERE k.address_id=a.id AND w.status='done') AS last_service "
               + base + where)
        total = conn.execute("SELECT COUNT(*) n " + base + where, args).fetchone()["n"]
        return {"items": many(conn, sql + " ORDER BY c.name, a.id LIMIT ?", [*args, limit]), "total": total}
    finally:
        conn.close()


@router.get("/addresses/{aid}/equipment")
def address_equipment(aid: int, user: dict = Depends(any_user)):
    conn = get_db()
    try:
        a = must(conn, "SELECT a.*,c.name AS customer_name FROM addresses a JOIN customers c ON c.id=a.customer_id WHERE a.id=?", (aid,), "地址不存在")
        if user["role"] == "tech":
            ok = one(conn, "SELECT 1 FROM work_orders w JOIN cases k ON k.id=w.case_id WHERE k.address_id=? AND w.tech_id=?", (aid, user["id"]))
            if not ok:
                raise HTTPException(status_code=403, detail="無權限")
        systems = many(conn, "SELECT * FROM systems WHERE address_id=? ORDER BY status, id", (aid,))
        units = many(conn, "SELECT * FROM units WHERE address_id=? ORDER BY id", (aid,))
        for s in systems:
            s["units"] = [u for u in units if u["system_id"] == s["id"]]
        photos = many(conn, "SELECT l.id AS link_id,l.attachment_id,l.category,l.caption FROM attachment_links l WHERE l.address_id=? ORDER BY l.id DESC", (aid,))
        return {"address": a, "systems": systems, "standalone": [u for u in units if u["system_id"] is None], "photos": photos}
    finally:
        conn.close()


@router.post("/addresses/{aid}/systems", status_code=201)
def add_system(aid: int, req: SystemIn, request: Request, user: dict = Depends(staff)):
    def go(conn):
        must(conn, "SELECT id FROM addresses WHERE id=?", (aid,), "地址不存在")
        sid = conn.execute("INSERT INTO systems(address_id,name,kind,notes) VALUES (?,?,?,?)", (aid, req.name, req.kind, req.notes)).lastrowid
        outs = sum(1 for u in req.units if u.unit_type == "outdoor")
        ins = sum(1 for u in req.units if u.unit_type == "indoor")
        if req.kind == "one_to_one" and (outs > 1 or ins > 1):
            raise HTTPException(status_code=422, detail="一對一系統最多 1 室內機 + 1 室外機")
        if req.kind == "one_to_two" and (outs > 1 or ins > 2):
            raise HTTPException(status_code=422, detail="一對二系統最多 1 室外機 + 2 室內機")
        if any(u.unit_type == "standalone" for u in req.units):
            raise HTTPException(status_code=422, detail="系統內不能放獨立機")
        ids = [_insert_unit(conn, aid, sid, u) for u in req.units]
        audit(conn, user, "system", sid, "create", req.name)
        return {"id": sid, "unit_ids": ids}
    return run_idempotent(request, user, "systems.create", {"aid": aid, **req.model_dump()}, go)


@router.post("/addresses/{aid}/units", status_code=201)
def add_unit(aid: int, req: UnitInSystem, user: dict = Depends(staff)):
    with tx() as conn:
        must(conn, "SELECT id FROM addresses WHERE id=?", (aid,), "地址不存在")
        if req.system_id is not None:
            s = must(conn, "SELECT address_id FROM systems WHERE id=?", (req.system_id,), "系統不存在")
            if s["address_id"] != aid:
                raise HTTPException(status_code=422, detail="系統不屬於此地址")
        uid = _insert_unit(conn, aid, req.system_id, req)
        audit(conn, user, "unit", uid, "create")
        return {"id": uid}


@router.get("/units/{uid}")
def get_unit(uid: int, user: dict = Depends(staff_read)):
    conn = get_db()
    try:
        u = must(conn, "SELECT * FROM units WHERE id=?", (uid,), "設備不存在")
        members = system_members(conn, uid)
        u["system_unit_ids"] = [member["id"] for member in members if member["id"] != uid]
        unit_ids = [uid, *u["system_unit_ids"]]
        placeholders = ",".join("?" for _ in unit_ids)
        linked = many(conn,
            "SELECT DISTINCT k.id AS case_id,k.case_no,k.title,w.id AS work_order_id,w.wo_no,w.scheduled_date,w.completed_at,w.status,w.created_at,wu.unit_id AS linked_unit_id "
            "FROM work_order_units wu JOIN work_order_lines wl ON wl.id=wu.work_order_line_id "
            f"JOIN work_orders w ON w.id=wl.work_order_id JOIN cases k ON k.id=w.case_id WHERE wu.unit_id IN ({placeholders}) ORDER BY w.id DESC", unit_ids)
        history = {}
        for row in linked:
            if row["linked_unit_id"] == uid or row["linked_unit_id"] in eligible_system_ids(members, uid, work_order_date(row)):
                row.pop("linked_unit_id")
                row.pop("created_at")
                history[row["work_order_id"]] = row
        u["history"] = list(history.values())
        u["photos"] = many(conn, "SELECT l.id AS link_id,l.attachment_id,l.category,l.caption,l.created_at FROM attachment_links l WHERE l.unit_id=? ORDER BY l.id DESC", (uid,))
        return u
    finally:
        conn.close()


@router.patch("/units/{uid}")
def patch_unit(uid: int, req: UnitPatch, user: dict = Depends(staff)):
    with tx() as conn:
        u = must(conn, "SELECT * FROM units WHERE id=?", (uid,), "設備不存在")
        data = req.model_dump(exclude_none=True)
        if "system_id" in data:
            if u["unit_type"] == "standalone":
                raise HTTPException(status_code=422, detail="獨立機不屬於系統")
            s = must(conn, "SELECT address_id FROM systems WHERE id=?", (data["system_id"],), "系統不存在")
            if s["address_id"] != u["address_id"]:
                raise HTTPException(status_code=422, detail="系統不屬於同一地址")
        if data:
            conn.execute(f"UPDATE units SET {', '.join(k + '=?' for k in data)} WHERE id=?", [*data.values(), uid])
            shared = {k: data[k] for k in SHARED_UNIT_FIELDS if k in data and data[k] != u[k]}
            if shared:
                for member in system_members(conn, uid):
                    if member["id"] != uid:
                        conn.execute(f"UPDATE units SET {', '.join(k + '=?' for k in shared)} WHERE id=?", [*shared.values(), member["id"]])
                        audit(conn, user, "unit", member["id"], "update", "同系統共用資料同步：" + ",".join(shared))
        audit(conn, user, "unit", uid, "update", ",".join(data))
        return {"ok": True}


@router.post("/units/{uid}/retire")
def retire_unit(uid: int, req: RetireIn, user: dict = Depends(staff)):
    with tx() as conn:
        must(conn, "SELECT id FROM units WHERE id=?", (uid,), "設備不存在")
        conn.execute("UPDATE units SET status='retired', retired_at=?, retire_reason=? WHERE id=?", (today(), req.reason, uid))
        audit(conn, user, "unit", uid, "retire", req.reason)
        return {"ok": True}


@router.post("/units/{uid}/replace", status_code=201)
def replace_unit(uid: int, req: UnitIn, user: dict = Depends(staff)):
    """汰換：建立新機組（同系統），舊機標記退役並指向新機。"""
    with tx() as conn:
        old = must(conn, "SELECT * FROM units WHERE id=?", (uid,), "設備不存在")
        if old["status"] == "retired":
            raise HTTPException(status_code=409, detail="此設備已退役")
        if req.unit_type != old["unit_type"]:
            raise HTTPException(status_code=422, detail="汰換須為同類型機組")
        new_id = _insert_unit(conn, old["address_id"], old["system_id"], req)
        conn.execute("UPDATE units SET status='retired', retired_at=?, retire_reason='汰換', replaced_by_unit_id=? WHERE id=?",
                     (today(), new_id, uid))
        audit(conn, user, "unit", uid, "replace", f"-> {new_id}")
        return {"id": new_id}


@router.patch("/systems/{sid}")
def patch_system(sid: int, req: dict, user: dict = Depends(staff)):
    with tx() as conn:
        must(conn, "SELECT id FROM systems WHERE id=?", (sid,), "系統不存在")
        data = {k: v for k, v in req.items() if k in ("name", "notes", "status")}
        if data.get("status") not in (None, "active", "retired"):
            raise HTTPException(status_code=422, detail="狀態不正確")
        if data:
            conn.execute(f"UPDATE systems SET {', '.join(k + '=?' for k in data)} WHERE id=?", [*data.values(), sid])
        if data.get("status") == "retired":
            conn.execute("UPDATE units SET status='retired', retired_at=?, retire_reason='系統退役' WHERE system_id=? AND status<>'retired'", (today(), sid))
        audit(conn, user, "system", sid, "update")
        return {"ok": True}


# ---------------------------------------------------------------- 匯入/匯出
class ImportIn(BaseModel):
    rows: list[dict]
    dry_run: bool = True


@router.post("/import/customers")
def import_customers(req: ImportIn, user: dict = Depends(staff)):
    """rows: {name, phone, contact, email, address}；以電話判斷重複（重複者略過並回報）。"""
    results, created = [], 0
    with tx() as conn:
        seen = set()
        for i, r in enumerate(req.rows, 1):
            name = (r.get("name") or "").strip()
            phone = (r.get("phone") or "").strip()
            pn = normalize_phone(phone)
            if not name:
                results.append({"row": i, "status": "error", "message": "缺少客戶名稱"})
                continue
            if pn and (pn in seen or _dupes(conn, pn, name)):
                results.append({"row": i, "status": "duplicate", "message": f"{name}：電話已存在，略過"})
                continue
            seen.add(pn)
            results.append({"row": i, "status": "ok", "message": name})
            if not req.dry_run:
                cid = conn.execute(
                    "INSERT INTO customers(name,contact,phone,phone_norm,email,address,updated_at) VALUES (?,?,?,?,?,?,?)",
                    (name, r.get("contact", ""), phone, pn, r.get("email", ""), r.get("address", ""), now_iso())).lastrowid
                if (r.get("address") or "").strip():
                    conn.execute("INSERT INTO addresses(customer_id,label,address,contact_name,contact_phone) VALUES (?,?,?,?,?)",
                                 (cid, "主要地址", r["address"].strip(), r.get("contact", ""), phone))
                created += 1
        if not req.dry_run:
            audit(conn, user, "import", None, "customers", f"{created} rows")
    return {"results": results, "created": created, "dry_run": req.dry_run}


@router.get("/export/customers.csv")
def export_customers(user: dict = Depends(staff_read)):
    conn = get_db()
    try:
        rows = many(conn, "SELECT c.id,c.name,c.contact,c.phone,c.email,c.is_deleted,a.address FROM customers c "
                          "LEFT JOIN addresses a ON a.customer_id=c.id AND a.archived=0 ORDER BY c.id,a.id")
    finally:
        conn.close()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "name", "contact", "phone", "email", "archived", "address"])
    for r in rows:
        w.writerow([_safe(r[k]) for k in ("id", "name", "contact", "phone", "email", "is_deleted", "address")])
    data = "﻿" + buf.getvalue()
    return Response(data, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=customers.csv"})


def _safe(v):
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s
