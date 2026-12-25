"""الاختراق: إغلاق فوق أعلى قمة في 20 يومًا بحجم مرتفع."""
NAME = "اختراق القمة"
WHY = "تجاوز قمة شهر كامل يجبر من ينتظر على الشراء بسعر أعلى. الخاسر من باع عند المقاومة."
GRID = [{"vol": v, "stop_atr": s, "target_r": None, "max_hold": 40, "mkt": m}
        for v in (1.5, 2.0) for s in (2, 3) for m in (False, True)]


def signal(d, p):
    entry = (d.Close > d.HH20) & (d.VOLR > p["vol"]) & (d.Close > d.SMA50)
    if p["mkt"]:
        entry &= d.MKT_OK.eq(True)
    return entry, d.Close < d.LL10
