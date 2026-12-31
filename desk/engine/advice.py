"""نصيحة الدخول والخروج الوهمية: خلاصة كل طرق الموقع والفريق في سهم واحد كل جلسة.

    python -m desk.engine.advice

next  بعد الإغلاق: السهم الذي أعطته أكثر الطرق إشارة، ويُشترى وهميًا عند افتتاح الجلسة التالية إذا كان السعر داخل النطاق.
live  أثناء الجلسة: أول سهم اتفقت عليه ثلاث طرق لحظية، ويُشترى بعد تأخر الأسعار 15 دقيقة.
الخروج واحد: +3% أو -3%، وإلا فإغلاق ثاني يوم بعد الشراء.

الاختيار يُثبت في advice.csv يوم صدوره ولا يتغير. النتيجة تُحسب من الأسعار في كل مرة.
"""
import csv
import json
import os

import pandas as pd

import intraday
from desk import data
from desk.backtest import day_trade as dt
from desk.backtest import trail
from desk.engine.paper_engine import REPORTS, closed_days, complete_days
from desk.risk.risk_wall import load_limits

BOOK = os.path.join(REPORTS, "advice.csv")
OUT = os.path.join(REPORTS, "advice.json")
FIELDS = ["kind", "day", "code", "time", "methods"]
START = "2026-12-24"          # أول إشارة تدخل السجل. ما قبلها اختبار على الماضي
# نطاق الافتتاح حول سعر الإغلاق. فوقه: نتائج القفزات الأعلى من 1% كانت أسوأ. تحته: كسر السهم الوقف قبل الشراء
BAND_LOW, BAND_HIGH = -0.03, 0.01
CASH, SIZE = 100_000, 30_000      # رصيد المستشار الوهمي، ومبلغ كل نصيحة
SKIP = {dt.RANDOM, "site:council"}      # المجلس يعدّ الطرق نفسها مرة ثانية


def votes(sigs, frames, min_value):
    """{يوم: [(سهم، قائمة الطرق)]} مرتبة: الأكثر اتفاقًا ثم الأكثر سيولة."""
    by = {}
    for key, table in sigs.items():
        if key in SKIP:
            continue
        for code, s in table.items():
            for day in s.index[s.values]:
                by.setdefault(day, {}).setdefault(code, []).append(key)
    out = {}
    for day, stocks in by.items():
        value = {c: frames[c].AVGVAL.get(day, 0) for c in stocks}
        out[day] = sorted(((c, m) for c, m in stocks.items() if value[c] >= min_value),
                          key=lambda x: (-len(x[1]), -value[x[0]], x[0]))
    return out


def result_next(d, day, cost):
    """نتيجة شراء عند افتتاح الجلسة التالية ليوم الإشارة."""
    i = d.index.searchsorted(pd.Timestamp(day)) + 1
    if i >= len(d):
        return {"status": "pending"}
    entry = float(d.Open.iloc[i])
    if not BAND_LOW <= entry / d.Close.iloc[i - 1] - 1 <= BAND_HIGH:
        return {"status": "skipped", "opened": entry, "entry_day": str(d.index[i].date())}
    return finish(entry, d.iloc[i:i + dt.HOLD + 1], cost)


def finish(entry, bars, cost, last_day=None):
    """يتابع الصفقة على شموع يومية أو لحظية. مفتوحة إذا لم يلمس السعر حدًا ولم تنته المدة."""
    days = bars.index.normalize().unique()
    px, why, k = dt.walk(entry, *(bars[c].values for c in ("Open", "High", "Low", "Close")))
    out = {"entry": entry, "entry_day": str(days[0].date()), "stop": entry * (1 - dt.BAND), "target": entry * (1 + dt.BAND)}
    if why == "time" and len(days) <= dt.HOLD:
        return {**out, "status": "open", "last": float(bars.Close.iloc[-1]), "held": len(days) - 1}
    return {**out, "status": "closed", "exit": float(px), "exit_day": str(bars.index[k].date()), "why": why,
            "ret": float(px / entry - 1 - cost)}


def live_picks(frames, store, min_value):
    """{يوم: (سهم، وقت الشراء، الطرق)}: أول سهم اتفقت عليه الطرق اللحظية، ثم الأكثر سيولة."""
    found = {}
    for code, five in store.items():
        d = frames.get(code)
        if d is None:
            continue
        b = intraday.add_ind(intraday.to_15m(five))
        for day, i in dt.intraday_marks(b, d, 1)["agree"].items():
            p = d.index.searchsorted(day)
            at = b.index[i] + pd.Timedelta(minutes=30)
            if p == 0 or not d.AVGVAL.iloc[p - 1] >= min_value or (at.hour, at.minute) >= (14, 45) or at > five.index[-1]:
                continue
            today = b[b["DAY"] == day].loc[:b.index[i]]
            methods = [k for k in dt.METHODS if intraday.ISTRAT[k]["fn"](b).fillna(False).loc[today.index].any()]
            found.setdefault(day, []).append((at, -d.AVGVAL.iloc[p - 1], code, methods))
    return {day: (c, at.strftime("%H:%M"), m) for day, x in found.items() for at, _, c, m in [min(x)[:4]]}


