"""فجوة هابطة مستعادة: سهم افتتح منخفضًا ثم صعد وأغلق قرب أعلى يومه، يُشترى مع افتتاح الغد."""
NAME = "فجوة هابطة مستعادة"
WHY = "من باع عند الافتتاح خوفًا من خبر الليل أو العطلة دفع السعر أكثر من اللازم. هو الخاسر، ويستمر لأن السوق يغلق والأخبار لا تتوقف."
GRID = [{"gap": g, "filled": f, "stop_pct": 0.03, "target_r": None, "max_hold": h}
        for g in (0.01, 0.02) for f in (False, True) for h in (2, 3)]


def signal(d, p):
    prev = d.Close.shift(1)
    entry = (d.Open <= prev * (1 - p["gap"])) & (d.Close > d.Open) & (d.AVGVAL >= 3e6)
    entry &= d.Close >= d.High - (d.High - d.Low) / 3
    if p["filled"]:
        entry &= d.Close >= prev
    return entry, entry & False
