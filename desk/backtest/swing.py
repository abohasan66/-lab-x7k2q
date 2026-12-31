"""نظام التداول المتأرجح الذي أرسله صاحب المشروع في صور (SwingNiveshak)، مطبقًا على الأسهم النقية.

    python -m desk.backtest.swing

الأرقام من الصور كما هي، بلا ضبط. وحيث أعطت الصور مدى أو وصفًا فقط، ثُبّت رقم واحد هنا قبل رؤية النتيجة.
ما لا تسمح به البيانات: مواعيد النتائج المالية، والقطاعات، وأول 15 دقيقة. والهرمة (زيادة 10-15%) غير مطبقة.
"""
import json
import os

import numpy as np
import pandas as pd

from desk import data
from desk.backtest.backtest import REPORTS
from desk.backtest.day_trade import UPPER
from desk.engine.summary_page import opinions
from desk.risk.risk_wall import load_limits

OUT = os.path.join(REPORTS, "swing.json")
STOP, SAFE, PART, WEAK_PART = 0.03, 0.05, 0.15, 0.09
RUN, NEAR_HIGH = 1.30, 0.80
NEAR_LINE, CHASE = 0.95, 1.03          # قريب من خط الاختراق؛ وأبعد من 3% فوقه مطاردة
SIZE, SLOTS = 0.20, 5
EXITS = {"3%/2": (.03, 2), "3%/5": (.03, 5), "6%/5": (.06, 5), "9%/5": (.09, 5), "none/5": (None, 5)}


def market_state(close):
    """1 سوق قوي (فوق متوسطي 10 و20)، 0.5 ضعيف (فوق أحدهما)، 0 ضعيف جدًا."""
    a, b = close > close.rolling(10).mean(), close > close.rolling(20).mean()
    return (a.astype(int) + b.astype(int)) / 2


def setups(d, mret):
    """خط الاختراق المعروف عند إغلاق كل يوم، وNaN إذا لم يكتمل أي من الإعدادات الأربعة."""
    h, l, c, v = d.High, d.Low, d.Close, d.Volume
    hi = lambda n, s=0: h.rolling(n).max().shift(s)
    lo = lambda n, s=0: l.rolling(n).min().shift(s)
    depth = lambda n, s=0: 1 - lo(n, s) / hi(n, s)
    dry = lambda n: v.rolling(n).mean() < v.rolling(50, min_periods=n + 5).mean()
    up = (c >= NEAR_HIGH * h.rolling(252, min_periods=20).max())
    trend = up & (c > d.SMA50) & (d.RET63 > mret.reindex(d.index))
    run = lambda n: hi(n) / lo(60, n) >= RUN          # صعود 30% خلال 60 جلسة قبل القاعدة
    lines = {
        "tight": (hi(7), trend & run(7) & (depth(7) <= .08) & dry(7)),
        "vcp": (hi(30), trend & run(30) & (depth(10, 20) > depth(10, 10)) & (depth(10, 10) > depth(10)) & (depth(10) <= .08) & dry(10)),
        "base": (hi(30), trend & run(30) & (depth(30) <= .20) & (depth(10) < depth(30)) & dry(10)),
    }
    age = pd.Series(np.arange(len(d)), index=d.index)
    fresh = (age >= 8) & (age <= 60) & (d.index[0] > pd.Timestamp("2022-03-01"))
    lines["ipo"] = (hi(5), fresh & up & (h.cummax() / l.cummin() >= RUN) & (depth(5) <= .08))
    out, kind = pd.Series(np.nan, index=d.index), pd.Series("", index=d.index)
    for k, (line, ok) in lines.items():
        use = ok.fillna(False) & (c <= line) & (c >= NEAR_LINE * line) & out.isna()
        out[use], kind[use] = line[use], k
    return out, kind


