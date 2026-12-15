# -*- coding: utf-8 -*-
"""報價核心規則：版本、明細、發出（快照）、決定、應收、推導狀態。所有函式都在呼叫端的交易內執行。"""
import json
import math
from datetime import datetime, timedelta

from fastapi import HTTPException

from app.api import many, must, one, today
from app.database import next_no, now_iso
from app.services.pricing import line_amount, totals

TECH_HIDDEN = {"unit_price", "amount", "subtotal", "tax", "total", "totals", "cost", "net"}


def day_code() -> str:
    return datetime.now().strftime("%y%m%d")


def conflict(msg: str, code: str = "conflict"):
    return HTTPException(status_code=409, detail={"code": code, "message": msg})


# ------------------------------------------------------------------ 讀取
def version_lines(conn, vid: int, with_cost: bool = False):
    lines = many(conn, "SELECT * FROM quote_lines WHERE version_id=? ORDER BY line_no", (vid,))
    for ln in lines:
        ln["unit_ids"] = [r["unit_id"] for r in conn.execute("SELECT unit_id FROM quote_line_units WHERE line_id=?", (ln["id"],))]
        ln["amount"] = line_amount(ln)
        if with_cost:
            c = conn.execute("SELECT cost FROM quote_line_costs WHERE line_id=?", (ln["id"],)).fetchone()
            ln["cost"] = c["cost"] if c else None
    return lines


