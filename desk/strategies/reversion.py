"""الارتداد من التشبع البيعي: RSI تحت 30 ثم الخروج عند المتوسط."""
NAME = "الارتداد من التشبع"
WHY = "البيع المذعور يدفع السعر تحت قيمته أيامًا. الخاسر من يبيع مضطرًا في القاع."
GRID = [{"rsi": r, "stop_atr": s, "target_r": None, "max_hold": 20, "mkt": m}
        for r in (25, 30) for s in (2, 3) for m in (False, True)]


def signal(d, p):
    entry = (d.RSI14 < p["rsi"]) & (d.RSI14.shift(1) >= p["rsi"])
    if p["mkt"]:
        entry &= d.MKT_OK.eq(True)
    return entry, d.Close > d.SMA20
