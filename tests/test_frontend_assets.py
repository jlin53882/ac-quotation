# -*- coding: utf-8 -*-
"""
測試：前端資產完整性
===================
"""
import os
import subprocess
import sys
import pytest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"

JS_FILES = [
    "js/utils.js", "js/api.js", "js/auth.js", "js/app.js", "js/modals/quote-form.js",
]
CSS_FILES = ["css/style.core.css", "css/style.quote.css", "css/modal.css"]


def test_index_has_viewport():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'name="viewport"' in html


def test_index_has_css():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for css in CSS_FILES:
        assert css in html, f"Missing CSS: {css}"


def test_index_has_all_js():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for js in JS_FILES:
        assert js in html, f"Missing JS: {js}"


def test_no_manual_version_params():
    """資源引用不得含手動 ?v=（server 自動加 mtime）。"""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    # 抽出 src= 和 href= 的資源引用
    import re
    refs = re.findall(r'(?:src|href)="(/static/[^"]+)"', html)
    for ref in refs:
        assert "?v=" not in ref, f"Manual ?v= found: {ref}"


def test_js_syntax():
    """每個 JS 語法正確。"""
    for js in JS_FILES:
        fp = STATIC / js
        r = subprocess.run(
            ["node", "--check", str(fp)],
            capture_output=True, text=True
        )
        assert r.returncode == 0, f"Syntax error in {js}: {r.stderr}"


def test_sidebar_has_status_tabs():
    """app.js 包含狀態分頁標籤。"""
    js = (STATIC / "js" / "app.js").read_text(encoding="utf-8")
    assert "draft" in js
    assert "sent" in js
    assert "accepted" in js
    assert "rejected" in js
    assert "expired" in js


def test_action_btns_include_send():
    """操作按鈕含發送/接受/拒絕/轉訂單。"""
    js = (STATIC / "js" / "app.js").read_text(encoding="utf-8")
    assert "sendQuote" in js
    assert "acceptQuote" in js
    assert "rejectQuote" in js
    assert "convertQuote" in js
    assert "copyQuote" in js


def test_quote_form_modal():
    """quote-form.js 包含表單關鍵函式。"""
    js = (STATIC / "js" / "modals" / "quote-form.js").read_text(encoding="utf-8")
    assert "showNewQuote" in js
    assert "renderQuoteForm" in js
    assert "saveDraft" in js
    assert "sendNow" in js
    assert "recalcSummary" in js
    assert "renderItems" in js


def test_modal_css_has_key_rules():
    """modal.css 包含關鍵樣式。"""
    css = (STATIC / "css" / "modal.css").read_text(encoding="utf-8")
    assert "modal-overlay" in css
    assert "q-section" in css
    assert "items-table" in css
    assert "summary-panel" in css
