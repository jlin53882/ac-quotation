# -*- coding: utf-8 -*-
"""
儀表板統計路由
==============
"""
from fastapi import APIRouter, Depends

from app.database import get_db
from app.routes.auth import authenticate

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("/dashboard")
def dashboard(user: dict = Depends(authenticate)):
    conn = get_db()
    try:
        # 報價單統計
        total_quotes = conn.execute("SELECT COUNT(*) AS c FROM quotes").fetchone()["c"]
        draft = conn.execute("SELECT COUNT(*) AS c FROM quotes WHERE status='draft'").fetchone()["c"]
        sent = conn.execute("SELECT COUNT(*) AS c FROM quotes WHERE status='sent'").fetchone()["c"]
        accepted = conn.execute("SELECT COUNT(*) AS c FROM quotes WHERE status='accepted'").fetchone()["c"]
        converted = conn.execute("SELECT COUNT(*) AS c FROM quotes WHERE status='converted'").fetchone()["c"]
        rejected = conn.execute("SELECT COUNT(*) AS c FROM quotes WHERE status='rejected'").fetchone()["c"]
        expired = conn.execute("SELECT COUNT(*) AS c FROM quotes WHERE status='expired'").fetchone()["c"]

        # 金額
        total_amount = conn.execute("SELECT COALESCE(SUM(total),0) AS s FROM quotes WHERE status IN ('accepted','converted')").fetchone()["s"]
        pending_amount = conn.execute("SELECT COALESCE(SUM(total),0) AS s FROM quotes WHERE status='sent'").fetchone()["s"]

        # 客戶/產品
        total_customers = conn.execute("SELECT COUNT(*) AS c FROM customers WHERE is_deleted=0").fetchone()["c"]
        total_products = conn.execute("SELECT COUNT(*) AS c FROM products_services").fetchone()["c"]

        # 訂單
        total_orders = conn.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"]
        order_amount = conn.execute("SELECT COALESCE(SUM(total),0) AS s FROM orders WHERE status != 'cancelled'").fetchone()["s"]

        return {
            "quotes": {"total": total_quotes, "draft": draft, "sent": sent, "accepted": accepted, "converted": converted, "rejected": rejected, "expired": expired},
            "amounts": {"total": total_amount, "pending": pending_amount},
            "customers": total_customers,
            "products": total_products,
            "orders": {"total": total_orders, "amount": order_amount},
        }
    finally:
        conn.close()
