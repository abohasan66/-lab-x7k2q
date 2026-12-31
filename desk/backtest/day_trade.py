"""قاعدة صاحب المشروع على كل إشارات الموقع والفريق: بيع عند +3% أو -3%، وإلا فعند إغلاق خامس جلسة بعد الشراء.

    python -m desk.backtest.day_trade

لا يوجد ضبط: الهدف والوقف والمدة من صاحب المشروع، والإشارات كما هي في الموقع والفريق.
الإشارات اليومية (5 سنوات): شراء عند افتتاح اليوم التالي. إذا لمس السهم الحدين في يوم واحد يُحسب الوقف.
الإشارات اللحظية (شموع 5 دقائق المحفوظة): شراء بعد الإشارة، مرة بتأخر 15 دقيقة ومرة بأسعار مباشرة.
"""
import json
import os
from statistics import NormalDist

import numpy as np
import pandas as pd

import intraday
import lab
from desk import data
from desk.backtest.backtest import REPORTS, TUNED
from desk.engine import core
from desk.risk.risk_wall import load_limits

OUT = os.path.join(REPORTS, "day_trade.json")
BAND = 0.03        # هدف الربح ووقف الخسارة
HOLD = 5           # أيام الصبر بعد يوم الشراء: أسبوع تداول (كانت يومين حتى 2026-12-31)
AGREE = 3          # طرق لحظية مختلفة تتفق على السهم نفسه في اليوم نفسه
UPPER = 1.095      # قرب النسبة العليا لا يُضمن التنفيذ
MIN_TRADES = 100
RANDOM = "any"
METHODS = [k for k in intraday.ISTRAT if k != "ihm"]      # ihm يدخل في آخر نصف ساعة
EXTRA = {"agree": f"اتفاق {AGREE} طرق لحظية على السهم", "open_up": "قوة أول نصف ساعة (+1% إلى +6%)",
         "open_down": "هبوط أول نصف ساعة (-1.5% أو أكثر)", RANDOM: "أي سهم بلا إشارة"}


def walk(entry, o, h, l, c):
    """(سعر الخروج، سببه، رقم الشمعة). عند لمس الحدين في شمعة واحدة يُحسب الوقف."""
    stop, target = entry * (1 - BAND), entry * (1 + BAND)
    for k in range(len(o)):
        if l[k] <= stop:
            return min(o[k], stop), "stop", k
        if h[k] >= target:
            return max(o[k], target), "target", k
    return c[-1], "time", len(o) - 1


def daily_signals(frames, market):
    """{اسم الإشارة: {سهم: سلسلة منطقية}} لكل إشارة يومية في الموقع والفريق."""
    with open(TUNED, encoding="utf-8") as f:
        chosen = json.load(f)["chosen"]
    lab.MKT_IDX = market.Close
    site = {c: lab.add_indicators(d[["Open", "High", "Low", "Close", "Volume"]]) for c, d in frames.items()}
    out, names = {}, {}
    for key, s in lab.STRATEGIES.items():
        out["site:" + key] = {c: s["fn"](d).fillna(False).astype(bool) for c, d in site.items()}
        names["site:" + key] = s["name"]
    for sid in core.STRATEGIES:
        out["desk:" + sid] = {c: core.strategy(sid).signal(d, chosen[sid]["params"])[0].fillna(False).astype(bool)
                              for c, d in frames.items()}
        names["desk:" + sid] = core.strategy(sid).NAME + " (الفريق)"
    out[RANDOM] = {c: pd.Series(True, index=d.index) for c, d in frames.items()}
    names[RANDOM] = EXTRA[RANDOM]
    return out, names


def daily_trades(d, sig, min_value, every=False):
    """كل صفقات سهم واحد. لا تُفتح صفقة جديدة وهو في صفقة، إلا في المقارنة العشوائية."""
    o, h, l, c, v = (d[k].values for k in ("Open", "High", "Low", "Close", "AVGVAL"))
    rows, busy = [], -1
    for i in np.flatnonzero(sig.reindex(d.index).values):
        j = i + 1
        if i < busy or i < 60 or j + HOLD >= len(d) or not v[i] >= min_value or o[j] >= c[i] * UPPER:
            continue
        px, why, k = walk(o[j], o[j:j + HOLD + 1], h[j:j + HOLD + 1], l[j:j + HOLD + 1], c[j:j + HOLD + 1])
        both = why == "stop" and h[j + k] >= o[j] * (1 + BAND)
        rows.append((d.index[j], px / o[j] - 1, why, both))
        if not every:
            busy = j + k
    return rows


def intraday_marks(b, d, delay_ok):
    """{إشارة: أرقام شموع الإشارة}. إشارة واحدة لكل سهم في اليوم."""
    day, out = b["DAY"].values, {}
    fired = {k: intraday.ISTRAT[k]["fn"](b).fillna(False).values for k in intraday.ISTRAT}
    for k, f in fired.items():
        out[k] = pd.Series(np.flatnonzero(f))
    seen = pd.DataFrame(np.column_stack([fired[k] for k in METHODS])).groupby(day).cummax().sum(axis=1).values
    out["agree"] = pd.Series(np.flatnonzero(seen >= AGREE))
    half = np.flatnonzero((b["nb"] == 1).values)
    prev = d.Close.shift(1).reindex(day[half]).values
    gap = d.Open.reindex(day[half]).values / prev
    chg = gap * b.Close.values[half] / b["DOPEN"].values[half] - 1
    out["open_up"] = pd.Series(half[(chg >= 0.01) & (chg <= 0.06) & (b.Close.values[half] > b.VWAP.values[half])])
    out["open_down"] = pd.Series(half[chg <= -0.015])
    out[RANDOM] = pd.Series(half)
    return {k: s.groupby(day[s.values]).first().to_dict() if len(s) else {} for k, s in out.items()}


