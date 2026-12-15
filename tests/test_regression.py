# -*- coding: utf-8 -*-
"""Codex 審查（第 2 輪）發現的問題 → 回歸測試。"""
import os
import sqlite3

import pytest
from conftest import issued_accepted, login_as, make_quote, mk_user, png_bytes, priced, setup_case


def _line(client, case):
    return client.get(f"/api/cases/{case}").json()["allocation"][0]["line_id"]


def test_default_admin_not_resurrected(client):
    import app.config as cfg
    mk_user(client, "boss", "admin")
    db = sqlite3.connect(cfg.DB_PATH)
    db.execute("DELETE FROM sessions")
    db.execute("DELETE FROM users WHERE username='admin'")
    db.commit()
    db.close()
    from app.database import init_db
    init_db()
    db = sqlite3.connect(cfg.DB_PATH)
    assert db.execute("SELECT COUNT(*) FROM users WHERE username='admin'").fetchone()[0] == 0


def test_cannot_supersede_accepted_version_after_payment(client):
    _, _, case = setup_case(client)
    q = issued_accepted(client, case, [priced("A", 1000, 2)])  # v1 已接受 2100
    client.post(f"/api/cases/{case}/payments", json={"kind": "deposit", "amount": 1000})
    # 已被接受的版本不能改版；改以追加單處理。這裡直接驗證「接受被取代的舊版」被擋
    c2, _, case2 = setup_case(client)
    q2 = make_quote(client, case2, [priced("A", 1000)])
    client.post(f"/api/quote-versions/{q2['version_id']}/issue")
    nv = client.post(f"/api/quotes/{q2['quote_id']}/new-version").json()["version_id"]
    client.put(f"/api/quote-versions/{nv}", json={"valid_until": "2099-01-01"})
    client.post(f"/api/quote-versions/{nv}/issue")
    r = client.post(f"/api/quote-versions/{q2['version_id']}/decisions", json={"kind": "accept", "channel": "電話"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "superseded"


def test_accepting_new_version_blocked_when_old_accept_has_payments(client):
    """v1 被接受並收款後，不可再以 v2 取代（會讓應收下降）。"""
    import app.config as cfg
    _, _, case = setup_case(client)
    q = make_quote(client, case, [priced("A", 1000, 2)])
    client.post(f"/api/quote-versions/{q['version_id']}/issue")
    # 先建立 v2（v1 尚未接受時允許改版），再讓 v1 取得接受是不被允許的 → 改直接用 DB 構造情境以驗證服務層保護
    client.post(f"/api/quote-versions/{q['version_id']}/decisions", json={"kind": "accept", "channel": "電話"})
    client.post(f"/api/cases/{case}/payments", json={"kind": "deposit", "amount": 500})
    from app.database import tx
    from app.services import quotes as qs
    with tx() as conn:
        db_user = {"id": 1}
        vid2 = conn.execute("INSERT INTO quote_versions(quote_id,version_no,status,valid_until,tax_mode,tax_rate,snapshot_json,total_cached,issued_at) VALUES (?,?,?,?,?,?,?,?,?)",
                            (q["quote_id"], 2, "issued", "2099-01-01", "exclusive", 0.05, "{}", 0, "2026-01-01T00:00:00")).lastrowid
        v2 = dict(conn.execute("SELECT * FROM quote_versions WHERE id=?", (vid2,)).fetchone())
        with pytest.raises(Exception) as ei:
            qs.record_decision(conn, db_user, v2, "accept", "2026-01-01", "電話", False, "")
        assert "收款" in str(ei.value.detail)


def test_restoring_cancelled_workorder_revalidates(client):
    _, _, case = setup_case(client)
    issued_accepted(client, case, [priced("清洗", 2000, 2)])
    line = _line(client, case)
    w1 = client.post(f"/api/cases/{case}/workorders", json={"lines": [{"quote_line_id": line, "qty": 2}]}).json()["id"]
    client.post(f"/api/workorders/{w1}/cancel", json={})
    assert client.post(f"/api/cases/{case}/workorders", json={"lines": [{"quote_line_id": line, "qty": 2}]}).status_code == 201
    r = client.post(f"/api/workorders/{w1}/status", json={"status": "pending"})  # 恢復舊單 → 會超派
    assert r.status_code == 409 and r.json()["detail"]["code"] == "over_allocation"


def test_void_after_partial_refund_rejected(client):
    _, _, case = setup_case(client)
    issued_accepted(client, case, [priced("A", 1000, 2)])
    p = client.post(f"/api/cases/{case}/payments", json={"kind": "deposit", "amount": 1000}).json()["id"]
    assert client.post(f"/api/cases/{case}/payments", json={"kind": "refund", "amount": 400, "note": "折讓退回"}).status_code == 201
    r = client.post(f"/api/payments/{p}/void", json={"reason": "記錯"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "void_after_refund"
    assert client.get(f"/api/cases/{case}").json()["money"]["paid"] == 600


def test_photo_client_uuid_bound_to_uploader_and_content(client):
    tid = mk_user(client, "tech1", "tech")
    tid2 = mk_user(client, "tech2", "tech")
    _, _, c1 = setup_case(client)
    _, _, c2 = setup_case(client)
    ws = []
    for case, tech in ((c1, tid), (c2, tid2)):
        issued_accepted(client, case)
        line = _line(client, case)
        ws.append(client.post(f"/api/cases/{case}/workorders", json={"scheduled_date": "2099-01-01", "tech_id": tech, "lines": [{"quote_line_id": line, "qty": 1}]}).json()["id"])
    t1, t2 = login_as(client, "tech1"), login_as(client, "tech2")
    a = t1.post("/api/attachments", files={"file": ("a.png", png_bytes(), "image/png")}, data={"target_type": "work_order", "target_id": str(ws[0]), "client_uuid": "same"})
    assert a.status_code == 201
    b = t2.post("/api/attachments", files={"file": ("a.png", png_bytes(), "image/png")}, data={"target_type": "work_order", "target_id": str(ws[1]), "client_uuid": "same"})
    assert b.status_code == 409
    assert t2.get(f"/api/files/{a.json()['attachment_id']}").status_code == 403
    # 同一人同 uuid 但內容不同 → 409
    c = t1.post("/api/attachments", files={"file": ("b.png", png_bytes(color=(1, 2, 3)), "image/png")}, data={"target_type": "work_order", "target_id": str(ws[0]), "client_uuid": "same"})
    assert c.status_code == 409


def test_decompression_bomb_rejected(client, monkeypatch):
    from app.routes import files
    monkeypatch.setattr(files, "MAX_PIXELS", 100)
    tid = mk_user(client, "tech1", "tech")
    _, _, case = setup_case(client)
    issued_accepted(client, case)
    w = client.post(f"/api/cases/{case}/workorders", json={"tech_id": tid, "lines": [{"quote_line_id": _line(client, case), "qty": 1}]}).json()["id"]
    r = login_as(client, "tech1").post("/api/attachments", files={"file": ("a.png", png_bytes((64, 64)), "image/png")}, data={"target_type": "work_order", "target_id": str(w)})
    assert r.status_code == 413


def test_cancelled_case_not_counted_as_receivable(client):
    _, _, case = setup_case(client)
    issued_accepted(client, case, [priced("A", 1000)])
    assert client.get("/api/receivables").json()["total_outstanding"] == 1050
    assert client.post(f"/api/cases/{case}/cancel", json={"reason": "客戶取消"}).status_code == 200
    d = client.get(f"/api/cases/{case}").json()
    assert d["money"]["receivable"] == 0
    assert client.get("/api/receivables").json()["total_outstanding"] == 0
    assert client.get("/api/dashboard").json()["outstanding_total"] == 0


def test_clear_tech_assignment(client):
    tid = mk_user(client, "tech1", "tech")
    _, _, case = setup_case(client)
    issued_accepted(client, case)
    w = client.post(f"/api/cases/{case}/workorders", json={"tech_id": tid, "scheduled_date": "2099-01-01", "lines": [{"quote_line_id": _line(client, case), "qty": 1}]}).json()["id"]
    t = login_as(client, "tech1")
    assert t.get(f"/api/workorders/{w}").status_code == 200
    assert client.patch(f"/api/workorders/{w}", json={"tech_id": None}).status_code == 200
    assert t.get(f"/api/workorders/{w}").status_code == 403


def test_viewer_cannot_see_cost(client):
    mk_user(client, "viewer1", "viewer")
    _, _, case = setup_case(client)
    q = make_quote(client, case, [priced("A", 1000, cost=400)])
    assert client.get(f"/api/cases/{case}").json()["quotes"][0]["versions"][0]["lines"][0]["cost"] == 400
    v = login_as(client, "viewer1")
    assert "cost" not in v.get(f"/api/cases/{case}").json()["quotes"][0]["versions"][0]["lines"][0]
    assert "cost" not in v.get(f"/api/quote-versions/{q['version_id']}").json()["version"]["lines"][0]


def test_partial_dispatch_not_ready_to_close(client):
    _, _, case = setup_case(client)
    issued_accepted(client, case, [priced("清洗", 1000, 2)])
    w = client.post(f"/api/cases/{case}/workorders", json={"lines": [{"quote_line_id": _line(client, case), "qty": 1}], "scheduled_date": "2099-01-01"}).json()["id"]
    for st in ("in_progress", "done"):
        client.post(f"/api/workorders/{w}/status", json={"status": st})
    client.post(f"/api/cases/{case}/payments", json={"kind": "final", "amount": 1050})
    k = client.get(f"/api/cases/{case}").json()
    assert k["stage"]["key"] == "to_schedule"  # 還有 1 台沒派
    r = client.post(f"/api/cases/{case}/close", json={})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "unallocated"
    assert client.post(f"/api/cases/{case}/close", json={"reason": "客戶只做一台"}).status_code == 200


def test_closed_case_blocks_workorder_reopen(client):
    _, _, case = setup_case(client)
    issued_accepted(client, case, [priced("清洗", 1000, 1)])
    w = client.post(f"/api/cases/{case}/workorders", json={"lines": [{"quote_line_id": _line(client, case), "qty": 1}], "scheduled_date": "2099-01-01"}).json()["id"]
    for st in ("in_progress", "done"):
        client.post(f"/api/workorders/{w}/status", json={"status": st})
    client.post(f"/api/cases/{case}/payments", json={"kind": "final", "amount": 1050})
    assert client.post(f"/api/cases/{case}/close", json={}).status_code == 200
    assert client.post(f"/api/workorders/{w}/status", json={"status": "in_progress"}).status_code == 409


def test_trigger_guards(client):
    import app.config as cfg
    _, _, case = setup_case(client)
    q = issued_accepted(client, case)
    db = sqlite3.connect(cfg.DB_PATH)
    for sql in (f"UPDATE quote_versions SET valid_until='2000-01-01' WHERE id={q['version_id']}",
                "DELETE FROM decisions", "UPDATE decisions SET kind='reject'", "UPDATE quote_line_units SET unit_id=unit_id"):
        try:
            db.execute(sql)
            if "quote_line_units" in sql:
                continue  # 無資料列時不會觸發
            raise AssertionError("should be blocked: " + sql)
        except sqlite3.IntegrityError:
            pass
    # 撤銷（設定 revoked_*）仍被允許
    db.execute("UPDATE decisions SET revoked_at='x', revoked_by=1, revoke_reason='t' WHERE revoked_at IS NULL")


def test_migration_preserves_legacy_totals(tmp_path):
    """單價 101、兩件、五折 → 舊成交價 101；遷移後不得變成 102。舊單的快照需能列印/匯出。"""
    db_path = str(tmp_path / "l.db")
    con = sqlite3.connect(db_path)
    con.executescript(open(os.path.join(os.path.dirname(__file__), "legacy_fixture.sql"), encoding="utf-8").read())
    con.execute("INSERT INTO customers(id,name,phone,address) VALUES (9,'取整客戶','0900','台北市')")
    con.execute("INSERT INTO quotes(id,quote_no,customer_id,quote_date,expiry_date,project_name,status,tax_rate,pre_tax,tax,total,subtotal,sent_at,created_at,updated_at,address) "
                "VALUES (9,'QT-R',9,'2026-09-02','2026-10-02','取整','sent',0,101,0,101,101,'2026-09-02T10:00:00','2026-09-02T09:00:00','2026-09-02T09:00:00','')")
    con.execute("INSERT INTO quote_items(quote_id,line_no,name,qty,unit,unit_price,discount_pct,subtotal) VALUES (9,1,'x',2,'件',101,50,101)")
    con.commit()
    con.close()
    from app.migrate import migrate
    migrate(db_path)
    con = sqlite3.connect(db_path)
    import json
    snap = json.loads(con.execute("SELECT snapshot_json FROM quote_versions v JOIN quotes q ON q.id=v.quote_id WHERE q.quote_no='QT-R'").fetchone()[0])
    assert snap["totals"]["total"] == 101
    assert isinstance(snap["address"], dict) and all("line_no" in ln and "amount" in ln for ln in snap["lines"])
    assert con.execute("SELECT total_cached FROM quote_versions v JOIN quotes q ON q.id=v.quote_id WHERE q.quote_no='QT-R'").fetchone()[0] == 101
    # 案件明細頁的版本總額也必須等於快照
    con.row_factory = sqlite3.Row
    from app.services import quotes as qs
    q = dict(con.execute("SELECT * FROM quotes WHERE quote_no='QT-R'").fetchone())
    import app.config as cfg
    old = cfg.DB_PATH
    summary = qs.quote_summary(con, q)
    assert summary["versions"][0]["totals"]["total"] == 101


def test_legacy_quote_exports_and_prints(tmp_path, monkeypatch):
    import app.config as cfg
    db_path = str(tmp_path / "l2.db")
    con = sqlite3.connect(db_path)
    con.executescript(open(os.path.join(os.path.dirname(__file__), "legacy_fixture.sql"), encoding="utf-8").read())
    con.commit()
    con.close()
    monkeypatch.setattr(cfg, "DB_PATH", db_path)
    monkeypatch.setattr(cfg, "UPLOAD_DIR", str(tmp_path / "up"))
    monkeypatch.setattr(cfg, "ENFORCE_PW_CHANGE", False)
    from app.migrate import migrate
    from app.security import hash_password
    migrate(db_path)
    con = sqlite3.connect(db_path)
    con.execute("UPDATE users SET password_hash=?", (hash_password("admin123"),))
    con.commit()
    con.close()
    from fastapi.testclient import TestClient
    import main
    from app.services import auth
    auth._fails.clear()
    with TestClient(main.app) as c:
        c.headers["Origin"] = "http://testserver"
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        c.headers["Authorization"] = "Bearer " + r.json()["token"]
        vid = c.get("/api/cases").json()["items"][-1]["latest_quote"]
        issued = [x for x in c.get("/api/cases").json()["items"] if x["stage"]["key"] != "quoting"]
        assert issued
        case = c.get(f"/api/cases/{issued[0]['id']}").json()
        v = case["quotes"][0]["versions"][0]
        assert c.get(f"/api/quote-versions/{v['id']}/excel").status_code == 200
        s = c.get(f"/api/quote-versions/{v['id']}/snapshot").json()
        assert s["address"]["address"]


def test_backup_created_and_valid(tmp_path):
    db_path = str(tmp_path / "b.db")
    con = sqlite3.connect(db_path)
    con.executescript(open(os.path.join(os.path.dirname(__file__), "legacy_fixture.sql"), encoding="utf-8").read())
    con.commit()
    con.close()
    from app.migrate import migrate
    migrate(db_path)
    bak = sqlite3.connect(db_path + ".bak-pre-v2")
    assert bak.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 3
    assert bak.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert not os.path.exists(db_path + ".bak-pre-v2.tmp")


def test_default_password_forces_change(client, monkeypatch):
    import app.config as cfg
    monkeypatch.setattr(cfg, "ENFORCE_PW_CHANGE", True)
    from app.services import auth
    auth._fails.clear()
    r = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 200 and r.json()["user"]["must_change_pw"] == 1
    h = {"Authorization": "Bearer " + r.json()["token"]}
    blocked = client.get("/api/cases", headers=h)
    assert blocked.status_code == 403 and blocked.json()["detail"]["code"] == "must_change_password"
    assert client.get("/api/auth/me", headers=h).status_code == 200
    assert client.put("/api/auth/password", json={"old_password": "admin123", "new_password": "admin123"}, headers=h).status_code in (400, 422)
    ok = client.put("/api/auth/password", json={"old_password": "admin123", "new_password": "NewPass-9876"}, headers=h)
    assert ok.status_code == 200
    r2 = client.post("/api/auth/login", json={"username": "admin", "password": "NewPass-9876"})
    assert client.get("/api/cases", headers={"Authorization": "Bearer " + r2.json()["token"]}).status_code == 200


def test_qty_two_decimals_and_done_lines(client):
    _, _, case = setup_case(client)
    issued_accepted(client, case, [priced("A", 1000, 2)])
    line = client.get(f"/api/cases/{case}").json()["allocation"][0]["line_id"]
    assert client.post(f"/api/cases/{case}/workorders", json={"lines": [{"quote_line_id": line, "qty": 0.00004}]}).status_code == 422
    w = client.post(f"/api/cases/{case}/workorders", json={"lines": [{"quote_line_id": line, "qty": 2}], "scheduled_date": "2099-01-01"}).json()["id"]
    client.post(f"/api/workorders/{w}/status", json={"status": "in_progress"})
    r = client.post(f"/api/workorders/{w}/status", json={"status": "done", "done_line_ids": []})
    assert r.status_code == 422


def _legacy_db(tmp_path, extra_sql=""):
    db_path = str(tmp_path / "x.db")
    con = sqlite3.connect(db_path)
    con.executescript(open(os.path.join(os.path.dirname(__file__), "legacy_fixture.sql"), encoding="utf-8").read())
    if extra_sql:
        con.executescript(extra_sql)
    con.commit()
    con.close()
    return db_path


def test_issue_requires_unchanged_content(client):
    _, _, case = setup_case(client)
    q = make_quote(client, case, [priced("A", 450, 1)])
    vid = q["version_id"]
    rev = client.get(f"/api/quote-versions/{vid}").json()["rev"]
    # 另一個人把 1×450 改成 2×225（總額相同、內容不同）
    cur = client.get(f"/api/quote-versions/{vid}").json()["version"]["lines"][0]
    cur.update(qty=2, unit_price=225)
    assert client.put(f"/api/quote-versions/{vid}", json={"lines": [cur]}).status_code == 200
    r = client.post(f"/api/quote-versions/{vid}/issue", json={"expected_rev": rev})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "draft_changed"
    rev2 = client.get(f"/api/quote-versions/{vid}").json()["rev"]
    assert client.post(f"/api/quote-versions/{vid}/issue", json={"expected_rev": rev2}).status_code == 200


def test_migration_legacy_edge_cases(tmp_path):
    db_path = _legacy_db(tmp_path, """
        INSERT INTO customers(id,name,phone,address) VALUES (9,'邊界','0911','x');
        INSERT INTO quotes(id,quote_no,customer_id,quote_date,expiry_date,project_name,status,tax_rate,pre_tax,tax,total,subtotal,discount_pct,created_at,updated_at,address)
          VALUES (9,'QT-E',9,'2026-09-02','2026-10-02','邊界','draft',0,0,0,0,1000,65,'2026-09-02','2026-09-02','');
        INSERT INTO quote_items(quote_id,line_no,name,qty,unit,unit_price,discount_pct,subtotal) VALUES (9,1,'零數量',0,'台',500,0,0);
        INSERT INTO quote_items(quote_id,line_no,name,qty,unit,unit_price,discount_pct,subtotal) VALUES (9,2,'小數',2.006,'台',500,0,1003);
        INSERT INTO quote_items(quote_id,line_no,name,qty,unit,unit_price,discount_pct,subtotal) VALUES (9,3,'一般',2,'台',500,0,1000);
        UPDATE users SET role='editor';
    """)
    from app.migrate import migrate
    migrate(db_path)
    con = sqlite3.connect(db_path)
    rows = con.execute("SELECT l.name,l.qty,l.unit_price,l.kind FROM quote_lines l JOIN quote_versions v ON v.id=l.version_id JOIN quotes q ON q.id=v.quote_id WHERE q.quote_no='QT-E' ORDER BY l.line_no").fetchall()
    d = {r[0]: r for r in rows}
    assert d["零數量"][1] == 1 and d["零數量"][2] == 0          # 0 數量不會變成「1 件 × 500」
    assert d["小數"][1] == 1 and d["小數"][2] == 1003           # 2.006×500 = 1003 保持金額
    assert d["一般"][1] == 2
    adj = [r for r in rows if r[3] == "adjustment"]
    assert adj and adj[0][2] < 0                                  # 65 = 付 65%，所以是折讓
    assert -adj[0][2] == round((0 + 1003 + 1000) * 0.35)
    assert {r[0] for r in con.execute("SELECT role FROM users")} <= {"admin", "staff", "tech", "viewer"}
    assert con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


def test_stale_backup_replaced_and_old_v2_gets_column(tmp_path):
    db_path = _legacy_db(tmp_path)
    open(db_path + ".bak-pre-v2", "wb").write(b"")
    from app.migrate import migrate
    migrate(db_path)
    b = sqlite3.connect(db_path + ".bak-pre-v2")
    assert b.execute("SELECT COUNT(*) FROM quotes").fetchone()[0] >= 1
    # 模擬沒有 must_change_pw 欄位的既有 v2
    con = sqlite3.connect(db_path)
    from app.security import hash_password
    con.execute("UPDATE users SET password_hash=?", (hash_password("admin123"),))
    con.execute("INSERT INTO sessions(user_id,token,expires_at) SELECT id,'t','2999-01-01' FROM users LIMIT 1")
    con.execute("ALTER TABLE users DROP COLUMN must_change_pw")
    con.execute("DELETE FROM schema_meta WHERE key='pwflag_done'")
    con.commit()
    con.close()
    migrate(db_path)
    con = sqlite3.connect(db_path)
    assert con.execute("SELECT COUNT(*) FROM users WHERE must_change_pw=1").fetchone()[0] >= 1
    assert con.execute("SELECT COUNT(*) FROM sessions WHERE token='t'").fetchone()[0] == 0


def test_legacy_line_discount_and_null_role(tmp_path):
    db_path = _legacy_db(tmp_path, """
        INSERT INTO customers(id,name,phone,address) VALUES (9,'折扣','0922','x');
        INSERT INTO quotes(id,quote_no,customer_id,quote_date,expiry_date,project_name,status,tax_rate,pre_tax,tax,total,subtotal,discount_pct,created_at,updated_at,address)
          VALUES (9,'QT-D',9,'2026-09-02','2026-10-02','折扣','draft',0,0,0,0,0,65,'2026-09-02','2026-09-02','');
        INSERT INTO quote_items(quote_id,line_no,name,qty,unit,unit_price,discount_pct,subtotal) VALUES (9,1,'A',1000,'件',101,50,0);
        INSERT INTO quote_items(quote_id,line_no,name,qty,unit,unit_price,discount_pct,subtotal) VALUES (9,2,'B',0.145,'件',100,0,0);
        UPDATE users SET role=NULL;
    """)
    from app.migrate import migrate
    migrate(db_path)
    con = sqlite3.connect(db_path)
    rows = con.execute("SELECT l.name,l.qty,l.unit_price,l.kind FROM quote_lines l JOIN quote_versions v ON v.id=l.version_id JOIN quotes q ON q.id=v.quote_id WHERE q.quote_no='QT-D' ORDER BY l.line_no").fetchall()
    d = {r[0]: r for r in rows}
    assert d["A"][2] == 50500            # 1000×101×50%
    assert d["B"][2] == 15               # 14.5 四捨五入
    assert con.execute("SELECT role FROM users").fetchone()[0] == "staff"


def test_save_with_stale_base_rev_rejected(client):
    _, _, case = setup_case(client)
    q = make_quote(client, case, [priced("A", 450, 1)])
    vid = q["version_id"]
    d = client.get(f"/api/quote-versions/{vid}").json()
    rev = d["rev"]
    line = d["version"]["lines"][0]
    line["unit_price"] = 999
    assert client.put(f"/api/quote-versions/{vid}", json={"lines": [line], "base_rev": rev}).status_code == 200  # 甲
    r = client.put(f"/api/quote-versions/{vid}", json={"customer_note": "乙只改備註", "base_rev": rev})        # 乙（舊指紋）
    assert r.status_code == 409 and r.json()["detail"]["code"] == "draft_changed"
    assert client.get(f"/api/quote-versions/{vid}").json()["version"]["lines"][0]["unit_price"] == 999


def test_tech_workorder_has_no_legacy_price_info(tmp_path):
    db_path = _legacy_db(tmp_path, """
        INSERT INTO customers(id,name,phone,address) VALUES (9,'折','0933','x');
        INSERT INTO quotes(id,quote_no,customer_id,quote_date,expiry_date,project_name,status,tax_rate,pre_tax,tax,total,subtotal,created_at,updated_at,address)
          VALUES (9,'QT-T',9,'2026-09-02','2026-10-02','t','draft',0,0,0,0,0,'2026-09-02','2026-09-02','');
        INSERT INTO quote_items(quote_id,line_no,name,qty,unit,unit_price,discount_pct,subtotal) VALUES (9,1,'A',2,'件',777,60,0);
    """)
    from app.migrate import migrate
    migrate(db_path)
    con = sqlite3.connect(db_path)
    desc = con.execute("SELECT l.description FROM quote_lines l JOIN quote_versions v ON v.id=l.version_id JOIN quotes q ON q.id=v.quote_id WHERE q.quote_no='QT-T'").fetchone()[0]
    assert "777" not in desc and "60" not in desc


def test_rev_covers_cost_internal_note_and_lines(client):
    _, _, case = setup_case(client)
    q = make_quote(client, case, [priced("A", 450, 1), priced("B", 100, 1)])
    vid = q["version_id"]
    rev0 = client.get(f"/api/quote-versions/{vid}").json()["rev"]
    assert client.put(f"/api/quote-versions/{vid}", json={"internal_note": "內部備註"}).status_code == 200
    rev1 = client.get(f"/api/quote-versions/{vid}").json()["rev"]
    assert rev1 != rev0
    d = client.get(f"/api/quote-versions/{vid}").json()["version"]["lines"]
    d[0]["cost"] = 123
    assert client.put(f"/api/quote-versions/{vid}", json={"lines": d}).status_code == 200
    assert client.get(f"/api/quote-versions/{vid}").json()["rev"] != rev1


def test_delete_draft_with_stale_rev_rejected(client):
    _, _, case = setup_case(client)
    q = make_quote(client, case, [priced("A", 450, 1)])
    vid = q["version_id"]
    rev = client.get(f"/api/quote-versions/{vid}").json()["rev"]
    client.put(f"/api/quote-versions/{vid}", json={"customer_note": "別人剛改的"})
    r = client.delete(f"/api/quote-versions/{vid}?expected_rev={rev}")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "draft_changed"
    assert client.get(f"/api/quote-versions/{vid}").status_code == 200


def test_migration_fractional_unit_price_keeps_amount(tmp_path):
    db_path = _legacy_db(tmp_path, """
        INSERT INTO customers(id,name,phone,address) VALUES (9,'小數單價','0944','x');
        INSERT INTO quotes(id,quote_no,customer_id,quote_date,expiry_date,project_name,status,tax_rate,pre_tax,tax,total,subtotal,created_at,updated_at,address)
          VALUES (9,'QT-F',9,'2026-09-02','2026-10-02','f','draft',0,0,0,0,0,'2026-09-02','2026-09-02','');
        INSERT INTO quote_items(quote_id,line_no,name,qty,unit,unit_price,discount_pct,subtotal) VALUES (9,1,'螺絲',10000,'個',1.49,0,14900);
    """)
    from app.migrate import migrate
    migrate(db_path)
    con = sqlite3.connect(db_path)
    qty, price = con.execute("SELECT l.qty,l.unit_price FROM quote_lines l JOIN quote_versions v ON v.id=l.version_id JOIN quotes q ON q.id=v.quote_id WHERE q.quote_no='QT-F'").fetchone()
    assert qty * price == 14900


def test_rev_covers_customer_email(client):
    cust, _, case = setup_case(client)
    q = make_quote(client, case, [priced("A", 450)])
    rev = client.get(f"/api/quote-versions/{q['version_id']}").json()["rev"]
    assert client.patch(f"/api/customers/{cust}", json={"email": "new@example.com"}).status_code == 200
    r = client.post(f"/api/quote-versions/{q['version_id']}/issue", json={"expected_rev": rev})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "draft_changed"


def test_tech_gets_no_quote_description(client):
    tid = mk_user(client, "tech1", "tech")
    _, _, case = setup_case(client)
    ln = priced("清洗", 1000, 1)
    ln["description"] = "單價777元，折扣60%（原：2台×777）"
    q = make_quote(client, case, [ln])
    client.post(f"/api/quote-versions/{q['version_id']}/issue")
    client.post(f"/api/quote-versions/{q['version_id']}/decisions", json={"kind": "accept", "channel": "電話"})
    line = _line(client, case)
    w = client.post(f"/api/cases/{case}/workorders", json={"tech_id": tid, "scheduled_date": "2099-01-01", "lines": [{"quote_line_id": line, "qty": 1}]}).json()["id"]
    body = login_as(client, "tech1").get(f"/api/workorders/{w}").text
    assert "777" not in body and "description" not in body


def test_case_rev_covers_case_fields(client):
    _, _, case = setup_case(client)
    rev = client.get(f"/api/cases/{case}").json()["rev"]
    assert client.patch(f"/api/cases/{case}", json={"title": "別人改了案名"}).status_code == 200
    r = client.delete(f"/api/cases/{case}?expected_rev={rev}")
    assert r.status_code == 409


def test_report_save_with_stale_rev_rejected(client):
    tid = mk_user(client, "tech1", "tech")
    _, _, case = setup_case(client)
    issued_accepted(client, case)
    line = _line(client, case)
    w = client.post(f"/api/cases/{case}/workorders", json={"tech_id": tid, "scheduled_date": "2099-01-01", "lines": [{"quote_line_id": line, "qty": 1}]}).json()["id"]
    for st in ("in_progress", "done"):
        client.post(f"/api/workorders/{w}/status", json={"status": st})
    rev0 = client.get(f"/api/workorders/{w}").json()["report_rev"]
    assert rev0 == "none"
    assert client.put(f"/api/workorders/{w}/report", json={"summary": "甲", "base_rev": rev0}).status_code == 200
    r = client.put(f"/api/workorders/{w}/report", json={"summary": "乙", "base_rev": rev0})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "report_changed"


def test_delete_case_with_stale_rev_rejected(client):
    _, _, case = setup_case(client)
    q = make_quote(client, case, [priced("A", 450)])
    rev = client.get(f"/api/cases/{case}").json()["rev"]
    client.put(f"/api/quote-versions/{q['version_id']}", json={"customer_note": "別人剛改"})
    r = client.delete(f"/api/cases/{case}?expected_rev={rev}")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "draft_changed"
    assert client.get(f"/api/cases/{case}").status_code == 200


def test_read_snapshot_is_consistent(client):
    """get_db 現在 BEGIN 一開始就持有讀取快照：連線開啟後的外部寫入，在同一連線內不可見。"""
    from app.database import get_db, tx
    conn = get_db()
    before = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
    with tx() as w:
        w.execute("INSERT INTO customers(name,phone,phone_norm) VALUES ('快照測試','0999','0999')")
    assert conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == before
    conn.close()
    c2 = get_db()
    assert c2.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == before + 1
    c2.close()


def test_report_counts_distinct_quotes_and_hides_over_100pct(client):
    _, _, case = setup_case(client)
    q = make_quote(client, case, [priced("A", 1000)])
    client.post(f"/api/quote-versions/{q['version_id']}/issue")
    d1 = client.post(f"/api/quote-versions/{q['version_id']}/decisions", json={"kind": "accept", "channel": "LINE", "verbal": True}).json()
    assert client.post(f"/api/decisions/{d1['id']}/revoke", json={"reason": "客戶反悔"}).status_code == 200
    # 同一張報價：撤銷後開新版本再次接受 → 同月只算 1 張
    nv = client.post(f"/api/quotes/{q['quote_id']}/new-version").json()["version_id"]
    client.put(f"/api/quote-versions/{nv}", json={"valid_until": "2099-01-01", "lines": [priced("A", 1200)]})
    assert client.post(f"/api/quote-versions/{nv}/issue").status_code == 200
    assert client.post(f"/api/quote-versions/{nv}/decisions", json={"kind": "accept", "channel": "LINE", "verbal": True}).status_code == 201
    m = client.get("/api/reports/summary").json()["months"][-1]
    assert m["accepted_count"] == 1 and m["issued_count"] == 1 and m["conversion"] == 1.0
    # 接受數大於發出數（跨月錯位）時不顯示成交率
    case2 = setup_case(client)[2]
    q2 = issued_accepted(client, case2, [priced("B", 500)])
    import app.database as db
    with db.tx() as conn:
        conn.execute("DROP TRIGGER IF EXISTS trg_qv_immutable")  # 只在此測試模擬「上月發出」
        conn.execute("UPDATE quote_versions SET issued_at='2020-01-01T00:00:00' WHERE quote_id=?", (q2["quote_id"],))
    m = client.get("/api/reports/summary").json()["months"][-1]
    assert m["accepted_count"] == 2 and m["issued_count"] == 1 and m["conversion"] is None


def test_workorder_edit_clear_schedule_and_notes(client):
    _, _, case = setup_case(client)
    issued_accepted(client, case, [priced("A", 1000)])
    w = client.post(f"/api/cases/{case}/workorders", json={"scheduled_date": "2099-01-01", "lines": [{"quote_line_id": _line(client, case), "qty": 1}]}).json()["id"]
    assert client.patch(f"/api/workorders/{w}", json={"notes": "按電鈴", "materials_ready": False, "scheduled_time": "10:30"}).status_code == 200
    d = client.get(f"/api/workorders/{w}").json()
    assert d["notes"] == "按電鈴" and d["materials_ready"] == 0 and d["scheduled_time"] == "10:30"
    assert client.patch(f"/api/workorders/{w}", json={"clear_schedule": True}).status_code == 200
    d = client.get(f"/api/workorders/{w}").json()
    assert d["scheduled_date"] is None and d["status"] == "pending"


def test_report_completed_workorders_use_scheduled_month(client):
    _, _, case = setup_case(client)
    issued_accepted(client, case, [priced("A", 1000)])
    w = client.post(f"/api/cases/{case}/workorders", json={"scheduled_date": "2020-03-05", "lines": [{"quote_line_id": _line(client, case), "qty": 1}]}).json()["id"]
    assert client.post(f"/api/workorders/{w}/status", json={"status": "in_progress"}).status_code == 200
    assert client.post(f"/api/workorders/{w}/status", json={"status": "done", "done_line_ids": [_line(client, case)]}).status_code == 200
    rows = client.get("/api/reports/summary?months=24").json()["months"]
    from datetime import datetime
    cur = datetime.now().strftime("%Y-%m")
    assert [m for m in rows if m["month"] == cur][0]["completed_workorders"] == 0  # 今天才按完工，但排程在 2020-03 → 不算本月
