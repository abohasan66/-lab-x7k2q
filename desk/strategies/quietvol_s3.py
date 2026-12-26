"""حجم شاذ مع سعر هادئ: أعلى حجم في 50 جلسة والسعر شبه ثابت، يُشترى مع افتتاح الغد."""
NAME = "حجم شاذ وسعر هادئ"
WHY = "مشترٍ صبور يجمع كمية كبيرة قبل أن ينتبه السوق. الخاسر من يبيع له الكتلة، ويستمر لأن الانتباه يصل متأخرًا."
GRID = [{"move": m, "liquid": q, "stop_pct": 0.03, "target_r": None, "max_hold": h}
        for m in (0.01, 0.02) for q in (2e6, 5e6) for h in (5, 20)]


def signal(d, p):
    top = d.Volume > d.Volume.rolling(50).max().shift(1)
    quiet = (d.Close / d.Close.shift(1) - 1).abs() <= p["move"]
    entry = top & quiet & (d.Close >= (d.High + d.Low) / 2) & (d.AVGVAL >= p["liquid"])
    return entry, entry & False