def intraday_trades(five, d, min_value, delay):
    b = intraday.add_ind(intraday.to_15m(five))
    days = [x for x in b["DAY"].unique() if x in d.index]
    raw = five[five.index.normalize().isin(days)]
    rday = raw.index.normalize()
    o, h, l, c = (raw[k].values.copy() for k in ("Open", "High", "Low", "Close"))
    # توزيعات أو منح بين يومين: نوحّد المقياس مع السعر اليومي المعدّل إذا اختلف أكثر من 1%
    last = raw.Close.groupby(rday).last()
    ratio = (d.Close.reindex(last.index) / last)
    where = {x: i for i, x in enumerate(last.index)}
    first = pd.Series(np.arange(len(raw))).groupby(rday.values).first()
    end = pd.Series(np.arange(len(raw))).groupby(rday.values).last()
    out = {}
    for key, marks in intraday_marks(b, d, delay).items():
        rows = []
        for day, i in marks.items():
            w = where.get(day)
            p = d.index.searchsorted(day)
            if w is None or w + HOLD >= len(last) or p == 0 or not d.AVGVAL.iloc[p - 1] >= min_value:
                continue
            if last.index[w + HOLD] != d.index[min(p + HOLD, len(d) - 1)]:      # جلسة لحظية ناقصة
                continue
            at = b.index[i] + pd.Timedelta(minutes=15 * (1 + delay))
            a = raw.index.searchsorted(at)
            if a > end[day] or (at.hour, at.minute) >= (14, 45):
                continue
            z = end[last.index[w + HOLD]]
            if d.Open.iloc[p] / d.Close.iloc[p - 1] * o[a] / o[first[day]] >= UPPER:
                continue
            k = np.ones(z - a + 1)
            for n in range(1, HOLD + 1):
                r = ratio.iloc[w + n] / ratio.iloc[w]
                if abs(r - 1) > 0.01:
                    s = first[last.index[w + n]] - a
                    k[s:end[last.index[w + n]] - a + 1] = r
            px, why, _ = walk(o[a], o[a:z + 1] * k, h[a:z + 1] * k, l[a:z + 1] * k, c[a:z + 1] * k)
            rows.append((day, px / o[a] - 1, why, False))
        out[key] = rows
    return out


def measure(rows, cost):
    t = pd.DataFrame(rows, columns=["day", "gross", "why", "both"]).sort_values("day")
    if len(t) < 2:
        return {"n": len(t)}
    net = t.gross - cost
    # صفقات الأسبوع الواحد مترابطة، فتُحسب كملاحظة واحدة
    sums = net.groupby(t.day.dt.to_period("W-SAT").values).sum()
    se = float((sums ** 2).sum()) ** .5
    half = len(t) // 2
    # أفضل حالة ممكنة: كل يوم لُمس فيه الحدان يُحسب ربحًا
    best = net.where(~t.both, BAND - cost)
    return {"n": len(t), "net": float(net.mean()), "win": float((net > 0).mean()), "target": float((t.why == "target").mean()),
            "stop": float((t.why == "stop").mean()), "t": float(net.sum() / se), "first": float(net.iloc[:half].mean()),
            "second": float(net.iloc[half:].mean()), "best": float(best.mean())}


def judge(book):
    tries = sum(len(g["signals"]) - 1 for g in book.values())
    need = NormalDist().inv_cdf(1 - 0.05 / tries)
    for g in book.values():
        base = g["signals"][RANDOM].get("net", 0)
        for k, r in g["signals"].items():
            r["pass"] = bool(k != RANDOM and r["n"] >= MIN_TRADES and r["first"] > 0 and r["second"] > 0
                             and r["net"] > base and r["t"] >= need)
    return tries, need


def main():
    frames, market = data.load()
    limits = load_limits()
    cost = 2 * (limits["fee_per_side"] + limits["slippage_per_side"])
    sigs, names = daily_signals(frames, market)
    book = {"daily": {"signals": {}, "from": str(market.index[60].date())}}
    for key, by in sigs.items():
        rows = [r for c, d in frames.items() for r in daily_trades(d, by[c], limits["min_avg_value"], key == RANDOM)]
        book["daily"]["signals"][key] = {"name": names[key], **measure(rows, cost)}
    store = intraday.load_store()
    for label, delay in (("delayed", 1), ("live", 0)):
        pool = {}
        for c, five in store.items():
            if c in frames:
                for k, rows in intraday_trades(five, frames[c], limits["min_avg_value"], delay).items():
                    pool.setdefault(k, []).extend(rows)
        book[label] = {"from": str(min(x.index[0] for x in store.values()).date()), "signals": {
            k: {"name": EXTRA.get(k) or intraday.ISTRAT[k]["name"], **measure(rows, cost)} for k, rows in pool.items()}}
    tries, need = judge(book)
    out = {"last": str(market.index[-1].date()), "cost": cost, "band": BAND, "hold": HOLD, "tries": tries, "need_t": need,
           "breakeven": (BAND + cost) / (2 * BAND), "groups": book}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    return out


if __name__ == "__main__":
    res = main()
    print("محاولات", res["tries"], "t المطلوب", round(res["need_t"], 2), "نسبة التعادل", round(res["breakeven"], 3))
    for g, v in res["groups"].items():
        print("==", g, v["from"])
        for k, r in sorted(v["signals"].items(), key=lambda x: -x[1].get("net", -9)):
            if r["n"] > 1:
                print(k, r["n"], *(f"{x}={r[x] * 100:.2f}" for x in ("net", "win", "target", "stop", "first", "second", "best")),
                      f"t={r['t']:.2f}", "نجح" if r["pass"] else "")
