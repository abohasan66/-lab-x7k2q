"""متابعة الاتجاه: تقاطع متوسط 20 فوق متوسط 50 الأسّيين مع حجم مرتفع."""
NAME = "متابعة الاتجاه"
WHY = "المؤسسات تبني مراكزها على أسابيع، فيستمر الاتجاه بعد بدايته. الخاسر من يبيع مبكرًا."
GRID = [{"vol": v, "stop_atr": s, "target_r": 3, "max_hold": 60, "mkt": m}
        for v in (1.0, 1.5) for s in (2, 3) for m in (False, True)]


def signal(d, p):
    up = d.EMA20 > d.EMA50
    entry = up & ~up.shift(1, fill_value=True) & d.EMA50.shift(1).notna() & (d.VOLR > p["vol"])
    if p["mkt"]:
        entry &= d.MKT_OK.eq(True)
    return entry, d.EMA20 < d.EMA50