def version_rev(conn, vid: int) -> str:
    """草稿內容指紋：版本所有可編輯欄位 + 每一行（含設備連結、成本、包含對象）+ 案件/客戶/地址欄位。
    編輯器發出/儲存/刪除前用它確認「我看到的內容」就是伺服器上的內容。"""
    import hashlib
    v = one(conn, "SELECT * FROM quote_versions WHERE id=?", (vid,))
    v = {k: v[k] for k in v.keys() if k not in ("updated_at", "id")}
    ctx = {}
    c = one(conn, "SELECT k.* FROM quote_versions v JOIN quotes q ON q.id=v.quote_id JOIN cases k ON k.id=q.case_id WHERE v.id=?", (vid,)) or {}
    for name, table, key in (("case", None, None), ("customer", "customers", c.get("customer_id")), ("address", "addresses", c.get("address_id"))):
        row = c if table is None else (one(conn, f"SELECT * FROM {table} WHERE id=?", (key,)) or {})
        ctx[name] = {k: val for k, val in dict(row).items() if k not in ("updated_at", "status", "closed_at")}
    rows = many(conn, "SELECT * FROM quote_lines WHERE version_id=? ORDER BY line_no", (vid,))
    no = {r["id"]: r["line_no"] for r in rows}
    lines = []
    for r in rows:
        units = sorted(x["unit_id"] for x in conn.execute("SELECT unit_id FROM quote_line_units WHERE line_id=?", (r["id"],)))
        cost = conn.execute("SELECT cost FROM quote_line_costs WHERE line_id=?", (r["id"],)).fetchone()
        d = {k: r[k] for k in r.keys() if k not in ("id", "version_id", "included_in_line_id")}
        d["included_in"] = no.get(r["included_in_line_id"])
        d["units"] = units
        d["cost"] = cost["cost"] if cost else None
        lines.append(d)
    return hashlib.sha1(json.dumps([v, ctx, lines], ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def case_rev(conn, cid: int) -> str:
    """案件內所有草稿的內容指紋（刪除案件前核對：確認期間不能有人更新草稿）。"""
    import hashlib
    vs = many(conn, "SELECT v.id FROM quote_versions v JOIN quotes q ON q.id=v.quote_id WHERE q.case_id=? AND v.status='draft' ORDER BY v.id", (cid,))
    c = one(conn, "SELECT * FROM cases WHERE id=?", (cid,)) or {}
    c = {k: val for k, val in dict(c).items() if k not in ("updated_at",)}
    return hashlib.sha1(json.dumps([c, [[x["id"], version_rev(conn, x["id"])] for x in vs]], ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:16]


def effective_accept(conn, version_id: int):
    return one(conn, "SELECT * FROM decisions WHERE version_id=? AND revoked_at IS NULL", (version_id,))


def version_state(conn, v: dict) -> str:
    """推導狀態：draft / withdrawn / accepted / rejected / expired / superseded / issued(待回覆)。"""
    if v["status"] in ("draft", "withdrawn"):
        return v["status"]
    d = effective_accept(conn, v["id"])
    if d:
        return "accepted" if d["kind"] == "accept" else "rejected"
    newer = one(conn, "SELECT id FROM quote_versions WHERE quote_id=? AND version_no>? AND status='issued'", (v["quote_id"], v["version_no"]))
    if newer:
        return "superseded"
    if v["valid_until"] and v["valid_until"] < today():
        return "expired"
    return "issued"


def quote_summary(conn, q: dict, include_lines=False, with_cost=False):
    vs = many(conn, "SELECT * FROM quote_versions WHERE quote_id=? ORDER BY version_no", (q["id"],))
    out = dict(q)
    out["versions"] = []
    for v in vs:
        item = {k: v[k] for k in ("id", "version_no", "status", "valid_until", "tax_mode", "tax_rate", "payment_terms",
                                   "warranty_text", "customer_note", "internal_note", "issued_at", "withdrawn_at", "total_cached", "created_at")}
        item["state"] = version_state(conn, v)
        lines = version_lines(conn, v["id"], with_cost)
        item["totals"] = totals(lines, v["tax_mode"], v["tax_rate"])
        if v["status"] != "draft" and v["snapshot_json"]:
            item["totals"] = json.loads(v["snapshot_json"])["totals"]  # 發出後一律以快照金額為準（舊單遷移時可能與重算不同）
        if include_lines:
            item["lines"] = lines
        item["decision"] = effective_accept(conn, v["id"])
        out["versions"].append(item)
    out["current_version"] = out["versions"][-1] if out["versions"] else None
    return out


def case_receivable(conn, case_id: int) -> dict:
    """應收 = 各報價「目前有效且為接受」的版本之總額（來自發出時快照）。"""
    rows = many(conn,
        "SELECT q.id AS quote_id,q.quote_no,q.kind,v.id AS version_id,v.version_no,v.snapshot_json "
        "FROM quotes q JOIN quote_versions v ON v.quote_id=q.id JOIN decisions d ON d.version_id=v.id JOIN cases k ON k.id=q.case_id "
        "WHERE q.case_id=? AND k.status<>'cancelled' AND d.kind='accept' AND d.revoked_at IS NULL ORDER BY q.id", (case_id,))
    total, items = 0, []
    for r in rows:
        snap = json.loads(r["snapshot_json"])
        t = snap["totals"]["total"]
        total += t
        items.append({"quote_id": r["quote_id"], "quote_no": r["quote_no"], "kind": r["kind"], "version_no": r["version_no"], "total": t})
    paid = conn.execute("SELECT COALESCE(SUM(CASE WHEN kind='refund' THEN -amount ELSE amount END),0) s FROM payments WHERE case_id=?", (case_id,)).fetchone()["s"]
    return {"receivable": total, "paid": paid, "outstanding": total - paid, "items": items}


# ------------------------------------------------------------------ 草稿編輯
def _check_lines(conn, lines: list, case: dict):
    for i, ln in enumerate(lines, 1):
        st = ln["price_state"]
        if st == "priced" and ln.get("unit_price") is None:
            raise HTTPException(status_code=422, detail=f"第 {i} 行：已定價需填單價")
        for uid in ln.get("unit_ids") or []:
            u = one(conn, "SELECT address_id FROM units WHERE id=?", (uid,))
            if not u or u["address_id"] != case["address_id"]:
                raise HTTPException(status_code=422, detail=f"第 {i} 行：設備不屬於此案件地址")
        sid = ln.get("target_system_id")
        if sid:
            s = one(conn, "SELECT address_id FROM systems WHERE id=?", (sid,))
            if not s or s["address_id"] != case["address_id"]:
                raise HTTPException(status_code=422, detail=f"第 {i} 行：系統不屬於此案件地址")


def replace_draft_lines(conn, version_id: int, lines: list, case: dict):
    """整批取代草稿明細（草稿才可改；trigger 另有保護）。"""
    _check_lines(conn, lines, case)
    conn.execute("DELETE FROM quote_line_costs WHERE line_id IN (SELECT id FROM quote_lines WHERE version_id=?)", (version_id,))
    conn.execute("DELETE FROM quote_line_units WHERE line_id IN (SELECT id FROM quote_lines WHERE version_id=?)", (version_id,))
    conn.execute("DELETE FROM quote_lines WHERE version_id=?", (version_id,))
    ids = {}
    for i, ln in enumerate(lines, 1):
        st = ln["price_state"]
        price = ln.get("unit_price") if st == "priced" else None
        lid = conn.execute(
            "INSERT INTO quote_lines(version_id,line_no,kind,name,description,qty,unit,unit_price,price_state,state_reason,target_system_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (version_id, i, ln.get("kind", "item"), ln["name"], ln.get("description", ""), ln.get("qty", 1), ln.get("unit", "式"),
             price, st, ln.get("state_reason", ""), ln.get("target_system_id"))).lastrowid
        ids[i] = lid
        for uid in dict.fromkeys(ln.get("unit_ids") or []):
            conn.execute("INSERT INTO quote_line_units(line_id,unit_id) VALUES (?,?)", (lid, uid))
        if ln.get("cost") is not None:
            conn.execute("INSERT INTO quote_line_costs(line_id,cost) VALUES (?,?)", (lid, int(ln["cost"])))
    # included_in：以「第幾行」表示
    for i, ln in enumerate(lines, 1):
        ref = ln.get("included_in_line_no")
        if ref:
            if ref == i or ref not in ids:
                raise HTTPException(status_code=422, detail=f"第 {i} 行：包含於的項目不正確")
            conn.execute("UPDATE quote_lines SET included_in_line_id=? WHERE id=?", (ids[ref], ids[i]))
    conn.execute("UPDATE quote_versions SET updated_at=? WHERE id=?", (now_iso(), version_id))


def completeness(conn, v: dict, case: dict) -> list:
    """回傳『不能發出』的原因清單（空 = 可發出）。"""
    problems = []
    lines = version_lines(conn, v["id"])
    items = [ln for ln in lines if ln["kind"] == "item"]
    if not items:
        problems.append("至少需要一個報價項目")
    for ln in items:
        if not (ln["qty"] > 0) or abs(round(ln["qty"], 2) - ln["qty"]) > 1e-9:
            problems.append(f"「{ln['name']}」數量必須大於 0 且最多兩位小數")
        if ln["price_state"] == "unpriced":
            problems.append(f"「{ln['name']}」尚未定價")
        elif ln["price_state"] in ("free", "included") and not ln["state_reason"].strip():
            problems.append(f"「{ln['name']}」為{'免費' if ln['price_state'] == 'free' else '包含於其他項目'}，請填寫原因")
        if ln["price_state"] == "included" and not ln["included_in_line_id"]:
            problems.append(f"「{ln['name']}」請指定包含於哪個項目")
    if not v["valid_until"]:
        problems.append("請填寫有效期限")
    if v["tax_mode"] not in ("exclusive", "inclusive", "exempt"):
        problems.append("請選擇稅別")
    cust = one(conn, "SELECT name,is_deleted FROM customers WHERE id=?", (case["customer_id"],))
    if not cust or cust["is_deleted"]:
        problems.append("客戶已封存，請先還原")
    addr = one(conn, "SELECT address,archived FROM addresses WHERE id=?", (case["address_id"],))
    if not addr or addr["archived"]:
        problems.append("服務地址已封存")
    for ln in lines:
        for uid in ln["unit_ids"]:
            u = one(conn, "SELECT address_id FROM units WHERE id=?", (uid,))
            if not u or u["address_id"] != case["address_id"]:
                problems.append(f"「{ln['name']}」連結的設備不屬於此案件的服務地址，請重新選擇")
                break
    for ln in lines:
        if ln.get("target_system_id"):
            sy = one(conn, "SELECT address_id FROM systems WHERE id=?", (ln["target_system_id"],))
            if not sy or sy["address_id"] != case["address_id"]:
                problems.append(f"「{ln['name']}」連結的系統不屬於此案件的服務地址，請重新選擇")
    t = totals(lines, v["tax_mode"], v["tax_rate"])
    if t["total"] < 0:
        problems.append("總額不能為負數")
    return problems


def build_snapshot(conn, v: dict, q: dict, case: dict, issued_at: str) -> dict:
    cust = one(conn, "SELECT id,name,contact,phone,email FROM customers WHERE id=?", (case["customer_id"],))
    addr = one(conn, "SELECT id,address,contact_name,contact_phone FROM addresses WHERE id=?", (case["address_id"],))
    lines = version_lines(conn, v["id"])
    for ln in lines:
        ln.pop("version_id", None)
    return {
        "quote_no": q["quote_no"], "kind": q["kind"], "version_no": v["version_no"], "issued_at": issued_at,
        "case_no": case["case_no"], "case_title": case["title"], "service_type": case["service_type"],
        "customer": cust, "address": addr, "valid_until": v["valid_until"], "tax_mode": v["tax_mode"], "tax_rate": v["tax_rate"],
        "payment_terms": v["payment_terms"], "warranty_text": v["warranty_text"], "customer_note": v["customer_note"],
        "lines": lines, "totals": totals(lines, v["tax_mode"], v["tax_rate"]),
    }


def issue_version(conn, user, v: dict, q: dict, case: dict, force: bool = False):
    if v["status"] != "draft":
        raise conflict("只有草稿可以發出")
    problems = completeness(conn, v, case)
    if problems:
        raise HTTPException(status_code=422, detail={"code": "incomplete", "message": "報價內容未完整", "problems": problems})
    at = now_iso()
    snap = build_snapshot(conn, v, q, case, at)
    conn.execute("UPDATE quote_versions SET status='issued', issued_at=?, issued_by=?, snapshot_json=?, total_cached=?, updated_at=? WHERE id=?",
                 (at, user["id"], json.dumps(snap, ensure_ascii=False), snap["totals"]["total"], at, v["id"]))
    return snap


def new_draft_from(conn, user, quote_id: int, src_vid: int | None = None) -> int:
    """從某版本複製出下一版草稿。一個報價同時只能有一份草稿。"""
    if one(conn, "SELECT id FROM quote_versions WHERE quote_id=? AND status='draft'", (quote_id,)):
        raise conflict("已有一份草稿，請先編輯或刪除")
    last = must(conn, "SELECT * FROM quote_versions WHERE quote_id=? ORDER BY version_no DESC LIMIT 1", (quote_id,))
    src = must(conn, "SELECT * FROM quote_versions WHERE id=?", (src_vid or last["id"],))
    no = last["version_no"] + 1
    vid = conn.execute(
        "INSERT INTO quote_versions(quote_id,version_no,status,valid_until,tax_mode,tax_rate,payment_terms,warranty_text,customer_note,internal_note,created_by) "
        "VALUES (?,?,'draft',?,?,?,?,?,?,?,?)",
        (quote_id, no, "", src["tax_mode"], src["tax_rate"], src["payment_terms"], src["warranty_text"], src["customer_note"],
         src["internal_note"], user["id"])).lastrowid
    old = many(conn, "SELECT * FROM quote_lines WHERE version_id=? ORDER BY line_no", (src["id"],))
    idmap = {}
    for ln in old:
        nid = conn.execute(
            "INSERT INTO quote_lines(version_id,line_no,kind,name,description,qty,unit,unit_price,price_state,state_reason,target_system_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (vid, ln["line_no"], ln["kind"], ln["name"], ln["description"], ln["qty"], ln["unit"], ln["unit_price"],
             ln["price_state"], ln["state_reason"], ln["target_system_id"])).lastrowid
        idmap[ln["id"]] = nid
        conn.execute("INSERT INTO quote_line_units(line_id,unit_id) SELECT ?,unit_id FROM quote_line_units WHERE line_id=?", (nid, ln["id"]))
        conn.execute("INSERT INTO quote_line_costs(line_id,cost) SELECT ?,cost FROM quote_line_costs WHERE line_id=?", (nid, ln["id"]))
    for ln in old:
        if ln["included_in_line_id"] in idmap:
            conn.execute("UPDATE quote_lines SET included_in_line_id=? WHERE id=?", (idmap[ln["included_in_line_id"]], idmap[ln["id"]]))
    return vid


# ------------------------------------------------------------------ 決定
def record_decision(conn, user, v: dict, kind: str, occurred_at: str, channel: str, verbal: bool, reason: str):
    if v["status"] != "issued":
        raise conflict("只有已發出的版本可以記錄客戶決定")
    if effective_accept(conn, v["id"]):
        raise conflict("此版本已有客戶決定，請先撤銷再重新記錄")
    newer = one(conn, "SELECT id FROM quote_versions WHERE quote_id=? AND version_no>? AND status='issued'", (v["quote_id"], v["version_no"]))
    if newer:
        raise conflict("這個版本已被新版取代，請對最新版本記錄客戶決定", "superseded")
    if kind == "accept":
        # 同一份報價較早版本的接受自動被本版取代（保留紀錄，標記撤銷）
        olds = many(conn,
            "SELECT d.id FROM decisions d JOIN quote_versions x ON x.id=d.version_id "
            "WHERE x.quote_id=? AND d.kind='accept' AND d.revoked_at IS NULL", (v["quote_id"],))
        case_id = one(conn, "SELECT case_id FROM quotes WHERE id=?", (v["quote_id"],))["case_id"]
        if olds:
            paid = conn.execute("SELECT COALESCE(SUM(CASE WHEN kind='refund' THEN -amount ELSE amount END),0) s FROM payments WHERE case_id=?", (case_id,)).fetchone()["s"]
            if paid > 0:
                raise conflict("此案件已有收款，不能用新版本取代已接受的舊版；請先處理收款，或改開追加報價單", "has_payments")
        for o in olds:
            wo = conn.execute(
                "SELECT COUNT(*) c FROM work_order_lines wl JOIN work_orders w ON w.id=wl.work_order_id JOIN quote_lines ql ON ql.id=wl.quote_line_id "
                "JOIN decisions d ON d.version_id=ql.version_id WHERE d.id=? AND w.status<>'cancelled'", (o["id"],)).fetchone()["c"]
            if wo:
                raise conflict("舊版本已有派工，無法由新版本取代；請改開追加報價單", "has_workorders")
            conn.execute("UPDATE decisions SET revoked_at=?, revoked_by=?, revoke_reason=? WHERE id=?",
                         (now_iso(), user["id"], f"被 v{v['version_no']} 取代", o["id"]))
    did = conn.execute(
        "INSERT INTO decisions(version_id,kind,verbal,occurred_at,recorded_at,channel,reason,recorded_by) VALUES (?,?,?,?,?,?,?,?)",
        (v["id"], kind, 1 if verbal else 0, occurred_at, now_iso(), channel, reason, user["id"])).lastrowid
    return did


def revoke_decision(conn, user, d: dict, reason: str):
    if d["revoked_at"]:
        raise conflict("此決定已撤銷")
    used = conn.execute(
        "SELECT COUNT(*) c FROM work_order_lines wl JOIN work_orders w ON w.id=wl.work_order_id JOIN quote_lines ql ON ql.id=wl.quote_line_id "
        "WHERE ql.version_id=? AND w.status<>'cancelled'", (d["version_id"],)).fetchone()["c"]
    if used and d["kind"] == "accept":
        raise conflict("已有派工，請先取消工單；若客戶已付款請走退款流程", "has_workorders")
    paid = 0
    if d["kind"] == "accept":
        v = one(conn, "SELECT quote_id FROM quote_versions WHERE id=?", (d["version_id"],))
        case_id = one(conn, "SELECT case_id FROM quotes WHERE id=?", (v["quote_id"],))["case_id"]
        paid = conn.execute("SELECT COALESCE(SUM(CASE WHEN kind='refund' THEN -amount ELSE amount END),0) s FROM payments WHERE case_id=?", (case_id,)).fetchone()["s"]
    if paid > 0:
        raise conflict("此案件已有收款，請先處理退款再撤銷接受", "has_payments")
    conn.execute("UPDATE decisions SET revoked_at=?, revoked_by=?, revoke_reason=? WHERE id=?", (now_iso(), user["id"], reason, d["id"]))


# ------------------------------------------------------------------ 案件階段（推導）
STAGES = {
    "cancelled": "已取消", "closed": "已結案", "quoting": "報價中", "awaiting": "待客戶回覆", "rejected": "客戶拒絕",
    "to_schedule": "待排程", "scheduled": "已排程", "in_progress": "施工中", "awaiting_payment": "待收款", "ready_to_close": "可結案",
}


def case_stage(conn, case: dict) -> dict:
    if case["status"] in ("cancelled", "closed"):
        return {"key": case["status"], "label": STAGES[case["status"]]}
    cid = case["id"]
    rc = case_receivable(conn, cid)
    accepted = bool(rc["items"])
    wos = many(conn, "SELECT status FROM work_orders WHERE case_id=? AND status<>'cancelled'", (cid,))
    if not accepted:
        v = one(conn, "SELECT v.id FROM quote_versions v JOIN quotes q ON q.id=v.quote_id WHERE q.case_id=? AND v.status='issued' ORDER BY v.id DESC LIMIT 1", (cid,))
        if not v:
            return {"key": "quoting", "label": STAGES["quoting"]}
        rej = one(conn, "SELECT 1 x FROM decisions d JOIN quote_versions v ON v.id=d.version_id JOIN quotes q ON q.id=v.quote_id "
                        "WHERE q.case_id=? AND d.kind='reject' AND d.revoked_at IS NULL", (cid,))
        has_open = any(version_state(conn, dict(x)) == "issued" for x in conn.execute(
            "SELECT v.* FROM quote_versions v JOIN quotes q ON q.id=v.quote_id WHERE q.case_id=? AND v.status='issued'", (cid,)))
        if rej and not has_open:
            return {"key": "rejected", "label": STAGES["rejected"]}
        return {"key": "awaiting", "label": STAGES["awaiting"]}
    if not wos:
        return {"key": "to_schedule", "label": STAGES["to_schedule"]}
    sts = {w["status"] for w in wos}
    if sts <= {"done"} and any(a["qty"] - a["allocated"] > 1e-9 for a in allocation(conn, cid)):
        return {"key": "to_schedule", "label": STAGES["to_schedule"]}  # 還有已接受項目沒派工
    if sts <= {"done"}:
        # 全數完工：看是否已派完、已收款
        if rc["outstanding"] > 0:
            return {"key": "awaiting_payment", "label": STAGES["awaiting_payment"]}
        return {"key": "ready_to_close", "label": STAGES["ready_to_close"]}
    if "in_progress" in sts or "waiting_material" in sts:
        return {"key": "in_progress", "label": STAGES["in_progress"]}
    if "scheduled" in sts or "done" in sts:
        return {"key": "scheduled", "label": STAGES["scheduled"]}
    return {"key": "to_schedule", "label": STAGES["to_schedule"]}


def allocation(conn, case_id: int, exclude_wo: int = 0) -> list:
    """各已接受報價行的『可派數量』= 已接受數量 - 未取消工單已派數量。"""
    rows = many(conn,
        "SELECT ql.id AS line_id,ql.name,ql.qty,ql.unit,ql.version_id,q.quote_no,ql.kind,ql.price_state "
        "FROM quote_lines ql JOIN quote_versions v ON v.id=ql.version_id JOIN quotes q ON q.id=v.quote_id "
        "JOIN decisions d ON d.version_id=v.id AND d.kind='accept' AND d.revoked_at IS NULL "
        "WHERE q.case_id=? AND ql.kind='item' ORDER BY q.id, ql.line_no", (case_id,))
    for r in rows:
        used = conn.execute(
            "SELECT COALESCE(SUM(wl.qty),0) s FROM work_order_lines wl JOIN work_orders w ON w.id=wl.work_order_id "
            "WHERE wl.quote_line_id=? AND w.status<>'cancelled' AND w.id<>?", (r["line_id"], exclude_wo)).fetchone()["s"]
        r["allocated"] = round(used, 2)
        r["remaining"] = math.floor((r["qty"] - used) * 100 + 1e-9) / 100  # 向下取整，絕不多派
        r["units"] = many(conn, "SELECT u.id,u.unit_type,u.location,u.brand,u.model FROM quote_line_units qu JOIN units u ON u.id=qu.unit_id WHERE qu.line_id=?", (r["line_id"],))
    return rows


def normalize_snapshot(snap: dict) -> dict:
    """舊格式快照（早期遷移產生）補齊：address 為字串、明細缺 line_no / amount。讀取時一律經過這裡。"""
    a = snap.get("address")
    if isinstance(a, str) or a is None:
        snap["address"] = {"address": a or "", "contact_name": "", "contact_phone": ""}
    for i, ln in enumerate(snap.get("lines", []), 1):
        ln.setdefault("line_no", i)
        ln.setdefault("price_state", "priced")
        ln.setdefault("state_reason", "")
        ln.setdefault("description", "")
        if "amount" not in ln:
            ln["amount"] = line_amount(ln)
    snap.setdefault("customer", {"name": ""})
    snap.setdefault("version_no", 1)
    return snap


def strip_prices(obj):
    """技師視角：遞迴移除價格相關欄位。"""
    if isinstance(obj, dict):
        return {k: strip_prices(v) for k, v in obj.items() if k not in TECH_HIDDEN}
    if isinstance(obj, list):
        return [strip_prices(x) for x in obj]
    return obj
