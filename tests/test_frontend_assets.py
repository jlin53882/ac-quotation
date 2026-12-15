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


def test_pages_served(client):
    for path in ("/", "/login.html"):
        r = client.get(path)
        assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert client.get("/static/js/app.js").status_code == 200
