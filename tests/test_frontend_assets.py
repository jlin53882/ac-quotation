# -*- coding: utf-8 -*-
"""前端資產：入口頁、模組存在且語法正確、import 目標都在。"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "static"


def test_entry_pages():
    idx = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'name="viewport"' in idx and "/static/js/app.js" in idx and "/static/css/app.css" in idx
    assert "?v=" not in idx
    assert "/static/js/login.js" in (STATIC / "login.html").read_text(encoding="utf-8")


def test_route_modules_exist():
    app = (STATIC / "js" / "app.js").read_text(encoding="utf-8")
    mods = re.findall(r"import\('\./(pages/[\w-]+\.js)'\)", app)
    assert len(mods) >= 15
    for m in mods:
        assert (STATIC / "js" / m).exists(), m


def test_relative_imports_resolve():
    for f in (STATIC / "js").rglob("*.js"):
        for rel in re.findall(r"from '(\.{1,2}/[^']+)'", f.read_text(encoding="utf-8")):
            assert (f.parent / rel).resolve().exists(), f"{f.name} -> {rel}"


@pytest.mark.skipif(not shutil.which("node"), reason="node 不存在")
def test_js_syntax():
    for f in (STATIC / "js").rglob("*.js"):
        r = subprocess.run(["node", "--check", "--input-type=module"], input=f.read_bytes(), capture_output=True)
        assert r.returncode == 0, f"{f.name}: {r.stderr.decode(errors='ignore')[:300]}"


@pytest.mark.skipif(not shutil.which("node"), reason="node 不存在")
def test_report_photo_drag_moves_and_swaps_rows():
    import json
    module = json.dumps((STATIC / "js" / "report-photo-layout.js").as_uri())
    script = f"""import assert from 'node:assert/strict';
import {{ moveReportPhoto }} from {module};
const rows = [[1, 2], [3, 4], [5, 6, 7, 8]];
assert(moveReportPhoto(rows, 2, {{row: 0, aid: 1, after: false}}));
assert.deepEqual(rows, [[2, 1], [3, 4], [5, 6, 7, 8]]);
assert(moveReportPhoto(rows, 3, {{row: 0, aid: 1, after: true}}));
assert.deepEqual(rows, [[2, 1, 3], [4], [5, 6, 7, 8]]);
assert(moveReportPhoto(rows, 4, {{row: 0, aid: null}}));
assert.deepEqual(rows, [[2, 1, 3, 4], [5, 6, 7, 8]]);
assert(moveReportPhoto(rows, 5, {{row: 0, aid: 1}}));
assert.deepEqual(rows, [[2, 5, 3, 4], [1, 6, 7, 8]]);
assert(!moveReportPhoto(rows, 1, {{row: 0, aid: null}}));
assert(moveReportPhoto(rows, 3, {{row: null, aid: null}}));
assert.deepEqual(rows, [[2, 5, 4], [1, 6, 7, 8], [3]]);
assert(!moveReportPhoto(rows, 3, {{row: 2, aid: 3}}));
"""
    result = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_pages_served(client):
    for path in ("/", "/login.html"):
        r = client.get(path)
        assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert client.get("/static/js/app.js").status_code == 200


def _squash(t):
    return re.sub(r"\s+", "", t)


def test_mobile_shell_and_responsive_lists():
    """手機版架構守門：底部導覽容器存在；列表走 respList（桌面表格＋手機卡片），不再用「隱藏 thead + td 轉 block」；網格不一律單欄；列印不出現導覽列。"""
    idx = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="bnav"' in idx
    css = _squash((STATIC / "css" / "app.css").read_text(encoding="utf-8"))
    assert ".resp>.cards{display:grid}" in css and ".resp>table.desk{display:none}" in css
    assert "env(safe-area-inset-bottom)" in css
    assert "table.t.stack" not in css
    assert ".grid3,.grid2{grid-template-columns:1fr}" not in css
    assert "@mediaprint{#bnav,#more-ov" in css          # 列印時不顯示底部導覽
    assert "@mediascreenand(max-width:820px)" in css     # 手機版版面不套用到列印
    ui = (STATIC / "js" / "ui.js").read_text(encoding="utf-8")
    assert re.search(r"export function respList\b", ui) and re.search(r"export function phoneLink\b", ui)
    for name in ("cases", "customers", "equipment-list", "payments", "reports", "catalog", "dashboard"):
        src = (STATIC / "js" / "pages" / f"{name}.js").read_text(encoding="utf-8")
        assert "respList(" in src, name
        assert "table.t.stack" not in src, name
    exported = set(re.findall(r"export\s+(?:async\s+)?(?:function|const)\s+(\w+)", ui))
    for f in (STATIC / "js").rglob("*.js"):
        for names in re.findall(r"import\s*\{([^}]*)\}\s*from\s*['\"](?:\.\./|\./)ui\.js['\"]", f.read_text(encoding="utf-8")):
            for n in [x.strip().split(" as ")[0].strip() for x in names.split(",") if x.strip()]:
                assert n in exported, f"{f.name} imports missing {n}"


@pytest.mark.skipif(not shutil.which("node"), reason="node 不存在")
def test_parse_phone():
    """電話只在「真的是號碼」時才變 tel: 連結；LINE 通話、兩支電話寫同一欄、空白都不可撥。"""
    import json
    script = (
        "import { parsePhone } from %s;"
        "const c = ['0912-345-678','+886 (2) 2345-6789','02-23456789#123','02-23456789 ext.123','02-23456789 分機123',"
        "'LINE 通話','LINE 0987654321','02-23456789 0987654321','---','',null,'2345678 3456789','1234567 23456789','+886 912 345 678','+886912 345678','+886-912 345678'];"
        "console.log(JSON.stringify(c.map(x => parsePhone(x).href)));"
    ) % json.dumps((STATIC / "js" / "phone.js").resolve().as_uri())
    r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[:300]
    assert json.loads(r.stdout) == ["tel:0912345678", "tel:+886223456789", "tel:0223456789;ext=123", "tel:0223456789;ext=123", "tel:0223456789;ext=123",
                                    None, None, None, None, None, None, None, None, "tel:+886912345678", "tel:+886912345678", "tel:+886912345678"]


def test_ui_v3_shared_pieces():
    """UI v3：全域搜尋、側欄圖示軌、案件雙欄、下一步橫幅等共用元件存在且互相接上。"""
    root = Path(__file__).resolve().parent.parent / "static"
    rd = lambda p: (root / p).read_text(encoding="utf-8")
    css = re.sub(r"\s+", "", rd("css/app.css"))
    assert "@media(min-width:821px)and(max-width:1100px)" in css and "#side:hover" in css          # 圖示軌
    assert ".case-grid" in css and "grid-template-columns:minmax(0,1fr)340px" in css                # 案件詳情雙欄
    assert ":where(a,button,input,select,textarea,[tabindex]):focus-visible" in css                # 焦點框
    assert 'id="gbar"' in rd("index.html") and "initGlobalSearch" in rd("js/app.js")
    gs = rd("js/gsearch.js")
    assert "/api/customers?q=" in gs and "/api/cases?q=" in gs and "/api/addresses?limit=6&q=" in gs
    ui = rd("js/ui.js")
    for name in ("export function relDay", "export function progressBar", "export function nextBanner", "rowActions"):
        assert name in ui
    assert "nextBanner(" in rd("js/pages/case.js") and "?do=" in rd("js/pages/cases.js") and "doq === 'pay'" in rd("js/pages/case.js")
