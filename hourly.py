# -*- coding: utf-8 -*-
"""إطار الساعة: شموع ساعة لـ ~سنتين من Yahoo (أطول تاريخاً من 15 دقيقة)، صفقات وهمية بالخطة نفسها."""
import numpy as np, pandas as pd
import config as C
import intraday as I

TZ = I.TZ
LOW_COST = getattr(C, "COST_PCT_LOW", 0.08)
HOLD_BARS = 10          # نحو يومين تداول
STOP_ATR, TARGET_ATR = 1.5, 2.5


def fetch_1h(codes, period="730d"):
    import yfinance as yf
    out = {}
    for k in range(0, len(codes), 30):
        chunk = codes[k:k + 30]
        raw = None
        for _ in range(2):
            try:
                raw = yf.download([c + ".SR" for c in chunk], period=period, interval="1h",
                                  group_by="ticker", auto_adjust=False, threads=True, progress=False)
                break
            except Exception as e:
                print("   إعادة محاولة:", str(e)[:70])
        if raw is None or raw.empty:
            continue
        for c in chunk:
            try:
                d = raw[c + ".SR"] if isinstance(raw.columns, pd.MultiIndex) else raw
                d = d[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Open", "Close"])
                if d.empty:
                    continue
                idx = d.index
                idx = idx.tz_convert(TZ) if idx.tz is not None else idx.tz_localize("UTC").tz_convert(TZ)
                d.index = idx.tz_localize(None)
                d = d.between_time("09:30", "14:59")
                if len(d) > 100:
                    out[c] = d
            except KeyError:
                pass
    return out


def add_ind(b):
    d = b.copy()
    d["EMA20"] = d.Close.ewm(span=20, adjust=False).mean()
    d["EMA50"] = d.Close.ewm(span=50, adjust=False).mean()
    pc = d.Close.shift()
    tr = pd.concat([d.High - d.Low, (d.High - pc).abs(), (d.Low - pc).abs()], axis=1).max(axis=1)
    d["ATR"] = I.wilder(tr, 14)
    d["RVOL"] = d.Volume / d.Volume.rolling(20).mean().shift(1)
    d["H20"] = d.High.rolling(20).max().shift(1)
    delta = d.Close.diff()
    rs = I.wilder(delta.clip(lower=0), 2) / I.wilder((-delta).clip(lower=0), 2)
    d["RSI2"] = 100 - 100 / (1 + rs)
    d["DAY"] = d.index.normalize()
    up, dn = d.High.diff(), -d.Low.diff()
    pdm = up.where((up > dn) & (up > 0), 0.0); mdm = dn.where((dn > up) & (dn > 0), 0.0)
    d["PDI"] = 100 * I.wilder(pdm, 14) / d["ATR"]; d["MDI"] = 100 * I.wilder(mdm, 14) / d["ATR"]
    dx = 100 * (d.PDI - d.MDI).abs() / (d.PDI + d.MDI)
    d["ADX"] = I.wilder(dx.fillna(0), 14)
    return d


HSTRAT = {
    "h_grail": {
        "name": "الكأس المقدسة لراشكي (ساعة)", "delay": 1,
        "rule": "ليندا راشكي: اتجاه قوي (ADX فوق 30 و+DI فوق -DI) ثم تصحيح يلمس المتوسط الأسي 20 على شموع الساعة، والشمعة تغلق فوقه.",
        "fn": lambda d: (d.ADX > 30) & (d.PDI > d.MDI) & (d.Low <= d.EMA20) & (d.Close > d.EMA20),
    },
    "h_ema": {
        "name": "تقاطع المتوسطين 20/50 (ساعة)", "delay": 1,
        "rule": "يعبر المتوسط الأسي 20 فوق المتوسط 50 على شموع الساعة والسعر فوق المتوسطين. يدخل في افتتاح الشمعة التالية.",
        "fn": lambda d: (d.EMA20 > d.EMA50) & (d.EMA20.shift(1) <= d.EMA50.shift(1)) & (d.Close > d.EMA50),
    },
    "h_break": {
        "name": "اختراق قمة 20 ساعة بحجم", "delay": 1,
        "rule": "يغلق السعر فوق أعلى قمة لآخر 20 شمعة ساعة بحجم 1.5 ضعف المعتاد والسعر فوق المتوسط 50.",
        "fn": lambda d: (d.Close > d.H20) & (d.RVOL >= 1.5) & (d.Close > d.EMA50),
    },
    "h_pull": {
        "name": "ارتداد RSI2 في اتجاه صاعد (ساعة)", "delay": 1,
        "rule": "تشبّع بيع قصير (RSI بفترة 2 تحت 10) والسعر فوق المتوسط 50 وهو أعلى من قبل 10 شموع.",
        "fn": lambda d: (d.RSI2 < 10) & (d.Close > d.EMA50) & (d.EMA50 > d.EMA50.shift(10)),
    },
    "h_trend": {
        "name": "عودة فوق المتوسط 20 في اتجاه صاعد", "delay": 1,
        "rule": "المتوسط 20 فوق 50، والسعر كان تحت المتوسط 20 ثم أغلق فوقه بشمعة صاعدة.",
        "fn": lambda d: (d.EMA20 > d.EMA50) & (d.Close.shift(1) < d.EMA20.shift(1)) & (d.Close > d.EMA20) & (d.Close > d.Open),
    },
}


def _trade(d, i, arr, cost):
    o, h, l, c, atr = arr
    j = i + 1
    n = len(o)
    if j >= n or not (atr[i] > 0):
        return None
    entry = o[j]
    stop, tgt = entry - STOP_ATR * atr[i], entry + TARGET_ATR * atr[i]
    risk = entry - stop
    last = min(n - 1, j + HOLD_BARS - 1)
    for k in range(j, last + 1):
        if l[k] <= stop:
            px, why = stop, "stop"; break
        if h[k] >= tgt:
            px, why = tgt, "target"; break
    else:
        k, px, why = last, c[last], "time"
    R = (px - entry) / risk - (cost / 100 * entry) / risk
    return {"entry": entry, "exit": px, "ret": (px / entry - 1) * 100 - cost, "R": R,
            "Rlow": (px - entry) / risk - (LOW_COST / 100 * entry) / risk,
            "retlow": (px / entry - 1) * 100 - LOW_COST, "reason": why, "entry_i": j, "exit_i": k}


def backtest(d, sig, code, key):
    arr = (d.Open.values, d.High.values, d.Low.values, d.Close.values, d.ATR.values)
    out, busy = [], -1
    for i in np.flatnonzero(sig.values):
        if i <= busy or i < 60:
            continue
        r = _trade(d, i, arr, C.COST_PCT)
        if r is None:
            continue
        busy = r["exit_i"]
        r.update(code=code, key=key, date=d.index[r["entry_i"]].normalize(), time=d.index[r["entry_i"]].strftime("%H:%M"))
        out.append(r)
    return out


def baseline(d, code):
    arr = (d.Open.values, d.High.values, d.Low.values, d.Close.values, d.ATR.values)
    out = []
    for i in range(60, len(d) - 2, 12):
        r = _trade(d, i, arr, C.COST_PCT)
        if r:
            r.update(code=code, key="base", date=d.index[i].normalize())
            out.append(r)
    return out


def run(frames1h, names, stats_fn, verdict_fn):
    frames = {c: add_ind(d) for c, d in frames1h.items() if len(d) > 100}
    if not frames:
        return None
    days = sorted(set().union(*[set(d["DAY"].unique()) for d in frames.values()]))
    split = days[int(len(days) * C.TRAIN_SPLIT)]
    live0 = pd.Timestamp(I.LIVE_START)
    res, allt = {}, []
    for key, s in HSTRAT.items():
        tr = []
        for c, d in frames.items():
            tr += backtest(d, s["fn"](d).fillna(False), c, key)
        tr.sort(key=lambda t: (t["date"], t["time"]))
        IS = stats_fn([t for t in tr if t["date"] < split])
        oos_tr = [t for t in tr if t["date"] >= split]
        OOS = stats_fn(oos_tr)
        LIVE = stats_fn([t for t in tr if t["date"] >= live0])
        low = stats_fn([dict(t, R=t["Rlow"], ret=t["retlow"]) for t in oos_tr])
        res[key] = {"is": IS, "oos": OOS, "live": LIVE, "oos_low": low, "verdict": verdict_fn(IS, OOS),
                    "curve": list(zip([t["date"] for t in tr], np.cumsum([t["R"] for t in tr]))), "n": len(tr)}
        allt += tr
        print(f"  ▸ ساعة — {s['name']}: اختبار {OOS['n']} صفقة، إصابة {OOS['win']:.0f}%، "
              f"متوسط {OOS['expR']:+.2f}R (بتكلفة {LOW_COST}%: {low['expR']:+.2f}R) → {res[key]['verdict'][1]}")
    bl = []
    for c, d in frames.items():
        bl += [t for t in baseline(d, c) if t["date"] >= split]
    allt.sort(key=lambda t: (t["date"], t["time"]), reverse=True)
    first, last = days[0], days[-1]
    return {"res": res, "base": stats_fn(bl), "split": split, "days": len(days), "first": first, "last": last,
            "nstocks": len(frames), "recent": allt[:40], "live0": live0, "names": names,
            "nlive": len([t for t in allt if t["date"] >= live0]), "strats": HSTRAT, "low": LOW_COST,
            "headtxt": (f'<p class="lead">شموع ساعة لـ {len(frames)} سهماً لمدة {len(days)} يوم تداول تقريباً. الدخول في افتتاح الشمعة '
                        f'التالية، وقف 1.5×ATR وهدف 2.5×ATR أو الخروج بعد 10 شموع (نحو يومين)، وتكلفة {C.COST_PCT}% '
                        f'(ويظهر صف إضافي بتكلفة {LOW_COST}% لو كانت عمولتك مخفّضة). المنطقة «حي» تبدأ من {I.LIVE_START}.</p>')}
