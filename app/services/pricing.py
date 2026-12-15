# -*- coding: utf-8 -*-
"""報價試算（純函式，無 DB）。金額一律整數「元」，四捨五入用 ROUND_HALF_UP。"""
from decimal import Decimal, ROUND_HALF_UP


def rnd(x) -> int:
    return int(Decimal(str(x)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def line_amount(line: dict):
    """單行金額；未定價（unpriced）→ None；免費/包含 → 0。"""
    st = line.get("price_state", "unpriced")
    if st in ("free", "included"):
        return 0
    if st != "priced" or line.get("unit_price") is None:
        return None
    return rnd(Decimal(str(line.get("qty", 1))) * Decimal(str(line["unit_price"])))


def totals(lines: list, tax_mode: str, tax_rate: float) -> dict:
    """回傳 {subtotal, tax, total, net, unpriced_count}。

    exclusive：未稅小計 + 稅 = 總額
    inclusive：明細金額即含稅；稅 = 總額 - 總額/(1+稅率)
    exempt：免稅
    """
    sub = 0
    unpriced = 0
    for ln in lines:
        a = line_amount(ln)
        if a is None:
            if ln.get("kind", "item") == "item":
                unpriced += 1
            continue
        sub += a
    rate = Decimal(str(tax_rate or 0))
    if tax_mode == "exclusive":
        tax = rnd(Decimal(sub) * rate)
        total = sub + tax
        net = sub
    elif tax_mode == "inclusive":
        total = sub
        net = rnd(Decimal(sub) / (Decimal(1) + rate))
        tax = total - net
    else:
        tax = 0
        total = sub
        net = sub
    return {"subtotal": sub, "tax": tax, "total": total, "net": net, "unpriced_count": unpriced}
