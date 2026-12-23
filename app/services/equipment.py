# -*- coding: utf-8 -*-
"""空調系統的共用欄位與工單機組關聯。"""
from app.api import many


SHARED_UNIT_FIELDS = ("brand", "refrigerant", "installed_on", "warranty_until", "notes")


def system_members(conn, unit_id):
    """同一使用中的系統機組；獨立機與退役機組維持各自的資料。"""
    return many(conn,
                "SELECT peer.id, (SELECT MAX(old.retired_at) FROM units old WHERE old.replaced_by_unit_id=peer.id) AS replacement_date "
                "FROM units u JOIN systems s ON s.id=u.system_id JOIN units peer ON peer.system_id=s.id "
                "WHERE u.id=? AND u.status<>'retired' AND s.status='active' AND peer.status<>'retired' AND peer.address_id=u.address_id "
                "ORDER BY peer.id", (unit_id,))


def work_order_date(order):
    return (order["scheduled_date"] or order["created_at"] or "")[:10]


def eligible_system_ids(members, unit_id, service_date):
    """工單早於汰換時，保留當時的機組關聯，不自動帶入新機。"""
    available = {member["id"] for member in members if not service_date or not member["replacement_date"] or member["replacement_date"][:10] <= service_date}
    return available if unit_id in available else {unit_id}


def expand_system_unit_ids(conn, unit_ids, service_date):
    expanded = set(unit_ids)
    for uid in expanded.copy():
        expanded.update(eligible_system_ids(system_members(conn, uid), uid, service_date))
    return sorted(expanded)
