# -*- coding: utf-8 -*-
"""
طبقة اللحظي — شموع 5 دقائق من Yahoo (متأخرة ~15 دقيقة) تُجمَّع إلى 15 دقيقة.
المؤشرات مسجّلة قبل الاختبار (لا ضبط بعد رؤية النتائج) ومستوحاة مما يستخدمه المضاربون:
  اختراق أول 15 دقيقة (ORB) مع حجم وVWAP، اتجاه VWAP، ارتداد إلى VWAP،
  اختراق بحجم، RSI يومين، وزخم أول نصف ساعة (Gao وآخرون 2018).
الصفقات وهمية: يُحتسب تأخر 15 دقيقة (الدخول بعد شمعتين من إشارة الشمعة) والتكلفة،
والخروج في اليوم نفسه (وقف 1×ATR، هدف 1.5×ATR، أو إغلاق الجلسة).
"""
import os, glob, math, datetime as dt
import numpy as np
import pandas as pd
import config as C

BASE = os.path.dirname(os.path.abspath(__file__))
IDIR = os.path.join(BASE, "data", "intraday")
TZ = "Asia/Riyadh"
STOP_ATR, TARGET_ATR = 1.0, 1.5
LIVE_START = getattr(C, "INTRA_LIVE_START", "2026-12-10")
M = lambda h, m=0: h * 60 + m   # دقائق منذ منتصف الليل


