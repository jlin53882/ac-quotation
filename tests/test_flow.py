# -*- coding: utf-8 -*-
"""主流程與核心商業規則：報價→發出→決定→工單分派→收款→結案。"""
from conftest import issued_accepted, make_quote, priced, setup_case, setup_customer


def test_totals_exclusive_and_inclusive(client):
    _, _, case = setup_case(client)
    q = make_quote(client, case, [priced("A", 1000, 3), {"name": "折讓", "kind": "adjustment", "unit_price": -500, "price_state": "priced"}])
    r = client.put(f"/api/quote-versions/{q['version_id']}", json={"tax_mode": "exclusive", "tax_rate": 0.05})
    assert r.json()["totals"] == {"subtotal": 2500, "tax": 125, "total": 2625, "net": 2500, "unpriced_count": 0}
    r = client.put(f"/api/quote-versions/{q['version_id']}", json={"tax_mode": "inclusive"})
    assert r.json()["totals"]["total"] == 2500 and r.json()["totals"]["tax"] == 119
    r = client.put(f"/api/quote-versions/{q['version_id']}", json={"tax_mode": "exempt"})
    assert r.json()["totals"]["tax"] == 0


def test_tax_rate_never_negative(client):
    """舊版 bug：-1 哨兵值被寫進資料庫。"""
    _, _, case = setup_case(client)
    q = make_quote(client, case)
    assert client.put(f"/api/quote-versions/{q['version_id']}", json={"tax_rate": -1}).status_code == 422


def test_cannot_issue_incomplete(client):
    _, _, case = setup_case(client)
    q = make_quote(client, case, [{"name": "待估價項目", "price_state": "unpriced"},
                                  {"name": "送的", "price_state": "free"}])
    r = client.post(f"/api/quote-versions/{q['version_id']}/issue")
    assert r.status_code == 422
    probs = r.json()["detail"]["problems"]
    assert any("尚未定價" in p for p in probs) and any("請填寫原因" in p for p in probs)


def test_issue_freezes_version(client):
    _, _, case = setup_case(client)
    q = make_quote(client, case)
    vid = q["version_id"]
    assert client.post(f"/api/quote-versions/{vid}/issue").status_code == 200
    # 服務層擋下
    assert client.put(f"/api/quote-versions/{vid}", json={"customer_note": "x"}).status_code == 409
    assert client.post(f"/api/quote-versions/{vid}/issue").status_code == 409
    assert client.delete(f"/api/quote-versions/{vid}").status_code == 409
    # DB trigger 為第二道防線
    import sqlite3
    import app.config as cfg
    db = sqlite3.connect(cfg.DB_PATH)
    for sql in ("UPDATE quote_versions SET tax_rate=0.5 WHERE id=%d" % vid,
                "UPDATE quote_lines SET qty=99 WHERE version_id=%d" % vid,
                "DELETE FROM quote_lines WHERE version_id=%d" % vid,
                "INSERT INTO quote_lines(version_id,line_no,name,qty,price_state) VALUES (%d,9,'x',1,'unpriced')" % vid):
        try:
            db.execute(sql)
            raise AssertionError("trigger should block: " + sql)
        except sqlite3.IntegrityError as e:
            assert "immutable" in str(e)
    db.close()


def test_new_version_and_supersede(client):
    _, _, case = setup_case(client)
    q = make_quote(client, case)
    client.post(f"/api/quote-versions/{q['version_id']}/issue")
    nv = client.post(f"/api/quotes/{q['quote_id']}/new-version").json()["version_id"]
    assert client.post(f"/api/quotes/{q['quote_id']}/new-version").status_code == 409  # 已有草稿
    client.put(f"/api/quote-versions/{nv}", json={"valid_until": "2099-01-01", "lines": [priced("新價格", 1800, 2)]})
    assert client.post(f"/api/quote-versions/{nv}/issue").status_code == 200
    detail = client.get(f"/api/cases/{case}").json()
    states = [v["state"] for v in detail["quotes"][0]["versions"]]
    assert states == ["superseded", "issued"]
    assert detail["stage"]["key"] == "awaiting"


def test_accept_receivable_and_old_version_replaced(client):
    _, _, case = setup_case(client)
    q = make_quote(client, case, [priced("A", 1000, 2)])  # v1 = 2000 + 稅 100
    client.post(f"/api/quote-versions/{q['version_id']}/issue")
    client.post(f"/api/quote-versions/{q['version_id']}/decisions", json={"kind": "accept", "channel": "LINE", "verbal": True})
    d = client.get(f"/api/cases/{case}").json()
    assert d["money"]["receivable"] == 2100 and d["stage"]["key"] == "to_schedule"
    # 已接受的版本不能改版（要開追加單）
    assert client.post(f"/api/quotes/{q['quote_id']}/new-version").status_code == 409


