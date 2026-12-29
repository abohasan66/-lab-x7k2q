"""مقارنة طريقتي البيع على الصفقات نفسها: 3% ثابتة، أو وقف متحرك.

    python -m desk.backtest.trail

الوقف المتحرك كما طلبه صاحب المشروع: يبدأ عند خسارة 3%. إذا وصل الربح 3% صار البيع عند ربح 2%،
وعند 4% يصير 3%، وهكذا مع كل 1%، ولا ينزل أبدًا. لا يوجد بيع تلقائي عند 3%.
الأسعار شموع 5 دقائق. القمة ترفع الوقف بعد انتهاء شمعتها، إلا إذا أغلقت الشمعة تحته فيُحسب البيع عنده.
"""
import json
import math
import os

import pandas as pd

import intraday
from desk import data
from desk.backtest import day_trade as dt

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports", "trail.json")
COST, MIN_VALUE = 0.00556, 3e6
FIRST, GAP = 3, 1          # أول ربح يحرّك الوقف، والمسافة بينهما، بالمئة


def level(entry, high, sl=dt.BAND):
    """سعر البيع بعد أعلى سعر وصل إليه السهم."""
    gain = math.floor((high / entry - 1) * 100 + 1e-6)
    return entry * (1 + (gain - GAP) / 100) if gain >= FIRST else entry * (1 - sl)


def walk(entry, o, h, l, c, sl=dt.BAND):
    """(سعر الخروج، سببه، رقم الشمعة)"""
    high = entry
    for k in range(len(o)):
        stop = level(entry, high, sl)
        if l[k] <= stop:
            return min(o[k], stop), "trail" if stop > entry else "stop", k
        high = max(high, h[k])
        stop = level(entry, high, sl)
        if stop > entry and c[k] <= stop:
            return stop, "trail", k
    return c[-1], "time", len(o) - 1


def entries(frames, store):
    """{المجموعة: [(سهم، وقت الشراء)]}"""
    from desk.engine import advice
    out = {"توصيات الإغلاق": [], "نصائح اللحظي": [], "صعد 3% أول 5 دقائق": [], "أي سهم 10:30": []}
    ranked = advice.votes(dt.daily_signals(frames, data.load()[1])[0], frames, MIN_VALUE)
    for day, picks in ranked.items():
        code = picks[0][0] if picks else None
        if code not in store:
            continue
        d = frames[code]
        i = d.index.searchsorted(day) + 1
        if i < len(d) and advice.BAND_LOW <= d.Open.iloc[i] / d.Close.iloc[i - 1] - 1 <= advice.BAND_HIGH:
            out["توصيات الإغلاق"].append((code, d.index[i] + pd.Timedelta(hours=10)))
    for day, (code, at, _) in advice.live_picks(frames, store, MIN_VALUE).items():
        out["نصائح اللحظي"].append((code, day + pd.Timedelta(at + ":00")))
    for code, five in store.items():
        d = frames.get(code)
        if d is None:
            continue
        before, value = d.Close.shift(1), d.AVGVAL.shift(1)
        first = five.groupby(five.index.normalize()).first()
        for day, bar in first.iterrows():
            if day in d.index and value[day] >= MIN_VALUE:
                out["أي سهم 10:30"].append((code, day + pd.Timedelta(hours=10, minutes=30)))
                if 0.03 <= bar.Close / before[day] - 1 < 0.09:
                    out["صعد 3% أول 5 دقائق"].append((code, day + pd.Timedelta(hours=10, minutes=20)))
    return out


def compare(items, store, hold):
    rows = []
    for code, at in items:
        five = store[code]
        days = five.index.normalize().unique()
        n = days.searchsorted(at.normalize())
        if n + hold >= len(days) or days[n] != at.normalize():
            continue
        w = five[(five.index >= at) & (five.index < days[n + hold] + pd.Timedelta(days=1))]
        if w.empty or w.index[0].normalize() != at.normalize() or (w.Open / w.Close.shift(1) - 1).abs().max() > 0.11:
            continue
        entry, bars = w.Open.iloc[0], [w[k].values for k in ("Open", "High", "Low", "Close")]
        rows.append([at.normalize()] + [f(entry, *bars)[0] / entry - 1 - COST for f in (dt.walk, walk)])
    return pd.DataFrame(rows, columns=["day", "fixed", "trail"])


def main():
    frames, _ = data.load()
    store = intraday.load_store()
    book = {"last": str(max(d.index[-1] for d in store.values()).date()), "rows": []}
    for name, items in entries(frames, store).items():
        for hold in (2, 5):
            t = compare(items, store, hold)
            r = {"group": name, "hold": hold, "n": len(t), "days": int(t.day.nunique())}
            for k in ("fixed", "trail"):
                r[k] = {"mean": float(t[k].mean()), "win": float((t[k] > 0).mean()), "best": float(t[k].max())}
            diff = (t.trail - t.fixed).groupby(t.day).mean()
            r["t"] = float(diff.mean() / diff.std() * len(diff) ** 0.5)
            book["rows"].append(r)
            print(f'{name} | {hold} أيام | {r["n"]} صفقة في {r["days"]} يومًا | ' + " | ".join(
                f'{x}: متوسط {r[k]["mean"]:.2%} ربح {r[k]["win"]:.0%} أفضل {r[k]["best"]:.1%}' for k, x in (("fixed", "ثابتة"), ("trail", "متحرك")))
                + f' | t للفرق {r["t"]:.1f}')
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(book, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
