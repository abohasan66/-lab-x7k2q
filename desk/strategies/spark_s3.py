"""زخم يوم واحد: سهم ارتفع اليوم بسيولة وأغلق قرب أعلى سعره، يُشترى مع افتتاح الغد ويُباع بعد يوم أو يومين."""
NAME = "زخم اليوم السابق"
WHY = "الخبر يصل إلى المتداولين على مراحل، فقد يكمل السهم حركته. الخاسر من باع مبكرًا على أول ارتفاع."
GRID = [{"up": u, "vol": v, "stop_pct": 0.03, "target_r": None, "max_hold": h}
        for u in (0.02, 0.04) for v in (1.5, 3.0) for h in (1, 2)]


def signal(d, p):
    strong = d.Close >= d.High - 0.25 * (d.High - d.Low)
    entry = (d.Close / d.Close.shift(1) - 1 >= p["up"]) & (d.VOLR >= p["vol"]) & strong
    return entry, entry & False