def test_accepted_never_expires(client):
    _, _, case = setup_case(client)
    q = make_quote(client, case)
    client.put(f"/api/quote-versions/{q['version_id']}", json={"valid_until": "2000-01-01"})
    client.post(f"/api/quote-versions/{q['version_id']}/issue")
    s = client.get(f"/api/cases/{case}").json()["quotes"][0]["versions"][0]["state"]
    assert s == "expired"
    client.post(f"/api/quote-versions/{q['version_id']}/decisions", json={"kind": "accept", "channel": "現場"})
    s = client.get(f"/api/cases/{case}").json()["quotes"][0]["versions"][0]["state"]
    assert s == "accepted"


def test_addendum_rules(client):
    _, _, case = setup_case(client)
    q = make_quote(client, case)
    # 主單未接受 → 不能開追加單
    assert client.post(f"/api/cases/{case}/quotes", json={"kind": "addendum", "reason": "x", "lines": [priced("B", 500)]}).status_code == 409
    client.post(f"/api/quote-versions/{q['version_id']}/issue")
    client.post(f"/api/quote-versions/{q['version_id']}/decisions", json={"kind": "accept", "channel": "電話"})
    assert client.post(f"/api/cases/{case}/quotes", json={"kind": "addendum", "lines": [priced("B", 500)]}).status_code == 422  # 缺原因
    a = client.post(f"/api/cases/{case}/quotes", json={"kind": "addendum", "reason": "發現管線老化", "lines": [priced("換管", 1000)]}).json()
    client.post(f"/api/quote-versions/{a['version_id']}/issue")
    client.post(f"/api/quote-versions/{a['version_id']}/decisions", json={"kind": "accept", "channel": "現場"})
    # 兩個主單不可並存
    assert client.post(f"/api/cases/{case}/quotes", json={"kind": "base", "lines": [priced("C", 1)]}).status_code == 409
    m = client.get(f"/api/cases/{case}").json()["money"]
    assert m["receivable"] == 4200 + 1050