def manage(d, sma10, state, j, px, tight_day):
    """إدارة الصفقة من يوم الشراء j. يرجع (العائد الإجمالي، يوم الخروج، السبب).
    tight_day: هل يُحسب الوقف إذا لمسه أدنى سعر يوم الشراء (قد يكون قبل الشراء)."""
    o, h, l, c = (d[k].values for k in ("Open", "High", "Low", "Close"))
    stop, left, got, safe, out = px * (1 - STOP), 1.0, 0.0, False, False
    for i in range(j, len(d)):
        if out:
            return got + left * (o[i] / px - 1), i, "sma10"
        if (l[i] <= stop) if (i > j or tight_day) else (c[i] <= stop):
            p = min(o[i], stop) if i > j else stop
            return got + left * (p / px - 1), i, "safe" if safe else "stop"
        goal = px * (1 + (PART if state[i] == 1 else WEAK_PART))
        if i > j and left == 1 and h[i] >= goal:
            got, left = (max(o[i], goal) / px - 1) / 3, 2 / 3
        if h[i] >= px * (1 + SAFE):
            safe, stop = True, max(stop, px)
        out = safe and c[i] < sma10[i]
    return got + left * (c[-1] / px - 1), len(d) - 1, "open"


def entries(d, line, kind, state, min_value, way):
    """صفوف الدخول: way=line شراء عند لمس الخط، way=close شراء عند افتتاح اليوم التالي لإغلاق فوقه بحجم عالٍ."""
    o, h, c, L = d.Open.values, d.High.values, d.Close.values, line.values
    vr, av = d.VOLR.values, d.AVGVAL.values
    for i in np.flatnonzero(~np.isnan(L)):
        j = i + 1
        if j + 1 >= len(d) or state[i] == 0 or not av[i] >= min_value or o[j] > L[i] * CHASE or o[j] >= c[i] * UPPER:
            continue
        if way == "line":
            px = max(L[i] * 1.001, o[j] * 1.005 if o[j] > L[i] else 0)
            if h[j] >= px and px < c[i] * UPPER:
                yield i, j, px, kind.iloc[i]
        elif c[j] > L[i] and vr[j] >= 1.5 and state[j] > 0 and o[j + 1] <= L[i] * CHASE and o[j + 1] < c[j] * UPPER:
            yield j, j + 1, o[j + 1], kind.iloc[i]


def band(px, d, j, target, hold):
    """وقف 3% وهدف ثابت (أو بلا هدف) ومدة: قاعدة صاحب المشروع بأشكالها."""
    o, h, l, c = (d[k].values[j:j + hold + 1] for k in ("Open", "High", "Low", "Close"))
    stop, goal = px * (1 - STOP), px * (1 + target) if target else np.inf
    for k in range(len(o)):
        if l[k] <= stop:
            return (min(o[k], stop) if k else stop), "stop", k
        if h[k] >= goal:
            return (max(o[k], goal) if k else goal), "target", k
    return c[-1], "time", len(o) - 1


def trades(frames, market, min_value, way="line", tight_day=True, exit_=None, pick=None):
    st, mret = market_state(market.Close), market.Close.pct_change(63)
    rows = []
    for code, d in frames.items():
        state, sma10 = st.reindex(d.index).values, d.Close.rolling(10).mean().values
        if pick is None:
            line, kind = setups(d, mret)
            it = entries(d, line, kind, state, min_value, way)
        else:                                          # أي سهم سائل بلا إشارة، في حالة السوق نفسها
            ok = (d.AVGVAL >= min_value).values & (state > 0) & (np.arange(len(d)) >= 64)
            it = ((i, i + 1, d.Open.values[i + 1], "any") for i in np.flatnonzero(ok) if i + 1 < len(d) and pick.random() < .05)
        busy = -1
        for i, j, px, k in it:
            if j <= busy:
                continue
            if exit_ is None:
                ret, e, why = manage(d, sma10, state, j, px, tight_day)
            else:
                x, why, n = band(px, d, j, *exit_)
                ret, e = x / px - 1, j + n
            busy = e
            rows.append((d.index[j], d.index[e], code, k, px, ret, why, state[i], d.RSRANK.iloc[i]))
    return pd.DataFrame(rows, columns=["day", "out", "code", "kind", "px", "gross", "why", "state", "rs"]).sort_values(["day", "rs"], ascending=[True, False])


