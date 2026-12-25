"""التراجع داخل اتجاه صاعد: RSI يومين منخفض والسهم فوق متوسط 200."""
NAME = "تراجع في اتجاه صاعد"
WHY = "جني الأرباح القصير داخل اتجاه صاعد يُمتص سريعًا. الخاسر من يخرج عند أول تراجع."
GRID = [{"rsi": r, "stop_atr": s, "target_r": None, "max_hold": 10, "mkt": m}
        for r in (5, 10) for s in (2, 3) for m in (False, True)]


def signal(d, p):
    entry = (d.Close > d.SMA200) & (d.SMA50 > d.SMA200) & (d.RSI2 < p["rsi"]) & (d.RSI2.shift(1) >= p["rsi"])
    if p["mkt"]:
        entry &= d.MKT_OK.eq(True)
    return entry, d.RSI2 > 70
