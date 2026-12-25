"""قادة السوق: أقوى الأسهم في 3 أشهر وهي قرب قمتها السنوية."""
NAME = "قادة السوق"
WHY = "المستثمرون يتأخرون في تصديق القوة قرب القمة السنوية. الخاسر من يبيع الرابح مبكرًا."
GRID = [{"rank": r, "stop_atr": s, "target_r": None, "max_hold": 60, "mkt": m}
        for r in (0.8, 0.9) for s in (2, 3) for m in (False, True)]


def signal(d, p):
    ok = (d.RSRANK >= p["rank"]) & (d.NEAR52 >= 0.95)
    entry = ok & ~ok.shift(1, fill_value=True)
    if p["mkt"]:
        entry &= d.MKT_OK.eq(True)
    return entry, d.Close < d.EMA50
