# -*- coding: utf-8 -*-
"""
匯出路由
========
Excel（_safe 公式防護）+ PDF（HTML→window.print）
"""
import io
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.database import get_db
from app.routes.auth import authenticate

router = APIRouter(prefix="/api/export", tags=["export"])


def _safe(val):
    """公式注入防護：= + - @ 開頭加撇號（先 strip 前導空白）。"""
    s = str(val).lstrip() if val is not None else ""
    if s and s[0] in ("=", "+", "-", "@"):
        return "'" + str(val) if val is not None else ""
    return str(val) if val is not None else ""


@router.get("/quotes/{qid}/excel")
def export_quote_excel(qid: int, user: dict = Depends(authenticate)):
    """匯出單張報價單為 Excel。"""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
    except ImportError:
        raise HTTPException(status_code=500, detail="openpyxl 未安裝")

    conn = get_db()
    try:
        q = conn.execute(
            "SELECT q.*, c.name AS customer_name FROM quotes q LEFT JOIN customers c ON q.customer_id=c.id WHERE q.id=?",
            (qid,),
        ).fetchone()
        if not q:
            raise HTTPException(status_code=404, detail="報價單不存在")
        items = conn.execute("SELECT * FROM quote_items WHERE quote_id=? ORDER BY line_no", (qid,)).fetchall()
    finally:
        conn.close()

    wb = Workbook()
    ws = wb.active
    ws.title = "報價單"

    # 標頭
    header_font = Font(bold=True, size=14)
    ws.append(["報價單", _safe(q["quote_no"])])
    ws["A1"].font = header_font
    ws.append(["客戶", _safe(q["customer_name"])])
    ws.append(["日期", _safe(q["quote_date"])])
    ws.append(["有效期限", _safe(q["expiry_date"])])
    ws.append(["專案", _safe(q["project_name"])])
    ws.append([])

    # 明細表頭
    cols = ["項次", "項目名稱", "規格", "數量", "單位", "單價", "折扣%", "小計"]
    ws.append(cols)
    for col_idx in range(1, len(cols) + 1):
        cell = ws.cell(row=ws.max_row, column=col_idx)
        cell.font = Font(bold=True)
        cell.fill = PatternFill(start_color="E8ECF0", fill_type="solid")

    # 明細資料
    for item in items:
        ws.append([
            item["line_no"],
            _safe(item["name"]),
            _safe(item["spec"]),
            item["qty"],
            _safe(item["unit"]),
            item["unit_price"],
            item["discount_pct"],
            item["subtotal"],
        ])

    ws.append([])
    ws.append(["小計", "", "", "", "", "", "", q["subtotal"]])
    ws.append(["折扣", "", "", "", "", "", "", q["discount_amount"]])
    ws.append(["未稅", "", "", "", "", "", "", q["pre_tax"]])
    ws.append(["稅金", "", "", "", "", "", "", q["tax"]])
    ws.append(["總計", "", "", "", "", "", "", q["total"]])

    # 調整欄寬
    ws.column_dimensions["A"].width = 10
    ws.column_dimensions["B"].width = 25
    ws.column_dimensions["C"].width = 20

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    filename = f"{q['quote_no']}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/quotes")
def export_quotes_list(user: dict = Depends(authenticate)):
    """匯出全部報價清單為 Excel。"""
    try:
        from openpyxl import Workbook
    except ImportError:
        raise HTTPException(status_code=500, detail="openpyxl 未安裝")

    conn = get_db()
    try:
        rows = conn.execute(
            """SELECT q.quote_no, c.name AS customer_name, q.project_name,
                      q.quote_date, q.expiry_date, q.status, q.total, q.tax
               FROM quotes q LEFT JOIN customers c ON q.customer_id=c.id
               ORDER BY q.id DESC"""
        ).fetchall()
    finally:
        conn.close()

    wb = Workbook()
    ws = wb.active
    ws.title = "報價清單"
    ws.append(["報價單號", "客戶", "專案", "日期", "有效期限", "狀態", "總計", "稅金"])
    for r in rows:
        ws.append([_safe(r["quote_no"]), _safe(r["customer_name"]), _safe(r["project_name"]),
                    _safe(r["quote_date"]), _safe(r["expiry_date"]), _safe(r["status"]),
                    r["total"], r["tax"]])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="quotes-export.xlsx"'},
    )
