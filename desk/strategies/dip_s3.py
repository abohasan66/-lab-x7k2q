"""ارتداد يوم واحد: سهم هبط اليوم بقوة، يُشترى مع افتتاح الغد ويُباع بعد يوم أو يومين."""
NAME = "ارتداد بعد هبوط يوم"
WHY = "البيع المتعجل في يوم واحد يدفع السعر أكثر من اللازم. الخاسر من باع خوفًا عند الإغلاق."
GRID = [{"down": x, "trend": t, "stop_pct": 0.03, "target_r": None, "max_hold": h}
        for x in (0.03, 0.05) for t in (False, True) for h in (1, 2)]


def signal(d, p):
    entry = d.Close / d.Close.shift(1) - 1 <= -p["down"]
    if p["trend"]:
        entry &= d.Close > d.SMA200
    return entry, entry & False
