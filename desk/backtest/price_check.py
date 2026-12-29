"""هل ينفع فحص السعر المباشر قبل الدخول اللحظي؟

    python -m desk.backtest.price_check

الإشارة تكتمل بنهاية شمعتها، وتصل بعدها بنحو 15 دقيقة. الفحص يسمح بالدخول إذا كان السعر ضمن DRIFT من سعر
الإشارة، ولم يبلغ السهم +2% (ثلثي الهدف) أو -3% بعدها. القاعدة نفسها في trade.js (الدالة check).
"""
import json
import os

import pandas as pd

import intraday
from desk import data
from desk.backtest import day_trade as dt
from desk.engine import advice

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports", "price_check.json")
RAN = 0.02      # بلغ السهم ثلثي الهدف بعد الإشارة وقبل الدخول: فاتت الحركة
COST, MIN_VALUE, DRIFT = 0.00556, 3e6, 0.01


def case(five, at):
    """(يسمح الفحص؟، نتيجة الشراء بعد وصول الإشارة، نتيجته لحظة الإشارة) أو None إذا لم تكتمل الصفقة."""
    done = at - pd.Timedelta(minutes=15)
    today = five[five.index.normalize() == at.normalize()]
    before, wait = today[today.index < done], today[(today.index >= done) & (today.index < at)]
    late, now = (advice.result_live(five, str(at.date()), t.strftime("%H:%M"), COST) for t in (at, done))
    if before.empty or late["status"] != "closed" or now["status"] != "closed":
        return None
    ref = before.Close.iloc[-1]
    touched = len(wait) and (wait.High.max() >= ref * (1 + RAN) or wait.Low.min() <= ref * (1 - dt.BAND))
    return bool(not touched and abs(late["entry"] / ref - 1) <= DRIFT), late["ret"], now["ret"]


def summary(rows):
    s = pd.Series(rows, dtype=float)
    return {"n": len(s), "win": round(float((s > 0).mean()), 3), "mean": round(float(s.mean()), 5)} if len(s) else {"n": 0}


def run():
    frames, store = data.load()[0], intraday.load_store()
    picks = [(c, day + pd.Timedelta(at + ":00")) for day, (c, at, _) in advice.live_picks(frames, store, MIN_VALUE).items()]
    every = []
    for c, five in store.items():
        d = frames.get(c)
        if d is None:
            continue
        b = intraday.add_ind(intraday.to_15m(five))
        for day, i in dt.intraday_marks(b, d, 1)["agree"].items():
            p, at = d.index.searchsorted(day), b.index[i] + pd.Timedelta(minutes=30)
            if p and d.AVGVAL.iloc[p - 1] >= MIN_VALUE and (at.hour, at.minute) < (14, 45):
                every.append((c, at))
    out = {}
    for name, items in (("نصائح المستشار", picks), ("كل اتفاق لثلاث طرق", every)):
        rows = [x for x in (case(store[c], at) for c, at in items) if x]
        out[name] = {"all": summary([r[1] for r in rows]), "pass": summary([r[1] for r in rows if r[0]]),
                     "blocked": summary([r[1] for r in rows if not r[0]]), "at_signal": summary([r[2] for r in rows])}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    return out


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=1))
