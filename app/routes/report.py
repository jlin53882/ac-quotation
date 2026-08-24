# -*- coding: utf-8 -*-
"""
報表分析路由
============
"""
from fastapi import APIRouter, Depends, Query

from app.database import get_db
from app.routes.auth import authenticate

router = APIRouter(prefix="/api/report", tags=["report"])


@router.get("/summary")
def report_summary(
    from_date: str = Query("", alias="from"),
    to_date: str = Query("", alias="to"),
    status: str = "",
    user: dict = Depends(authenticate),
):
    conn = get_db()
    try:
        sql = """SELECT
            COUNT(*) AS total_quotes,
            COALESCE(SUM(total),0) AS total_amount,
            COALESCE(SUM(tax),0) AS total_tax,
            COUNT(CASE WHEN status='accepted' THEN 1 END) AS accepted_count,
            COUNT(CASE WHEN status='converted' THEN 1 END) AS converted_count,
            COUNT(CASE WHEN status='rejected' THEN 1 END) AS rejected_count
        FROM quotes WHERE 1=1"""
        params = []
        if from_date:
            sql += " AND quote_date >= ?"
            params.append(from_date)
        if to_date:
            sql += " AND quote_date <= ?"
            params.append(to_date)
        if status and status != "all":
            sql += " AND status = ?"
            params.append(status)
        summary = dict(conn.execute(sql, params).fetchone())

        # 依月份統計
        sql2 = """SELECT substr(quote_date,1,7) AS month, COUNT(*) AS cnt, COALESCE(SUM(total),0) AS amount
                  FROM quotes WHERE 1=1"""
        params2 = []
        if from_date:
            sql2 += " AND quote_date >= ?"
            params2.append(from_date)
        if to_date:
            sql2 += " AND quote_date <= ?"
            params2.append(to_date)
        sql2 += " GROUP BY month ORDER BY month"
        monthly = [dict(r) for r in conn.execute(sql2, params2).fetchall()]

        # 依客戶統計
        sql3 = """SELECT c.name AS customer_name, COUNT(*) AS cnt, COALESCE(SUM(q.total),0) AS amount
                  FROM quotes q JOIN customers c ON q.customer_id=c.id WHERE q.status IN ('accepted','converted')"""
        params3 = []
        if from_date:
            sql3 += " AND q.quote_date >= ?"
            params3.append(from_date)
        if to_date:
            sql3 += " AND q.quote_date <= ?"
            params3.append(to_date)
        sql3 += " GROUP BY c.name ORDER BY amount DESC LIMIT 10"
        by_customer = [dict(r) for r in conn.execute(sql3, params3).fetchall()]

        return {"summary": summary, "monthly": monthly, "by_customer": by_customer}
    finally:
        conn.close()