# ------------------------------------------------------------ البيانات
def fetch_5m(codes, period="60d"):
    import yfinance as yf
    out = {}
    for k in range(0, len(codes), 30):
        chunk = codes[k:k + 30]
        raw = None
        for _ in range(2):
            try:
                raw = yf.download([c + ".SR" for c in chunk], period=period, interval="5m",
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
                d.index = idx.tz_localize(None)          # توقيت الرياض بلا منطقة
                out[c] = d
            except KeyError:
                pass
    return out


def store(frames):
    """يحفظ كل يوم في ملف واحد مضغوط (data/intraday/التاريخ.csv.gz) لنبني أرشيفنا بأنفسنا."""
    if not frames:
        return 0
    os.makedirs(IDIR, exist_ok=True)
    parts = []
    for c, d in frames.items():
        x = d.copy(); x["code"] = c; x["ts"] = x.index
        parts.append(x)
    big = pd.concat(parts)
    big["date"] = big["ts"].dt.strftime("%Y-%m-%d")
    dates = sorted(big["date"].unique())
    written = 0
    for ds in dates:
        p = os.path.join(IDIR, ds + ".csv.gz")
        if os.path.exists(p) and ds not in dates[-2:]:
            continue                                     # الأيام القديمة محفوظة، نُحدّث آخر يومين فقط
        g = big[big["date"] == ds][["code", "ts", "Open", "High", "Low", "Close", "Volume"]].copy()
        g["ts"] = g["ts"].dt.strftime("%Y-%m-%d %H:%M")
        g["Volume"] = g["Volume"].fillna(0).astype("int64")
        g.to_csv(p, index=False, compression="gzip", float_format="%.4f")
        written += 1
    return written


def load_store():
    parts = [pd.read_csv(p, dtype={"code": str}) for p in sorted(glob.glob(os.path.join(IDIR, "*.csv.gz")))]
    if not parts:
        return {}
    big = pd.concat(parts)
    big["ts"] = pd.to_datetime(big["ts"])
    out = {}
    for c, g in big.groupby("code"):
        out[str(c)] = g.drop_duplicates("ts").set_index("ts").sort_index()[["Open", "High", "Low", "Close", "Volume"]]
    return out


def demo_frames(codes, days=60, seed=7):
    """بيانات تجريبية لمعاينة الواجهة فقط."""
    rng = np.random.default_rng(seed)
    out = {}
    all_days = pd.bdate_range(end="2026-12-08", periods=days * 2)
    all_days = [d for d in all_days if d.weekday() not in (4, 5)][-days:]    # الجمعة والسبت عطلة
    for k, c in enumerate(codes):
        px = 20 + k * 1.3
        rows = []
        for d in all_days:
            t = pd.date_range(d + pd.Timedelta(hours=10), d + pd.Timedelta(hours=14, minutes=55), freq="5min")
            r = rng.normal(0, 0.0012, len(t)); vol = rng.lognormal(10, 0.5, len(t)) * (1 + 2 * np.abs(r) / 0.0012)
            vol *= 1 + 1.5 * np.exp(-np.arange(len(t)) / 6)
            cl = px * np.exp(np.cumsum(r)); op = np.r_[px, cl[:-1]]
            hi = np.maximum(op, cl) * (1 + np.abs(rng.normal(0, 0.0005, len(t))))
            lo = np.minimum(op, cl) * (1 - np.abs(rng.normal(0, 0.0005, len(t))))
            rows.append(pd.DataFrame({"Open": op, "High": hi, "Low": lo, "Close": cl, "Volume": vol.astype(int)}, index=t))
            px = cl[-1]
        out[c] = pd.concat(rows)
    return out


# ------------------------------------------------------------ المؤشرات
def to_15m(d, complete_until=None):
    r = d.resample("15min").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
    r = r.dropna(subset=["Open"]).between_time("10:00", "14:59")
    if complete_until is not None:                       # استبعاد الشمعة غير المكتملة (للصفحة الحيّة)
        r = r[r.index + pd.Timedelta(minutes=15) <= complete_until + pd.Timedelta(minutes=5)]
    return r


def wilder(s, n):
    return s.ewm(alpha=1 / n, adjust=False).mean()


def add_ind(b):
    d = b.copy()
    day = d.index.normalize()
    tp = (d.High + d.Low + d.Close) / 3
    vol = d.Volume.replace(0, np.nan)
    d["VWAP"] = ((tp * d.Volume).groupby(day).cumsum() / d.Volume.groupby(day).cumsum().replace(0, np.nan)).fillna(d.Close)
    d["EMA50"] = d.Close.ewm(span=50, adjust=False).mean()
    pc = d.Close.shift()
    tr = pd.concat([d.High - d.Low, (d.High - pc).abs(), (d.Low - pc).abs()], axis=1).max(axis=1)
    d["ATR"] = wilder(tr, 14)
    d["RVOL"] = d.Volume / d.Volume.rolling(20).mean().shift(1)
    d["H20"] = d.High.rolling(20).max().shift(1)
    g = d.groupby(day)
    d["nb"] = g.cumcount()
    d["ORH"] = g.High.transform("first")
    d["ORL"] = g.Low.transform("first")
    delta = d.Close.diff()
    rs = wilder(delta.clip(lower=0), 2) / wilder((-delta).clip(lower=0), 2)
    d["RSI2"] = 100 - 100 / (1 + rs)
    last_by_day = g.Close.last()
    d["PDC"] = pd.Series(day, index=d.index).map(last_by_day.shift(1))
    c2 = d.Close.where(d.nb == 1)
    d["RET30"] = c2.groupby(day).transform("max") / d["PDC"] - 1
    rng_by_day = g.High.max() - g.Low.min()
    d["PDR"] = pd.Series(day, index=d.index).map(rng_by_day.shift(1))     # مدى أمس
    d["DOPEN"] = g.Open.transform("first")
    d["TOD"] = d.index.hour * 60 + d.index.minute
    d["DAY"] = day
    return d


ISTRAT = {
    "orb": {
        "name": "اختراق أول 15 دقيقة (ORB — توبي كرابل)", "delay": 1,
        "rule": "يغلق السهم فوق أعلى سعر في أول شمعة 15 دقيقة من الجلسة، قبل الظهر، وحجم الشمعة 1.5 ضعف المعتاد، والسعر فوق VWAP.",
        "fn": lambda d: (d.nb >= 1) & (d.TOD <= M(12)) & (d.Close > d.ORH) & (d.Close.shift(1) <= d.ORH)
                        & (d.RVOL >= 1.5) & (d.Close > d.VWAP),
    },
    "vwaptrend": {
        "name": "عبور VWAP في اتجاه صاعد", "delay": 1,
        "rule": "يغلق السعر فوق متوسط السعر المرجّح بالحجم VWAP بعد أن كان تحته، والسعر فوق المتوسط الأسي 50 على إطار 15 دقيقة.",
        "fn": lambda d: (d.nb >= 2) & (d.Close > d.VWAP) & (d.Close.shift(1) <= d.VWAP.shift(1)) & (d.Close > d.EMA50)
                        & (d.TOD >= M(10, 30)) & (d.TOD <= M(13, 30)),
    },
    "vwappull": {
        "name": "ارتداد من VWAP", "delay": 1,
        "rule": "لامست الشمعة السابقة VWAP وأغلقت الحالية فوقه بشمعة صاعدة، وVWAP صاعد، والسعر فوق المتوسط الأسي 50.",
        "fn": lambda d: (d.nb >= 3) & (d.Low.shift(1) <= d.VWAP.shift(1)) & (d.Close > d.VWAP) & (d.Close > d.Open)
                        & (d.Close > d.EMA50) & (d.VWAP > d.VWAP.shift(3)) & (d.TOD <= M(13, 30)),
    },
    "volbreak": {
        "name": "اختراق قمة 20 شمعة بحجم", "delay": 1,
        "rule": "يغلق السعر فوق أعلى قمة لآخر 20 شمعة، وحجم الشمعة ضعف المعتاد، والسعر فوق VWAP.",
        "fn": lambda d: (d.nb >= 2) & (d.Close > d.H20) & (d.RVOL >= 2) & (d.Close > d.VWAP)
                        & (d.TOD >= M(10, 30)) & (d.TOD <= M(13, 30)),
    },
    "rsi2i": {
        "name": "RSI يومين اللحظي", "delay": 1,
        "rule": "تشبّع بيع قصير (RSI بفترة 2 تحت 10) والسعر فوق المتوسط الأسي 50: ارتداد داخل اتجاه صاعد.",
        "fn": lambda d: (d.nb >= 3) & (d.Close > d.EMA50) & (d.RSI2 < 10) & (d.TOD <= M(13, 30)),
    },
    "lwvb": {
        "name": "اختراق التذبذب (لاري ويليامز)", "delay": 1,
        "rule": "لاري ويليامز (بطل كأس العالم للتداول 1987): يغلق السعر فوق افتتاح اليوم + 60% من مدى أمس، قبل الظهر، وفوق VWAP.",
        "fn": lambda d: (d.nb >= 1) & (d.TOD <= M(12)) & (d.Close > d.DOPEN + 0.6 * d.PDR)
                        & (d.Close.shift(1) <= d.DOPEN + 0.6 * d.PDR) & (d.Close > d.VWAP),
    },
    "ihm": {
        "name": "زخم أول نصف ساعة", "delay": 0,
        "rule": "إن ارتفع السهم أكثر من 0.5% في أول نصف ساعة عن إغلاق أمس وبقي فوق VWAP، يُشترى في آخر نصف ساعة ويُباع عند الإغلاق. مستوحى من دراسة Gao وآخرين (2018).",
        "fn": lambda d: (d.TOD == M(14, 15)) & (d.RET30 > 0.005) & (d.Close > d.VWAP),
    },
}


# ------------------------------------------------------------ المحاكاة
def simulate_i(d, i, delay, arr):
    o, h, l, c, day, tod, atr = arr
    j = i + 1 + delay
    n = len(o)
    if j >= n or day[j] != day[i]:
        return None
    late = M(14, 30) if delay == 0 else M(14, 0)
    if tod[j] > late:
        return None
    a = atr[i]
    if not (a > 0):
        return None
    entry = o[j]
    stop, tgt = entry - STOP_ATR * a, entry + TARGET_ATR * a
    risk = entry - stop
    for k in range(j, n):
        if day[k] != day[i]:
            break
        if l[k] <= stop:
            return _res(entry, stop, risk, "stop", j, k)
        if h[k] >= tgt:
            return _res(entry, tgt, risk, "target", j, k)
        if k + 1 >= n or day[k + 1] != day[i]:
            return _res(entry, c[k], risk, "time", j, k)
    return None


def _res(entry, px, risk, why, j, k):
    net = (px / entry - 1) * 100 - C.COST_PCT
    R = (px - entry) / risk - (C.COST_PCT / 100 * entry) / risk
    return {"entry": entry, "exit": px, "ret": net, "R": R, "reason": why, "entry_i": j, "exit_i": k}


def backtest_i(d, sig, code, key, delay):
    arr = (d.Open.values, d.High.values, d.Low.values, d.Close.values, d["DAY"].values, d.TOD.values, d.ATR.values)
    trades, busy, seen = [], -1, set()
    for i in np.flatnonzero(sig.values):
        if i <= busy or i < 30:
            continue
        dayi = arr[4][i]
        if dayi in seen:
            continue
        r = simulate_i(d, i, delay, arr)
        if r is None:
            continue
        seen.add(dayi); busy = r["exit_i"]
        r.update(code=code, key=key, date=pd.Timestamp(dayi), time=d.index[r["entry_i"]].strftime("%H:%M"))
        trades.append(r)
    return trades


def baseline_i(d, code):
    """معيار عشوائي: الدخول كل 6 شموع بلا مؤشر وبالخطة نفسها."""
    arr = (d.Open.values, d.High.values, d.Low.values, d.Close.values, d["DAY"].values, d.TOD.values, d.ATR.values)
    out = []
    for i in range(30, len(d) - 3, 6):
        if not (M(10, 30) <= arr[5][i] <= M(13, 30)):
            continue
        r = simulate_i(d, i, 1, arr)
        if r:
            r.update(code=code, key="base", date=pd.Timestamp(arr[4][i]))
            out.append(r)
    return out


# ------------------------------------------------------------ التشغيل
def run(frames5, names, stats_fn, verdict_fn):
    """frames5: code -> شموع 5 دقائق. يعيد نتائج الاختبار والسجل الوهمي."""
    frames = {}
    for c, d in frames5.items():
        try:
            b = to_15m(d)
            if len(b) >= 100:
                frames[c] = add_ind(b)
        except Exception as e:
            print(f"  ✗ لحظي {c}: {e}")
    if not frames:
        return None
    days = sorted(set().union(*[set(d["DAY"].unique()) for d in frames.values()]))
    split = days[int(len(days) * C.TRAIN_SPLIT)]
    live0 = pd.Timestamp(LIVE_START)
    # سوق اليوم: متوسط تغيّر الأسهم عن إغلاق أمس عند كل شمعة (وزن متساوٍ)
    mk = pd.concat([(d.Close / d.PDC - 1).rename(c) for c, d in frames.items()], axis=1).clip(-0.1, 0.1).mean(axis=1)
    res, allt = {}, []
    for key, s in ISTRAT.items():
        tr, trm = [], []
        for c, d in frames.items():
            sg = s["fn"](d).fillna(False)
            tr += backtest_i(d, sg, c, key, s["delay"])
            mm = (mk.reindex(d.index).fillna(0) > 0)
            trm += backtest_i(d, sg & mm, c, key, s["delay"])
        tr.sort(key=lambda t: (t["date"], t["time"]))
        IS = stats_fn([t for t in tr if t["date"] < split])
        OOS = stats_fn([t for t in tr if t["date"] >= split])
        LIVE = stats_fn([t for t in tr if t["date"] >= live0])
        OOSM = stats_fn([x for x in trm if x["date"] >= split])
        res[key] = {"is": IS, "oos": OOS, "live": LIVE, "oos_mk": OOSM, "verdict": verdict_fn(IS, OOS),
                    "curve": list(zip([t["date"] for t in tr], np.cumsum([t["R"] for t in tr]))), "n": len(tr)}
        allt += tr
        print(f"  ▸ لحظي — {s['name']}: اختبار {OOS['n']} صفقة، إصابة {OOS['win']:.0f}%، "
              f"متوسط {OOS['expR']:+.2f}R (بشرط سوق اليوم صاعد: {OOSM['n']} صفقة، {OOSM['expR']:+.2f}R) → {res[key]['verdict'][1]}")
    bl = []
    for c, d in frames.items():
        bl += [t for t in baseline_i(d, c) if t["date"] >= split]
    allt.sort(key=lambda t: (t["date"], t["time"]), reverse=True)
    return {"res": res, "base": stats_fn(bl), "split": split, "days": len(days), "first": days[0], "last": days[-1],
            "nstocks": len(frames), "recent": allt[:40], "live0": live0, "names": names,
            "nlive": len([t for t in allt if t["date"] >= live0])}


# ------------------------------------------------------------ العرض
def render(X, H):
    """H: دوال التنسيق من lab (fmt, sgn, bd, svg, why)."""
    fmt, sgn, bd, svg, why = H["fmt"], H["sgn"], H["bd"], H["svg"], H["why"]
    STR = X.get("strats", ISTRAT) if X else ISTRAT
    if not X:
        return '<div class="empty big">لا توجد بيانات لحظية بعد. تُجمَّع شموع 5 دقائق من Yahoo كل يوم بعد الإغلاق.</div>'
    head = X.get("headtxt") or (f'<p class="lead">شموع 15 دقيقة لـ {X["nstocks"]} سهماً، من {bd(str(X["first"].date()))} إلى {bd(str(X["last"].date()))} '
            f'({X["days"]} يوماً). الاختبار: دخول بعد شمعتين من الإشارة (تأخر 15 دقيقة)، وقف 1×ATR وهدف 1.5×ATR أو الإغلاق، '
            f'وتكلفة {C.COST_PCT}%. المنطقة «حي» تبدأ من {bd(str(X["live0"].date()))}: صفقات وهمية لم تكن معروفة وقت بناء المؤشرات.</p>')
    if X["days"] < 100:
        head += (f'<div class="mkt">⚠ البيانات اللحظية المتاحة {X["days"]} يوماً فقط، فصفقات الاختبار قليلة وأحكام «معتمد» تحتاج وقتاً. '
                 f'يتراكم الأرشيف يوماً بعد يوم.</div>')
    cards = ""
    order = sorted(X["res"], key=lambda k: (-{"ok": 2, "watch": 1, "bad": 0}[X["res"][k]["verdict"][0]], -X["res"][k]["oos"]["expR"]))
    for key in order:
        r, s = X["res"][key], STR[key]
        vcls, vtxt = r["verdict"]
        def col(st):
            return (f'<td>{st["n"]}</td><td>{st["win"]:.0f}%</td><td>{sgn(st["expR"], 2, "R")}</td>')
        cards += f'''<article class="strat-card {vcls}">
  <header><h3>{s["name"]}</h3><span class="badge {vcls}"><i></i>{vtxt}</span></header>
  <p class="rule">{s["rule"]}</p>
  <p class="why {vcls}">{why(vcls, r["is"], r["oos"])}</p>
  {svg(r["curve"], X["split"]) if r["curve"] else ""}
  <table class="tb"><thead><tr><th></th><th>صفقات</th><th>إصابة</th><th>متوسط R</th></tr></thead><tbody>
    <tr><td>بناء</td>{col(r["is"])}</tr><tr class="oos"><td>اختبار</td>{col(r["oos"])}</tr>
    <tr><td>حي (وهمي)</td>{col(r["live"])}</tr>{(f'<tr><td>اختبار بتكلفة {X["low"]}%</td>{col(r["oos_low"])}</tr>') if r.get("oos_low") else ""}{(f'<tr><td>اختبار بشرط سوق اليوم صاعد</td>{col(r["oos_mk"])}</tr>') if r.get("oos_mk") else ""}</tbody></table>
</article>'''
    b = X["base"]
    cards += f'<p class="lead">المعيار العشوائي (دخول بلا مؤشر بالخطة نفسها) في فترة الاختبار: متوسط {sgn(b["expR"], 2, "R")} على {b["n"]} صفقة. المؤشر لا يُعتدّ به إلا إن تفوّق عليه بوضوح.</p>'
    rows = ""
    for t in X["recent"]:
        live = "حي" if t["date"] >= X["live0"] else "تاريخي"
        cls = "pos" if t["R"] > 0 else "neg"
        rs = {"stop": "وقف", "target": "هدف", "time": "إغلاق"}[t["reason"]]
        rows += (f'<tr><td>{bd(str(t["date"].date()))} {bd(t["time"])}</td><td>{X["names"].get(t["code"], t["code"])}</td>'
                 f'<td>{STR[t["key"]]["name"]}</td><td>{bd(fmt(t["entry"]))}→{bd(fmt(t["exit"]))}</td>'
                 f'<td class="{cls}">{sgn(t["R"], 2, "R")}</td><td>{rs}</td><td class="mut">{live}</td></tr>')
    log = (f'<h2 class="sub">سجل الصفقات الوهمية (آخر {len(X["recent"])})</h2><div class="scroll"><table class="tb log"><thead><tr>'
           f'<th>الوقت</th><th>السهم</th><th>المؤشر</th><th>السعر</th><th>النتيجة</th><th>الخروج</th><th></th></tr></thead>'
           f'<tbody>{rows}</tbody></table></div>')
    return head + '<div class="grid">' + cards + '</div>'   # سجل الصفقات الطويل محذوف من العرض بطلب المستخدم؛ البيانات تبقى محسوبة


# ------------------------------------------------------------ الصفحة الحيّة (آخر شموع الجلسة)
def snapshot(frames5, names, codes_mine, verdicts):
    """يقيّم آخر شمعتين مكتملتين لكل سهم: ما الإشارات التي ظهرت الآن؟"""
    sigs, rows, last_ts = [], [], None
    for c, d in frames5.items():
        if d.empty:
            continue
        ts = d.index[-1]
        last_ts = ts if last_ts is None or ts > last_ts else last_ts
    if last_ts is None:
        return None
    for c, d in frames5.items():
        try:
            b = add_ind(to_15m(d, complete_until=d.index[-1]))
        except Exception:
            continue
        if len(b) < 40 or b["DAY"].iat[-1] != pd.Timestamp(last_ts).normalize():
            continue
        row = b.iloc[-1]
        if c in codes_mine:
            rows.append({"code": c, "name": names.get(c, c), "px": float(row.Close),
                         "chg": float(row.Close / row.PDC - 1) * 100 if row.PDC == row.PDC else None,
                         "rvol": float(row.RVOL) if row.RVOL == row.RVOL else None,
                         "vwap": float(row.Close / row.VWAP - 1) * 100,
                         "orb": bool(row.Close > row.ORH and row.nb >= 1), "t": b.index[-1].strftime("%H:%M")})
        today = (b["DAY"] == b["DAY"].iat[-1]).values
        for key, s in ISTRAT.items():
            f = s["fn"](b).fillna(False).values & today
            idx = np.flatnonzero(f)
            if len(idx) == 0:
                continue
            k = idx[-1]
            r2 = b.iloc[k]
            sigs.append({"code": c, "name": names.get(c, c), "key": key, "t": b.index[k].strftime("%H:%M"),
                         "t0": b.index[idx[0]].strftime("%H:%M"), "n": int(len(idx)),
                         "active": bool(k >= len(b) - 2), "px": float(r2.Close), "atr": float(r2.ATR),
                         "mine": c in codes_mine, "rvol": float(r2.RVOL) if r2.RVOL == r2.RVOL else None})
    return {"sigs": sigs, "rows": rows, "last": last_ts}