def test_decision_revoke_blocked_by_workorder(client):
    _, _, case = setup_case(client)
    q = issued_accepted(client, case)
    d = client.get(f"/api/cases/{case}").json()["quotes"][0]["versions"][0]["decision"]
    line = client.get(f"/api/cases/{case}").json()["allocation"][0]
    assert client.post(f"/api/cases/{case}/workorders", json={"lines": [{"quote_line_id": line["line_id"], "qty": 1}]}).status_code == 201
    r = client.post(f"/api/decisions/{d['id']}/revoke", json={"reason": "客戶反悔"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "has_workorders"


def test_allocation_cannot_exceed(client):
    _, _, case = setup_case(client)
    issued_accepted(client, case, [priced("清洗", 2000, 3)])
    line = client.get(f"/api/cases/{case}").json()["allocation"][0]["line_id"]
    w1 = client.post(f"/api/cases/{case}/workorders", json={"lines": [{"quote_line_id": line, "qty": 2}]})
    assert w1.status_code == 201
    over = client.post(f"/api/cases/{case}/workorders", json={"lines": [{"quote_line_id": line, "qty": 2}]})
    assert over.status_code == 409 and over.json()["detail"]["code"] == "over_allocation"
    assert client.post(f"/api/cases/{case}/workorders", json={"lines": [{"quote_line_id": line, "qty": 1}]}).status_code == 201
    # 取消工單釋放數量
    assert client.post(f"/api/workorders/{w1.json()['id']}/cancel", json={}).status_code == 200
    assert client.get(f"/api/cases/{case}").json()["allocation"][0]["remaining"] == 2


def test_cannot_dispatch_unaccepted(client):
    _, _, case = setup_case(client)
    make_quote(client, case)
    # 沒有被接受的報價 → 沒有可派項目
    assert client.post(f"/api/cases/{case}/workorders", json={"lines": [{"quote_line_id": 1, "qty": 1}]}).status_code == 422


def test_payment_ledger_and_close(client):
    _, _, case = setup_case(client)
    issued_accepted(client, case, [priced("A", 1000, 2)])  # 2100
    assert client.post(f"/api/cases/{case}/payments", json={"kind": "deposit", "amount": 5000}).status_code == 409  # 超過
    p = client.post(f"/api/cases/{case}/payments", json={"kind": "deposit", "amount": 1000, "method": "現金"})
    assert p.status_code == 201
    assert client.get(f"/api/cases/{case}").json()["money"]["outstanding"] == 1100
    # 未收清不能直接結案
    assert client.post(f"/api/cases/{case}/close", json={}).status_code == 409
    # 作廢 = 沖銷流水，不是刪除
    assert client.post(f"/api/payments/{p.json()['id']}/void", json={"reason": "記錯"}).status_code == 201
    assert client.post(f"/api/payments/{p.json()['id']}/void", json={"reason": "again"}).status_code == 409
    m = client.get(f"/api/cases/{case}").json()["money"]
    assert m["paid"] == 0 and m["outstanding"] == 2100
    client.post(f"/api/cases/{case}/payments", json={"kind": "final", "amount": 2100})
    # 已接受的項目還沒派工 → 結案需說明原因
    assert client.post(f"/api/cases/{case}/close", json={}).status_code == 409
    assert client.post(f"/api/cases/{case}/close", json={"reason": "純收款，不需派工"}).status_code == 200
    assert client.get(f"/api/cases/{case}").json()["stage"]["key"] == "closed"
    # 結案後不能再收款
    assert client.post(f"/api/cases/{case}/payments", json={"kind": "refund", "amount": 1, "note": "x"}).status_code == 409


def test_payment_ledger_immutable_in_db(client):
    import sqlite3
    import app.config as cfg
    _, _, case = setup_case(client)
    issued_accepted(client, case)
    client.post(f"/api/cases/{case}/payments", json={"kind": "deposit", "amount": 100})
    db = sqlite3.connect(cfg.DB_PATH)
    for sql in ("UPDATE payments SET amount=1", "DELETE FROM payments"):
        try:
            db.execute(sql)
            raise AssertionError("should be blocked")
        except sqlite3.IntegrityError:
            pass


def test_workorder_flow_and_stage(client):
    _, _, case = setup_case(client)
    issued_accepted(client, case)
    line = client.get(f"/api/cases/{case}").json()["allocation"][0]["line_id"]
    w = client.post(f"/api/cases/{case}/workorders", json={"scheduled_date": "2099-01-01", "lines": [{"quote_line_id": line, "qty": 2}]}).json()["id"]
    assert client.get(f"/api/cases/{case}").json()["stage"]["key"] == "scheduled"
    for st in ("in_progress", "done"):
        assert client.post(f"/api/workorders/{w}/status", json={"status": st}).status_code == 200
    assert client.post(f"/api/workorders/{w}/status", json={"status": "scheduled"}).status_code == 409
    assert client.get(f"/api/cases/{case}").json()["stage"]["key"] == "awaiting_payment"


def test_idempotency_key(client):
    cid, aid = setup_customer(client)
    body = {"customer_id": cid, "address_id": aid, "title": "x"}
    h = {"Idempotency-Key": "abc-123"}
    a = client.post("/api/cases", json=body, headers=h)
    b = client.post("/api/cases", json=body, headers=h)
    assert a.status_code == b.status_code == 201 and a.json() == b.json()
    assert len(client.get("/api/cases").json()["items"]) == 1
    assert client.post("/api/cases", json={**body, "title": "different"}, headers=h).status_code == 409


def test_delete_rules(client):
    _, _, case = setup_case(client)
    q = make_quote(client, case)
    assert client.delete(f"/api/cases/{case}").status_code == 200  # 只有草稿 → 可刪
    _, _, case2 = setup_case(client)
    q2 = make_quote(client, case2)
    client.post(f"/api/quote-versions/{q2['version_id']}/issue")
    assert client.delete(f"/api/cases/{case2}").status_code == 409
    assert client.post(f"/api/cases/{case2}/cancel", json={"reason": "客戶不做了"}).status_code == 200
    assert client.get(f"/api/cases/{case2}").json()["stage"]["key"] == "cancelled"


def test_concurrent_allocation_never_oversubscribes(client):
    """兩個連線同時派同一項目：只能有一個成功（BEGIN IMMEDIATE + 同交易檢查）。"""
    import threading
    from conftest import login_as
    _, _, case = setup_case(client)
    issued_accepted(client, case, [priced("清洗", 2000, 1)])
    line = client.get(f"/api/cases/{case}").json()["allocation"][0]["line_id"]
    results = []

    def go():
        c = login_as(client, "admin", "admin123")
        results.append(c.post(f"/api/cases/{case}/workorders", json={"lines": [{"quote_line_id": line, "qty": 1}]}).status_code)
    ts = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(results) == [201, 409, 409, 409]