def measure(t, cost):
    if len(t) < 5:
        return {"n": len(t)}
    net, half = t.gross - cost, len(t) // 2
    sums = net.groupby(t.day.dt.to_period("W-SAT").values).sum()
    win, loss = net[net > 0], net[net <= 0]
    return {"n": len(t), "net": net.mean(), "win": (net > 0).mean(), "avg_win": win.mean(), "avg_loss": loss.mean(), "best": net.max(),
            "pf": win.sum() / -loss.sum(), "t": net.sum() / (sums ** 2).sum() ** .5, "first": net.iloc[:half].mean(),
            "second": net.iloc[half:].mean(), "days": (t.out - t.day).dt.days.mean(),
            "no_top5": net.sort_values().iloc[:-5].mean(), "years": net.groupby(t.day.dt.year).agg(["size", "mean"]).round(4).values.tolist()}


def account(t, frames, market, cost, start=100000.0):
    """حساب واحد: 20% لكل سهم، خمسة أسهم، نصف الحجم في السوق الضعيف وبعد 3 خسائر، وأسبوع راحة بعد 6."""
    cash, held, curve, streak, rest = start, [], [], 0, None
    px = pd.DataFrame({c: frames[c].Close for c in t.code.unique()}).reindex(market.index).ffill()
    by, taken, eq = dict(list(t.groupby("day"))), 0, start
    for day in market.index[market.index >= t.day.min()]:
        for x in [x for x in held if x["out"] < day]:       # نقد البيع يُستخدم من الجلسة التالية
            held.remove(x); cash += x["v"] * (1 + x["r"])
        for r in by.get(day, pd.DataFrame()).itertuples():
            if len(held) >= SLOTS or (rest is not None and day < rest):
                continue
            v = min(eq * SIZE * r.state * (.5 if streak >= 3 else 1), cash)
            if v < 1000:
                continue
            cash -= v; taken += 1
            held.append({"out": r.out, "v": v, "r": r.gross - cost, "c": r.code, "p": r.px, "seen": False})
        for x in held:
            if x["out"] == day and not x["seen"]:
                x["seen"] = True
                streak = streak + 1 if x["r"] <= 0 else 0
                if streak and streak % 6 == 0:
                    rest = day + pd.Timedelta(days=7)
        eq = cash + sum(x["v"] * (1 + x["r"] if x["out"] <= day else px.at[day, x["c"]] / x["p"]) for x in held)
        curve.append(eq)
    s = pd.Series(curve)
    m = market.Close[market.index >= t.day.min()]
    return {"end": s.iloc[-1], "ret": s.iloc[-1] / start - 1, "dd": (s / s.cummax() - 1).min(), "taken": taken,
            "market": m.iloc[-1] / m.iloc[0] - 1, "market_dd": (m / m.cummax() - 1).min()}


def main():
    frames, market = data.load()
    pure = {c for c, k in opinions().items() if k == "نقية"}
    frames = {c: d for c, d in frames.items() if c in pure}
    lim = load_limits()
    cost, mv = 2 * (lim["fee_per_side"] + lim["slippage_per_side"]), lim["min_avg_value"]
    out = {"last": str(market.index[-1].date()), "stocks": len(frames), "cost": cost, "runs": {}}
    book = {
        "line": trades(frames, market, mv), "line_best": trades(frames, market, mv, tight_day=False),
        "close": trades(frames, market, mv, way="close"),
        "any": trades(frames, market, mv, pick=np.random.default_rng(7))}
    for name, rule in EXITS.items():                   # الدخول نفسه بقاعدة صاحب المشروع ومدة أطول وهدف أعلى
        book["line|" + name] = trades(frames, market, mv, exit_=rule)
        book["close|" + name] = trades(frames, market, mv, way="close", exit_=rule)
        book["any|" + name] = trades(frames, market, mv, exit_=rule, pick=np.random.default_rng(7))
    for k, t in book.items():
        out["runs"][k] = measure(t, cost)
        if k in ("line", "line_best", "close"):
            out["runs"][k]["account"] = account(t, frames, market, cost)
            out["runs"][k]["kinds"] = {q: measure(g, cost) for q, g in t.groupby("kind")}
            out["runs"][k]["why"] = t.why.value_counts().to_dict()
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=float)
    return out, book


if __name__ == "__main__":
    res, _ = main()
    print(res["stocks"], res["last"], res["cost"])
    for k, r in res["runs"].items():
        print(k, {a: (round(b, 4) if isinstance(b, float) else b) for a, b in r.items() if a != "kinds"})
        for q, g in r.get("kinds", {}).items():
            print("   ", q, g["n"], round(g.get("net", 0), 4), round(g.get("win", 0), 2))
