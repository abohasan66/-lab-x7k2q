"""نسخة من قاعدة سابقة بوقف خسارة 3% من سعر الدخول، كما طلب صاحب المشروع."""


def variant(base):
    grid = []
    for p in base.GRID:
        q = {k: v for k, v in p.items() if k != "stop_atr"}
        q["stop_pct"] = 0.03
        if q not in grid:
            grid.append(q)
    return base.NAME, base.WHY, grid, base.signal