def trailing(five, r, cost):
    """الصفقة نفسها بالوقف المتحرك، على شموع 5 دقائق."""
    bars = five[five.index >= pd.Timestamp(f"{r['entry_day']} {r['time'] or '10:00'}")]
    days = bars.index.normalize().unique()[:dt.HOLD + 1]
    bars = bars[bars.index.normalize().isin(days)]
    if bars.empty or str(days[0].date()) != r["entry_day"]:
        return None
    entry = r["entry"]
    px, why, k = trail.walk(entry, *(bars[c].values for c in ("Open", "High", "Low", "Close")))
    done = why != "time" or len(days) > dt.HOLD
    return {"status": "closed" if done else "open", "price": float(px), "day": str(bars.index[k].date()),
            "ret": float(px / entry - 1 - (cost if done else 0))}


def result_live(five, day, time, cost):
    bars = five[five.index >= pd.Timestamp(f"{day} {time}")]
    if bars.empty or str(bars.index[0].date()) != day:
        return {"status": "skipped"}
    keep = bars.index.normalize().unique()[:dt.HOLD + 1]
    return finish(float(bars.Open.iloc[0]), bars[bars.index.normalize().isin(keep)], cost)


def read_book():
    if not os.path.exists(BOOK):
        return []
    with open(BOOK, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def score(results):
    done = [r["ret"] for r in results if r["status"] == "closed"]
    return {"n": len(done), "win": sum(x > 0 for x in done), "mean": sum(done) / len(done) if done else None}


def curve(rows, frames, days, cost):
    """قيمة حساب المستشار في أحد القسمين بعد كل جلسة، بمبلغ ثابت لكل نصيحة."""
    out = []
    for day in days:
        key, total = str(day.date()), CASH
        for r in rows:
            if r["status"] not in ("open", "closed") or r["entry_day"] > key:
                continue
            if r["status"] == "closed" and r["exit_day"] <= key:
                total += SIZE * r["ret"]
            else:
                total += SIZE * (float(frames[r["code"]].Close[:day].iloc[-1]) / r["entry"] - 1 - cost)
        out.append([key, round(total, 2)])
    return out


def run():
    frames, market = data.load()
    limits = load_limits()
    cost, floor = 2 * (limits["fee_per_side"] + limits["slippage_per_side"]), limits["min_avg_value"]
    sigs, _ = dt.daily_signals(frames, market)
    ranked, store = votes(sigs, frames, floor), intraday.load_store()
    lives = live_picks(frames, store, floor)
    days = [d for d in complete_days(market, frames, closed_days()) if d >= pd.Timestamp(START)]
    book = read_book()
    have = {(r["kind"], r["day"]) for r in book}
    for d in days:
        key = str(d.date())
        # سهم له نصيحة مفتوحة لا يُنصح به مرة ثانية
        busy = {r["code"] for r in book if r["kind"] == "next" and
                result_next(frames[r["code"]].loc[:d], r["day"], cost)["status"] in ("open", "pending")}
        top = next(((c, m) for c, m in ranked.get(d, []) if c not in busy), None)
        if ("next", key) not in have and top:
            book.append({"kind": "next", "day": key, "code": top[0], "time": "", "methods": " ".join(top[1])})
        # السجل اللحظي يبدأ بأول جلسة بعد إطلاق الخانة
        if ("live", key) not in have and key > START and d in lives:
            c, at, m = lives[d]
            book.append({"kind": "live", "day": key, "code": c, "time": at, "methods": " ".join(m)})
    with open(BOOK + ".tmp", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(book)
    os.replace(BOOK + ".tmp", BOOK)
    rows = []
    for r in book:
        d, five = frames.get(r["code"]), store.get(r["code"])
        if d is None or (r["kind"] == "live" and five is None):
            continue
        res = result_next(d, r["day"], cost) if r["kind"] == "next" else result_live(five, r["day"], r["time"], cost)
        # سعر يُحسب منه عدد الأسهم والنطاق حين يُشترى من رصيد صاحب المشروع
        ref = float(d.Close.loc[r["day"]]) if r["kind"] == "next" else res.get("entry")
        res = {**r, "methods": r["methods"].split(), "ref": ref, **res}
        if res["status"] in ("open", "closed") and five is not None:
            res["trail"] = trailing(five, res, cost)
        rows.append(res)
    last = market.index[-1]
    now = {c: m for c, m in ranked.get(last, [])}      # كل الأسهم التي عليها إشارة في آخر جلسة
    # الاختيار نفسه لو طُبّق على كل جلسة ماضية
    first = pd.Timestamp(START)
    past = {"next": score([result_next(frames[x[0][0]], day, cost) for day, x in ranked.items()
                           if x and day < first and day >= market.index[60]]),
            "live": score([result_live(store[c], str(day.date()), at, cost) for day, (c, at, _) in lives.items() if day < first])}
    out = {"day": str(days[-1].date()), "rows": rows, "signals": now, "past": past, "past_from": str(market.index[60].date()),
           "live_from": str(min(lives).date()) if lives else None, "cost": cost,
           "score": score(rows), "cash": CASH, "size": SIZE,
           "low": BAND_LOW, "high": BAND_HIGH,
           "eq": {k: curve([r for r in rows if r["kind"] == k], frames, [d for d in days if str(d.date()) > START], cost) for k in ("next", "live")}, "breakeven": (dt.BAND + cost) / (2 * dt.BAND)}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    return out


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=1))
