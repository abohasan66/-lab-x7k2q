"""هل يربح شراء سهم نقي صعد بقوة في أول 5 دقائق؟ بيع عند +3% أو -3% أو إغلاق ثاني جلسة بعد الشراء.

    python -m desk.backtest.open_strength

أول 5 دقائق مقارنة بإغلاق أمس، والدخول عند أول سعر بعد الوقت المذكور. مصدر أرقام قائمة «الأقوى الآن» في المنصة.
"""
import pandas as pd

import intraday
from desk import data
from desk.backtest import day_trade as dt

COST, MIN_VALUE = 0.00556, 3e6


def trades(frames, store):
    rows = []
    for code, five in store.items():
        d = frames.get(code)
        if d is None:
            continue
        before, value = d.Close.shift(1), d.AVGVAL.shift(1)
        by_day = five.groupby(five.index.normalize())
        days = list(by_day.groups)
        for n, day in enumerate(days[:-dt.HOLD]):
            first = by_day.get_group(day)
            if day not in d.index or not value[day] >= MIN_VALUE or first.index[0].strftime("%H:%M") != "10:00":
                continue
            up = first.Close.iloc[0] / before[day] - 1
            path = pd.concat([by_day.get_group(x) for x in days[n:n + dt.HOLD + 1]])
            for at in ("10:05", "10:20", "10:30"):
                w = path[path.index >= day + pd.Timedelta(at + ":00")]
                px, _, _ = dt.walk(w.Open.iloc[0], *(w[k].values for k in ("Open", "High", "Low", "Close")))
                rows.append((day, at, up, px / w.Open.iloc[0] - 1 - COST))
    return pd.DataFrame(rows, columns=["day", "at", "up", "ret"])


if __name__ == "__main__":
    t = trades(data.load()[0], intraday.load_store())
    for least in (0.02, 0.03, 0.04):
        for at, x in t[(t.up >= least) & (t.up < 0.09)].groupby("at"):
            print(f"صعد {least:.0%} أو أكثر، شراء {at}: {len(x)} صفقة في {x.day.nunique()} يومًا، ربح {(x.ret > 0).mean():.0%}، متوسط {x.ret.mean():.2%}")
