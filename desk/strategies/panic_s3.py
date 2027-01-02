"""هبوط جماعي (R09): يوم يهبط فيه 85% من الأسهم، يُشترى فيه ما هبط 3% أو أكثر مع افتتاح الغد."""
NAME = "بعد الهبوط الجماعي"
WHY = "البيع الإجباري لتغطية الهامش والخوف لا ينتظران السعر. الخاسر من يبيع مضطرًا دون خبر يخص السهم."
GRID = [{"stop_pct": 0.03, "target_r": None, "max_hold": h} for h in (2, 3, 5)]


def signal(d, p):
    entry = (d.DOWN >= 0.85) & (d.MEDCHG <= -0.015) & (d.Close / d.Close.shift(1) - 1 <= -0.03) & (d.AVGVAL >= 3e6)
    return entry, entry & False
