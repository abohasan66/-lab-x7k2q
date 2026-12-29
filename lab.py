# -*- coding: utf-8 -*-
"""
مختبر الأسهم — اختبار مؤشرات المضاربة على السوق السعودي وقياس دقتها
التشغيل:   python lab.py          (بيانات حقيقية من Yahoo Finance)
           python lab.py --demo   (بيانات تجريبية لمعاينة التقرير فقط)
"""
import os, sys, json, math, datetime as dt
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE, "data")
DEMO = "--demo" in sys.argv
import intraday as I
import hourly as HR


def load_universe():
    """قائمة الماسح: الشركات النقية من دراسة المقاصد (ملف universe.csv)."""
    path = os.path.join(BASE, getattr(C, "UNIVERSE_FILE", "universe.csv"))
    if not os.path.exists(path):
        return []
    df = pd.read_csv(path, dtype={"code": str}, encoding="utf-8-sig")
    return [(r.code.strip(), r["name"].strip(), float(r.purif)) for _, r in df.iterrows()]

# ============================================================
# 1) البيانات
# ============================================================

def keep_newer(df, path):
    """أحياناً يحذف ياهو آخر جلسة ليلاً ثم يعيدها. نُبقي الجلسات الأحدث المحفوظة لدينا بدل ضياعها."""
    if not os.path.exists(path):
        return df
    old = pd.read_csv(path, index_col=0, parse_dates=True)
    last = df.index[-1]
    newer = old[old.index > last]
    if newer.empty or last not in old.index or (newer.index[-1] - last).days > 7:
        return df
    k = float(df["Close"].iloc[-1]) / float(old.loc[last, "Close"])      # توزيعات عُدّل بها التاريخ
    newer = newer[["Open", "High", "Low", "Close", "Volume"]].copy()
    newer[["Open", "High", "Low", "Close"]] *= k
    return pd.concat([df, newer])


def load_real(code, ticker=None, index=False):
    """يسحب الأسعار اليومية المعدّلة من Yahoo ويحفظ نسخة محلية؛ عند الفشل يستخدم النسخة المحفوظة."""
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, f"{code}.csv")
    try:
        import yfinance as yf
        df = yf.download(ticker or f"{code}.SR", period=f"{C.YEARS}y", interval="1d",
                         auto_adjust=True, progress=False, threads=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df[["Open", "High", "Low", "Close", "Volume"]].dropna()
        if not index:
            df = df[df["Volume"] > 0]
        if len(df) < 200:
            raise ValueError("بيانات غير كافية")
        df.index = pd.to_datetime(df.index).tz_localize(None)
        df = keep_newer(df, path)
        df.to_csv(path)
        return df, "live"
    except Exception as e:
        if os.path.exists(path):
            df = pd.read_csv(path, index_col=0, parse_dates=True)
            return df, "cache"
        print(f"  ✗ {code}: تعذّر السحب ({e})")
        return None, "fail"


def patch_daily(df, f5):
    """إذا تأخر ياهو في شمعة يوم مكتمل، نبنيها من شموع الـ 5 دقائق لنفس اليوم."""
    if f5 is None or f5.empty or df is None:
        return df, 0
    now = dt.datetime.utcnow() + dt.timedelta(hours=3)          # توقيت الرياض
    last = df.index[-1].normalize()
    x = f5[f5.index.normalize() > last]
    if x.empty:
        return df, 0
    rows = []
    for day, g in x.groupby(x.index.normalize()):
        if day.date() == now.date() and now.hour * 60 + now.minute < 15 * 60 + 20:
            continue                                                # اليوم لم يكتمل بعد
        rows.append(pd.Series({"Open": g.Open.iloc[0], "High": g.High.max(), "Low": g.Low.min(),
                               "Close": g.Close.iloc[-1], "Volume": g.Volume.sum()}, name=day))
    if not rows:
        return df, 0
    return pd.concat([df, pd.DataFrame(rows)]).sort_index(), len(rows)



def sahmk_tasi():
    """قيمة تاسي من «سهمك» (الباقة المجانية: متأخرة 15 دقيقة) وتُحفظ يومياً في data/tasi_sahmk.csv."""
    key = os.environ.get("SAHMK_API_KEY")
    if not key or DEMO:
        return None
    import json, urllib.request
    try:
        req = urllib.request.Request("https://api.sahmk.sa/api/v1/market/summary/?index=TASI",
                                     headers={"X-API-Key": key, "User-Agent": "stock-lab"})
        js = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
    except Exception as e:
        print("  ! سهمك: تعذّر جلب تاسي:", str(e)[:80]); return None
    val = js.get("index_value"); chg = js.get("index_change_percent")
    if val is None:
        print("  ! سهمك: رد غير متوقع، المفاتيح:", list(js)[:15]); return None
    now = dt.datetime.utcnow() + dt.timedelta(hours=3)
    day = str(js.get("updated_at") or "")[:10] or now.strftime("%Y-%m-%d")
    path = os.path.join(DATA_DIR, "tasi_sahmk.csv")
    h = pd.read_csv(path, index_col=0) if os.path.exists(path) else pd.DataFrame(columns=["Close", "chg"])
    mins = now.hour * 60 + now.minute
    trading = now.weekday() not in (4, 5)                      # الجمعة والسبت إجازة
    if trading and mins >= 15 * 60 + 20:
        label = f"إغلاق {('الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد')[now.weekday()]} {now.strftime('%Y-%m-%d')}"
        h.loc[now.strftime("%Y-%m-%d")] = [float(val), float(chg) if chg is not None else np.nan]   # يُحفظ بعد الإغلاق فقط
        h.sort_index().to_csv(path)
    elif trading and mins >= 10 * 60 + 15:
        label = "أثناء الجلسة · متأخر 15 دقيقة"
    else:
        label = "إغلاق آخر جلسة"
    print(f"  ✓ سهمك: تاسي {float(val):,.2f} ({chg}%) — أرشيفنا {len(h)} يوماً")
    print("  ℹ حقول ملخص السوق:", {k: (v if not isinstance(v, (list, dict)) else type(v).__name__) for k, v in js.items()})
    pts = js.get("index_change")
    try:
        pts = float(pts)
    except Exception:
        pts = None
    if pts is None and chg is not None:
        try:
            pts = float(val) - float(val) / (1 + float(chg) / 100)      # من النسبة: القيمة − الإغلاق السابق
        except Exception:
            pts = None
    return {"value": float(val), "chg": chg, "pts": pts, "date": day, "label": label, "n": len(h), "hist": h["Close"].astype(float), "raw": js}



def sahmk_movers(limit=7):
    """قوائم السوق من «سهمك» (مجانية): الأكثر ارتفاعاً وانخفاضاً وحجماً وقيمة."""
    key = os.environ.get("SAHMK_API_KEY")
    if not key or DEMO:
        return None
    import json, urllib.request
    out = {}
    for k in ("gainers", "losers", "volume", "value"):
        try:
            req = urllib.request.Request(f"https://api.sahmk.sa/api/v1/market/{k}/?limit=20&index=TASI",
                                         headers={"X-API-Key": key, "User-Agent": "stock-lab"})
            js = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
            lst = js.get(k) or next((v for v in js.values() if isinstance(v, list)), [])
            # الشركات فقط: تُحذف صناديق الريت والصناديق المتداولة
            lst = [r for r in lst if not any(w in str(r.get("name", "")) for w in ("صندوق", "ريت"))
                   and "reit" not in str(r.get("name_en", "")).lower() and "fund" not in str(r.get("name_en", "")).lower()]
            out[k] = lst[:limit]
            if lst and k in ("volume", "value"):
                print(f"  ✓ سهمك {k}: الحقول {list(lst[0])[:12]}")
        except Exception as e:
            print(f"  ! سهمك {k}:", str(e)[:80])
    print(f"  ✓ سهمك: قوائم السوق {', '.join(f'{k}={len(v)}' for k, v in out.items())}")
    return out or None


def movers_from_frames(frames, names, limit=7):
    """بديل «سهمك»: أعلى الأسهم من بياناتنا اليومية (آخر جلسة)."""
    rows = []
    last = max((d.index[-1] for d in frames.values() if len(d)), default=None)
    for c, d in frames.items():
        if len(d) < 2 or d.index[-1] != last or c not in names:
            continue
        px, pv = float(d.Close.iat[-1]), float(d.Close.iat[-2])
        if pv <= 0:
            continue
        rows.append({"symbol": c, "name": names[c], "price": px, "change_percent": (px / pv - 1) * 100,
                     "volume": float(d.Volume.iat[-1]), "value": px * float(d.Volume.iat[-1])})
    if not rows:
        return None
    return {"gainers": sorted(rows, key=lambda r: -r["change_percent"])[:limit],
            "losers": sorted(rows, key=lambda r: r["change_percent"])[:limit],
            "volume": sorted(rows, key=lambda r: -r["volume"])[:limit],
            "value": sorted(rows, key=lambda r: -r["value"])[:limit]}


def short_names():
    """الاسم المختصر لكل رمز: قائمتي، ثم القائمة النقية، ثم short_names.csv لبقية السوق الرئيسية."""
    here = os.path.dirname(os.path.abspath(__file__))
    out = {}
    for f in ("short_names.csv", C.UNIVERSE_FILE):
        p = os.path.join(here, f)
        if os.path.exists(p):
            x = pd.read_csv(p, dtype={"code": str}, encoding="utf-8-sig")
            out.update({c.strip(): n.strip() for c, n in zip(x["code"], x["name"])})
    out.update(dict(C.WATCHLIST))
    return out


def movers_html(mv, sk, mkt, uni_codes, mine, asof=None, src=None):
    if not sk and not mv:
        return ""
    def tag(c):
        return '<i class="t me">قائمتي</i>' if c in mine else ('<i class="t mq">مقاصد</i>' if c in uni_codes else '')
    def num(x):
        try: return float(x)
        except Exception: return None
    from html import escape
    short = short_names()
    def label(c, full):
        # سهم جديد ليس في ملفاتنا: نختصر الاسم الرسمي بحذف «شركة» وما بعد الشرطة
        return escape(short.get(c) or str(full).split(" - ")[0].removeprefix("شركة ").strip() or c)
    h = ""
    if sk:
        ch = num(sk["chg"]); cls = "pos" if (ch or 0) >= 0 else "neg"
        st = ""
        if mkt is not None:
            st = '<span class="st ok">فوق متوسط 50</span>' if mkt["ok"] else '<span class="st bad">تحت متوسط 50</span>'
        pts = num(sk.get("pts"))
        raw = sk.get("raw") or {}
        extra = ""
        br = sk.get("br")
        if raw.get("advancing") is not None:                      # أرقام السوق كله من «سهمك»
            br = {"up": int(raw["advancing"]), "down": int(raw.get("declining") or 0), "flat": int(raw.get("unchanged") or 0)}
        if br:
            extra += f'<span class="ex"><small>الصاعدة</small><b class="pos">{br["up"]}</b></span><span class="ex"><small>الهابطة</small><b class="neg">{br["down"]}</b></span><span class="ex"><small>بلا تغيّر</small><b>{br["flat"]}</b></span>'
        tv = num(raw.get("value")); vol = num(raw.get("total_volume"))
        if tv:
            extra += f'<span class="ex"><small>قيمة التداول</small><b>{tv/1e9:,.2f} مليار ﷼</b></span>'
        if vol:
            extra += f'<span class="ex"><small>حجم التداول</small><b>{vol/1e6:,.0f} مليون سهم</b></span>'
        chg_html = ""
        if pts is not None or ch is not None:
            chg_html = (f'<span class="c {cls}"><b class="pt">{"" if pts is None else f"{pts:+,.2f}"}</b>'
                        f'{"" if ch is None else f" <i>({ch:+.2f}%)</i>"}</span>')
        h += (f'<div class="tasi"><div><small>تاسي · {sk.get("label") or bd(sk["date"])}</small><span class="v">{fmt(sk["value"]) if sk.get("value") else ""}</span>'
              f'{chg_html}</div>{st}</div>'
              + (f'<div class="tex">{extra}</div>' if extra else ""))
    if mv:
        tabs = [("gainers", "الأكثر ارتفاعاً", "التغيّر %"), ("losers", "الأكثر انخفاضاً", "التغيّر %"),
                ("volume", "الحجم", "الحجم (مليون سهم)"), ("value", "القيمة", "القيمة (مليون ﷼)")]
        chips, tables = "", ""
        first = True
        for k, lbl, hdr in tabs:
            rows = mv.get(k) or []
            if not rows:
                continue
            tr = ""
            for i, r in enumerate(rows, 1):
                c = str(r.get("symbol", "")); chg = num(r.get("change_percent"))
                if k == "volume":
                    last = num(r.get("volume")); last = "—" if last is None else f"{last/1e6:,.1f}"; lc = ""
                elif k == "value":
                    last = num(r.get("value") or r.get("traded_value") or r.get("turnover"))
                    last = "—" if last is None else f"{last/1e6:,.0f}"; lc = ""
                else:
                    last = "—" if chg is None else f"{chg:+.2f}%"; lc = "pos" if (chg or 0) > 0 else ("neg" if (chg or 0) < 0 else "")
                px = num(r.get("price"))
                tr += (f'<tr><td><span class="rk r{i}">{i}</span></td><td class="nm"><b>{label(c, r.get("name", c))}</b><small>{c}{tag(c)}</small></td>'
                       f'<td class="px">{"—" if px is None else fmt(px)}</td><td class="lst {lc}">{last}</td></tr>')
            chips += f'<button class="{"on" if first else ""}" data-m="{k}">{lbl}</button>'
            tables += (f'<table class="mvt{" on" if first else ""}" id="m-{k}"><thead><tr><th></th><th>الرمز</th><th>السعر</th><th>{hdr}</th></tr></thead>'
                       f'<tbody>{tr}</tbody></table>')
            first = False
        if chips:
            h += (f'<div class="mvb"><h3>أعلى الأسهم</h3><div class="chips">{chips}</div>{tables}'
                  f'<p class="note">المصدر: {src or "«سهمك»"} · متأخر 15 دقيقة · حُدِّث {asof or "مع آخر تشغيل للمختبر"}</p></div>')
    return f'<div class="mk">{h}</div>'


def load_demo(code, seed):
    """بيانات تجريبية مولّدة — لمعاينة التصميم فقط، لا تمثل أي سهم حقيقي."""
    rng = np.random.default_rng(seed)
    days = pd.bdate_range(end=pd.Timestamp("2026-12-08"), periods=C.YEARS * 250,
                          freq="C", weekmask="Sun Mon Tue Wed Thu")
    n = len(days)
    regime = np.repeat(rng.normal(0.0004, 0.0012, n // 60 + 1), 60)[:n]
    vol = 0.012 + 0.008 * np.abs(np.sin(np.arange(n) / 90 + seed))
    r = regime + rng.normal(0, 1, n) * vol
    close = 20 + seed * 3 + 0
    close = (20 + seed * 3) * np.exp(np.cumsum(r))
    opn = close * np.exp(rng.normal(0, vol * 0.4))
    high = np.maximum(opn, close) * np.exp(np.abs(rng.normal(0, vol * 0.6)))
    low = np.minimum(opn, close) * np.exp(-np.abs(rng.normal(0, vol * 0.6)))
    volume = (rng.lognormal(15, 0.35, n) * (1 + 3 * np.abs(r) / vol.mean())).astype(int)
    return pd.DataFrame({"Open": opn, "High": high, "Low": low, "Close": close,
                         "Volume": volume}, index=days), "demo"

# ============================================================
# 2) المؤشرات الفنية (تعريفات قياسية)
# ============================================================

def wilder(s, n):
    return s.ewm(alpha=1 / n, adjust=False).mean()


def add_indicators(df):
    d = df.copy()
    c, h, l, v = d["Close"], d["High"], d["Low"], d["Volume"]
    d["SMA20"] = c.rolling(20).mean()
    d["SMA50"] = c.rolling(50).mean()
    delta = c.diff()
    rs = wilder(delta.clip(lower=0), 14) / wilder((-delta).clip(lower=0), 14)
    d["RSI"] = 100 - 100 / (1 + rs)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    d["ATR"] = wilder(tr, 14)
    d["VOLAVG"] = v.rolling(20).mean().shift(1)
    d["VOLR"] = v / d["VOLAVG"]
    d["HH20"] = h.rolling(20).max().shift(1)
    sd = c.rolling(20).std()
    d["BBU"] = d["SMA20"] + 2 * sd
    d["BBW"] = 4 * sd / d["SMA20"]
    d["BBWMIN"] = d["BBW"].rolling(120).min()
    d["SMA5"] = c.rolling(5).mean()
    d["SMA10"] = c.rolling(10).mean()
    d["SMA30"] = c.rolling(30).mean()
    d["SMA200"] = c.rolling(200).mean()
    rs2 = wilder(delta.clip(lower=0), 2) / wilder((-delta).clip(lower=0), 2)
    d["RSI2"] = 100 - 100 / (1 + rs2)
    d["NEAR52"] = c / h.rolling(252).max()
    # MACD (12, 26, 9)
    ema12, ema26 = c.ewm(span=12, adjust=False).mean(), c.ewm(span=26, adjust=False).mean()
    d["MACD"] = ema12 - ema26
    d["MACDS"] = d["MACD"].ewm(span=9, adjust=False).mean()
    # ADX و DI (14)
    up, dn = h.diff(), -l.diff()
    pdm = up.where((up > dn) & (up > 0), 0.0)
    mdm = dn.where((dn > up) & (dn > 0), 0.0)
    d["PDI"] = 100 * wilder(pdm, 14) / d["ATR"]
    d["MDI"] = 100 * wilder(mdm, 14) / d["ATR"]
    dx = 100 * (d["PDI"] - d["MDI"]).abs() / (d["PDI"] + d["MDI"])
    d["ADX"] = wilder(dx.fillna(0), 14)
    # OBV: رصيد الحجم التراكمي
    d["OBV"] = (np.sign(delta).fillna(0) * v).cumsum()
    d["OBVHH"] = d["OBV"].rolling(20).max().shift(1)
    # Supertrend (10, 3)
    atr10 = wilder(tr, 10)
    hl2 = (h + l) / 2
    ub, lb = (hl2 + 3 * atr10).values, (hl2 - 3 * atr10).values
    cv = c.values
    n = len(d)
    fub, flb, dirn = np.full(n, np.nan), np.full(n, np.nan), np.zeros(n)
    start = int(np.argmax(~np.isnan(ub))) if (~np.isnan(ub)).any() else n
    for i in range(start, n):
        if i == start:
            fub[i], flb[i], dirn[i] = ub[i], lb[i], 1
            continue
        fub[i] = ub[i] if (ub[i] < fub[i - 1] or cv[i - 1] > fub[i - 1]) else fub[i - 1]
        flb[i] = lb[i] if (lb[i] > flb[i - 1] or cv[i - 1] < flb[i - 1]) else flb[i - 1]
        dirn[i] = 1 if cv[i] > fub[i - 1] else (-1 if cv[i] < flb[i - 1] else dirn[i - 1])
    d["STDIR"] = dirn
    # مؤشرات العمالقة
    d["SMA150"] = c.rolling(150).mean()
    d["EMA20"] = c.ewm(span=20, adjust=False).mean()
    d["EMA65"] = c.ewm(span=65, adjust=False).mean()          # نحو 13 أسبوعاً (الشاشة الأولى لإلدر)
    d["HH10"] = h.rolling(10).max().shift(1)
    d["LL10"] = l.rolling(10).min().shift(1)
    d["LL20"] = l.rolling(20).min().shift(1)
    d["HH35"] = h.rolling(35).max().shift(1)
    d["HH50"] = h.rolling(50).max().shift(1)
    d["HH55"] = h.rolling(55).max().shift(1)
    d["HH60"] = h.rolling(60).max().shift(1)
    d["RNG10"] = (d["HH10"] - d["LL10"]) / d["HH10"]          # ضيق القاعدة في آخر 10 أيام
    d["RNG20"] = (h.rolling(20).max().shift(1) - l.rolling(20).min().shift(1)) / d["HH20"]
    d["H252"] = h.rolling(252).max()
    d["L252"] = l.rolling(252).min()
    d["FI2"] = (delta * v).ewm(span=2, adjust=False).mean()     # مؤشر القوة لإلدر (يومين)
    d["CHAND"] = h.rolling(22).max() - 3 * d["ATR"]             # وقف شاندلير (لوبو)
    return course_cols(d)

# ============================================================
# 2ب) قواعد «دورة احتراف المضاربة (23)» — تحسب أعمدة الإشارة ووقف الدورة
# ============================================================

def course_cols(d):
    o, h, l, c = d["Open"].values, d["High"].values, d["Low"].values, d["Close"].values
    v, atr, volr = d["Volume"].values, d["ATR"].values, d["VOLR"].values
    n = len(d)
    up = (d["SMA50"] > d["SMA50"].shift(10)).fillna(False).values      # المسار العام صاعد
    above50 = (d["Close"] > d["SMA50"]).fillna(False).values
    bull, bear = c > o, c < o
    vmax60 = pd.Series(v).rolling(60).max().shift(1).values
    exp_sig, exp_stop = np.zeros(n, bool), np.full(n, np.nan)
    vol_sig, vol_stop = np.zeros(n, bool), np.full(n, np.nan)
    fb_sig, fb_stop = np.zeros(n, bool), np.full(n, np.nan)
    hr_sig, hr_stop = np.zeros(n, bool), np.full(n, np.nan)
    zones = []    # مناطق انفجار نشطة: [قمة المنطقة، قاعها، آخر يوم صلاحية، استُخدمت]
    vols = []     # شموع كميات نشطة: [قمتها، قاعها، آخر يوم صلاحية]
    ll20 = d["LL20"].values
    for i in range(3, n):
        a = atr[i]
        if a != a:
            continue
        # 1) الانفجار السعري: 3 شموع شرائية متتالية وحركة لا تقل عن 2×ATR
        if bull[i] and bull[i - 1] and bull[i - 2] and c[i] - o[i - 2] >= 2 * a and not (bull[i - 3] and c[i - 1] - o[i - 3] >= 2 * a):
            for j in range(i - 3, max(i - 13, -1), -1):          # أول شمعة بيعية قبل الانفجار = بدايته
                if bear[j]:
                    zones.append([h[j], l[j], i + 40, False, i]); break
        if up[i]:
            for z in zones:
                if not z[3] and z[4] < i <= z[2] and l[i] <= z[0] and c[i] > z[0] and bull[i] and l[i] >= z[1]:
                    exp_sig[i] = True; exp_stop[i] = z[1]; z[3] = True; break
        zones = [z for z in zones if i < z[2] and not z[3] and c[i] >= z[1]]
        # 2) شمعة الكميات: أعلى حجم في 60 يوماً و2.5 ضعف المعتاد، ثم أول إغلاق فوق قمتها
        if volr[i] >= 2.5 and v[i] > vmax60[i]:
            vols.append([h[i], l[i], i + 60, i])
        if up[i] and above50[i]:
            for z in vols:
                if z[3] < i and c[i] > z[0] and c[i - 1] <= z[0]:
                    vol_sig[i] = True; vol_stop[i] = z[1]; z[2] = -1; break
        vols = [z for z in vols if i < z[2]]
        # 3) الكسر الوهمي: شمعة تكسر قاع 20 يوماً، ثم إغلاق فوق قمة شمعة الكسر خلال 3 أيام
        if up[i] and bull[i]:
            for b in (i - 1, i - 2, i - 3):
                if b > 0 and ll20[b] == ll20[b] and l[b] < ll20[b] and c[i] > h[b] and c[i - 1] <= h[b]:
                    fb_sig[i] = True; fb_stop[i] = l[b:i + 1].min(); break
        # 4) مصيدة الهرامي: أم ثم جنين داخلها، ثم كسر قاع الأم، ثم إغلاق فوق قمة الأم
        if up[i] and bull[i]:
            for m in range(i - 3, max(i - 9, 0), -1):
                if h[m + 1] <= h[m] and l[m + 1] >= l[m] and (h[m] - l[m]) >= 0.8 * a:
                    seg = slice(m + 2, i)
                    if (l[seg] < l[m]).any() and (c[m + 1:i] <= h[m]).all() and c[i] > h[m]:
                        hr_sig[i] = True; hr_stop[i] = l[m + 1:i + 1].min(); break
    d["CRS_EXP"], d["CRS_EXP_STOP"] = exp_sig, exp_stop
    d["CRS_VOL"], d["CRS_VOL_STOP"] = vol_sig, vol_stop
    d["CRS_FB"], d["CRS_FB_STOP"] = fb_sig, fb_stop
    d["CRS_HR"], d["CRS_HR_STOP"] = hr_sig, hr_stop
    return d

# ============================================================
# 3) المؤشرات الاستراتيجية — كل واحد قاعدة صريحة تُحسب عند الإغلاق
# ============================================================

CORE = {
    "breakout": {
        "name": "اختراق بسيولة",
        "rule": "الإغلاق فوق أعلى قمة لـ 20 يوماً، وحجم التداول أكبر من 1.5 ضعف متوسطه، والسهم فوق متوسط 50.",
        "fn": lambda d: (d.Close > d.HH20) & (d.VOLR > 1.5) & (d.Close > d.SMA50),
    },
    "pullback": {
        "name": "ارتداد في اتجاه صاعد",
        "rule": "متوسط 20 فوق متوسط 50، ونزل السعر أمس تحت متوسط 20 فوق متوسط 50، ثم عاد اليوم فأغلق فوق متوسط 20 وفوق قمة الأمس.",
        "fn": lambda d: (d.SMA20 > d.SMA50) & (d.Close.shift(1) < d.SMA20.shift(1))
                        & (d.Close.shift(1) > d.SMA50.shift(1))
                        & (d.Close > d.SMA20) & (d.Close > d.High.shift(1)),
    },
    "cross": {
        "name": "تقاطع المتوسطات",
        "rule": "متوسط 20 يقطع متوسط 50 صعوداً اليوم، والإغلاق فوق متوسط 20.",
        "fn": lambda d: (d.SMA20 > d.SMA50) & (d.SMA20.shift(1) <= d.SMA50.shift(1)) & (d.Close > d.SMA20),
    },
    "squeeze": {
        "name": "انفجار بعد انضغاط",
        "rule": "عرض نطاق بولنجر أمس عند أضيق مستوى له في 6 أشهر تقريباً، ثم أغلق اليوم فوق الحد العلوي.",
        "fn": lambda d: (d.BBW.shift(1) <= d.BBWMIN.shift(1) * 1.10) & (d.Close > d.BBU),
    },
    "high52": {
        "name": "اقتراب من قمة السنة",
        "rule": "دخل السهم اليوم نطاق 3% تحت أعلى سعر في 52 أسبوعاً بعد أن كان خارجه أمس، وهو فوق متوسط 50. مستوحى من دراسة جورج وهوانغ (2004).",
        "fn": lambda d: (d.NEAR52 >= 0.97) & (d.NEAR52.shift(1) < 0.97) & (d.Close > d.SMA50),
    },
    "rsi2": {
        "name": "RSI يومين (كونورز)",
        "rule": "السهم فوق متوسط 200 يوم، وRSI بفترة يومين تحت 10 (تشبّع بيع قصير). الدخول مشروط باختراق قمة يوم الإشارة تأكيداً للارتداد.",
        "fn": lambda d: (d.Close > d.SMA200) & (d.RSI2 < 10),
    },
    "fastcross": {
        "name": "تقاطع سريع بهامش",
        "rule": "متوسط 10 يتجاوز متوسط 30 بهامش 1% (يحذف الإشارات الضعيفة)، والإغلاق فوق متوسط 10. مستوحى من دراسة السوق السعودي.",
        "fn": lambda d: (d.SMA10 > d.SMA30 * 1.01) & (d.SMA10.shift(1) <= d.SMA30.shift(1) * 1.01) & (d.Close > d.SMA10),
    },
    "macd": {
        "name": "تقاطع MACD",
        "rule": "خط MACD (12-26-9) يقطع خط الإشارة صعوداً اليوم، والإغلاق فوق متوسط 50. من أشهر مؤشرات الزخم (جيرالد أبل).",
        "fn": lambda d: (d.MACD > d.MACDS) & (d.MACD.shift(1) <= d.MACDS.shift(1)) & (d.Close > d.SMA50),
    },
    "adx": {
        "name": "قوة الاتجاه ADX",
        "rule": "خط +DI يقطع خط -DI صعوداً اليوم بينما ADX فوق 20 أي أن هناك اتجاهاً حقيقياً لا تذبذباً (ويلدر).",
        "fn": lambda d: (d.PDI > d.MDI) & (d.PDI.shift(1) <= d.MDI.shift(1)) & (d.ADX > 20),
    },
    "obv": {
        "name": "تدفق السيولة OBV",
        "rule": "رصيد الحجم التراكمي OBV يصنع أعلى قمة في 20 يوماً لأول مرة، والإغلاق فوق متوسطي 20 و50: السيولة تسبق السعر (غرانفيل).",
        "fn": lambda d: (d.OBV > d.OBVHH) & (d.OBV.shift(1) <= d.OBVHH.shift(1)) & (d.Close > d.SMA20) & (d.Close > d.SMA50),
    },
    "supertrend": {
        "name": "سوبرتريند",
        "rule": "يتحول مؤشر سوبرتريند (10، ×3) من هابط إلى صاعد اليوم، والإغلاق فوق متوسط 50: يتبع الاتجاه بوقف متحرك على أساس ATR.",
        "fn": lambda d: (d.STDIR == 1) & (d.STDIR.shift(1) == -1) & (d.Close > d.SMA50),
    },
}


# ============================================================
# 3ب) مؤشرات عمالقة المضاربة — قواعدهم المنشورة مكتوبة شروطاً صريحة
#     (تبسيط أمين للقاعدة الفنية، ويُختبر بخطة الصفقة الموحّدة نفسها)
# ============================================================

def _oneil(d):
    base = (d.Close > d.HH35) & (d.VOLR >= 1.4) & (d.Close > d.SMA50) & (d.SMA50 > d.SMA200) & (d.Close >= 0.85 * d.H252)
    if MKT_IDX is None:
        return base
    m = MKT_IDX.reindex(d.index, method="ffill")
    return base & ((d.Close / d.Close.shift(126)) > (m / m.shift(126)))


GIANTS = {
    "turtle": {
        "name": "السلاحف — اختراق 55 يوماً", "who": "ريتشارد دينيس وتجربة «السلاحف» (1983)",
        "rule": "يغلق السهم فوق أعلى قمة لـ 55 يوماً لأول مرة (النظام الثاني للسلاحف). اتباع اتجاه خالص: يُقبل كثير من الخسائر الصغيرة مقابل ركوب الموجات الكبيرة.",
        "fn": lambda d: (d.Close > d.HH55) & (d.Close.shift(1) <= d.HH55.shift(1)),
    },
    "darvas": {
        "name": "صندوق دارفاس", "who": "نيكولاس دارفاس — «كيف ربحت مليوني دولار في سوق الأسهم»",
        "rule": "السهم قرب قمة سنته (ضمن 10%)، وتحرك آخر 10 أيام داخل «صندوق» ضيق مداه 8% أو أقل، ثم أغلق فوق سقف الصندوق بحجم 1.3 ضعف المعتاد.",
        "fn": lambda d: (d.RNG10 <= 0.08) & (d.Close > d.HH10) & (d.Close >= 0.90 * d.H252) & (d.VOLR >= 1.3),
    },
    "oneil": {
        "name": "أونيل — اختراق نقطة الارتكاز", "who": "ويليام أونيل — منهج CAN SLIM",
        "rule": "يخترق السهم أعلى قمة لـ 35 يوماً (قاعدة 7 أسابيع) بحجم يزيد 40% على المعتاد، وهو ضمن 15% من قمة سنته، ومتوسط 50 فوق 200، وأداؤه في 6 أشهر أقوى من السوق (حرف L: القائد لا المتخلف).",
        "fn": _oneil,
    },
    "minervini": {
        "name": "مينيرفيني — قالب الاتجاه وانقباض التذبذب", "who": "مارك مينيرفيني — بطل المسابقة الأمريكية 1997، منهج SEPA",
        "rule": "قالب الاتجاه: السعر فوق متوسط 50 فوق 150 فوق 200، ومتوسط 200 صاعد منذ شهر، والسعر أعلى من قاع سنته بـ 25% وضمن 25% من قمتها. ثم انقباض (مدى آخر 10 أيام 7% أو أقل) واختراق قمته بحجم 1.2 ضعف المعتاد.",
        "fn": lambda d: (d.Close > d.SMA50) & (d.SMA50 > d.SMA150) & (d.SMA150 > d.SMA200) & (d.SMA200 > d.SMA200.shift(21))
                        & (d.Close >= 1.25 * d.L252) & (d.Close >= 0.75 * d.H252)
                        & (d.RNG10 <= 0.07) & (d.Close > d.HH10) & (d.VOLR >= 1.2),
    },
    "weinstein": {
        "name": "واينستين — دخول المرحلة الثانية", "who": "ستان واينستين — «أسرار الربح في أسواق الثور والدب»",
        "rule": "السهم يخترق أعلى قمة لـ 50 يوماً (قاعدة المرحلة الأولى) بحجم ضعف المعتاد، وهو فوق متوسط 30 أسبوعاً (150 يوماً) والمتوسط لم يعد هابطاً.",
        "fn": lambda d: (d.Close > d.HH50) & (d.VOLR >= 2) & (d.Close > d.SMA150) & (d.SMA150 >= d.SMA150.shift(10)),
    },
    "holygrail": {
        "name": "راشكي — الكأس المقدسة", "who": "ليندا برادفورد راشكي — «Street Smarts» مع لاري كونورز",
        "rule": "اتجاه قوي (ADX فوق 30 و+DI فوق -DI)، ثم تصحيح يلمس فيه السعر المتوسط الأسي 20. الدخول باختراق قمة يوم الملامسة.",
        "fn": lambda d: (d.ADX > 30) & (d.PDI > d.MDI) & (d.Low <= d.EMA20) & (d.Close >= d.EMA20 * 0.98) & (d.ADX >= d.ADX.shift(3)),
    },
    "livermore": {
        "name": "ليفرمور — النقطة المحورية", "who": "جيسي ليفرمور — «ذكريات مضارب في الأسهم»",
        "rule": "بعد تجمّع هادئ (مدى 20 يوماً 12% أو أقل) يخترق السهم أعلى قمة لـ 60 يوماً بحجم 1.5 ضعف المعتاد: «خط أقل مقاومة» انكشف، فلا تشترِ إلا حين يثبت السوق أنك محق.",
        "fn": lambda d: (d.RNG20 <= 0.12) & (d.Close > d.HH60) & (d.VOLR >= 1.5),
    },
    "kullamagi": {
        "name": "كولاماغي — اختراق بعد موجة قوية", "who": "كريستيان كولاماغي — من أنجح مضاربي الزخم حديثاً",
        "rule": "صعد السهم 30% أو أكثر في الأشهر الثلاثة السابقة، ثم استقر 10 أيام في مدى ضيق (10% أو أقل) فوق متوسط 20 ومتوسط 10 فوق 20، ثم اخترق قمة الاستقرار بحجم 1.3 ضعف المعتاد.",
        "fn": lambda d: (d.Close.shift(10) / d.Close.shift(70) - 1 >= 0.30) & (d.RNG10 <= 0.10) & (d.Close > d.HH10)
                        & (d.SMA10 > d.SMA20) & (d.Close > d.SMA20) & (d.VOLR >= 1.3),
    },
    "elder": {
        "name": "إلدر — الشاشات الثلاث", "who": "ألكسندر إلدر — «التداول من أجل العيش»",
        "rule": "الشاشة الأولى: الاتجاه الكبير صاعد (المتوسط الأسي 65 ≈ 13 أسبوعاً أعلى من قبل أسبوع). الشاشة الثانية: تصحيح قصير (مؤشر القوة لليومين سالب). الثالثة: الدخول باختراق قمة يوم الإشارة.",
        "fn": lambda d: (d.EMA65 > d.EMA65.shift(5)) & (d.Close > d.EMA65) & (d.FI2 < 0) & (d.FI2.shift(1) >= 0),
    },
}


# ============================================================
# 3ج) استراتيجيات الدورات — كل دورة مجموعة، ويُضاف غيرها لاحقاً بالطريقة نفسها
# ============================================================
CRS1 = "دورة احتراف المضاربة (23)"
COURSES = {
    "crs_exp": {
        "name": "العودة لمنطقة الانفجار السعري", "course": CRS1, "lesson": "الدرسان 1 و4",
        "rule": "انفجار سعري لأعلى (3 شموع شرائية متتالية تقطع 2×ATR أو أكثر)، وبدايته أول شمعة بيعية قبله. خلال 40 يوماً يعود السعر فيلمس منطقة البداية ولا يغلق تحتها، ثم تغلق شمعة شرائية فوقها، والمسار العام صاعد (متوسط 50 صاعد).",
        "fn": lambda d: d.CRS_EXP,
    },
    "crs_vol": {
        "name": "اختراق شمعة الكميات", "course": CRS1, "lesson": "الدروس 1 و2 و4",
        "rule": "شمعة كميات عالية (أعلى حجم في 60 يوماً و2.5 ضعف المعتاد)، ثم أول إغلاق فوق قمتها خلال 60 يوماً، والسعر فوق متوسط 50 والمسار صاعد.",
        "fn": lambda d: d.CRS_VOL,
    },
    "crs_fb": {
        "name": "الكسر الوهمي", "course": CRS1, "lesson": "الدرس 3",
        "rule": "شمعة تكسر قاع 20 يوماً، ثم تعود شمعة شرائية خلال 3 أيام وتغلق فوق قمة شمعة الكسر، والمسار العام صاعد. وقف الدورة: أدنى نقطة في الكسر.",
        "fn": lambda d: d.CRS_FB,
    },
    "crs_hr": {
        "name": "مصيدة الهرامي", "course": CRS1, "lesson": "الدرس 3",
        "rule": "شمعة أم ثم شمعة جنين داخلها، ثم يُكسر قاع الأم، ثم يعود السعر ويغلق فوق قمة الأم خلال أيام قليلة، والمسار العام صاعد.",
        "fn": lambda d: d.CRS_HR,
    },
}


def _council(d):
    n = sum(b["fn"](d).fillna(False).astype(int) for b in CORE.values())
    return n >= C.COUNCIL_MIN


MKT_IDX = None   # مستوى مؤشر السوق (يُضبط في main) لمؤشر القوة النسبية


def _rs(d):
    if MKT_IDX is None:
        return pd.Series(False, index=d.index)
    m = MKT_IDX.reindex(d.index, method="ffill")
    rel20 = (d.Close / d.Close.shift(20) - 1) - (m / m.shift(20) - 1)
    rel60 = (d.Close / d.Close.shift(60) - 1) - (m / m.shift(60) - 1)
    return (rel20 > 0.05) & (rel60 > 0.08) & (d.Close > d.SMA50) & (d.Close > d.HH20) & (d.VOLR > 1.2)


def _pullrs(d):
    """ارتداد على متوسط 20 في اتجاه صاعد لسهم يتفوق على السوق خلال 60 يوماً بأكثر من 5 نقاط."""
    if MKT_IDX is None:
        return pd.Series(False, index=d.index)
    m = MKT_IDX.reindex(d.index, method="ffill")
    rel60 = (d.Close / d.Close.shift(60) - 1) - (m / m.shift(60) - 1)
    return ((d.SMA20 > d.SMA50) & (d.Close.shift(1) < d.SMA20.shift(1)) & (d.Close > d.SMA20)
            & (d.Close > d.High.shift(1)) & (rel60 > 0.05))


STRATEGIES = {**CORE, **GIANTS, **COURSES, "pullrs": {
    "name": "ارتداد + تفوق على السوق",
    "rule": "متوسط 20 فوق متوسط 50، ونزل السعر أمس تحت متوسط 20 ثم عاد اليوم فأغلق فوقه وفوق قمة أمس، والسهم يتفوق على مؤشر السوق بأكثر من 5 نقاط خلال 60 يوماً. أضفناه لأنه الأقرب للنجاح في اختبار الدفعة الجديدة (جُرّبت 18 تنويعة)، فيبقى تحت المراقبة حتى يثبت في السجل الحي.",
    "fn": _pullrs,
}, "council": {
    "name": "مجلس المؤشرات",
    "rule": f"يتفق {C.COUNCIL_MIN} مؤشرات أو أكثر من المؤشرات الإحدى عشر على السهم نفسه في اليوم نفسه. نقيس هل الاتفاق يرفع الدقة فعلاً.",
    "fn": _council,
}, "rs": {
    "name": "القوة النسبية (يعاكس السوق)",
    "rule": "أداء السهم خلال 20 يوماً يتفوق على مؤشر السوق بأكثر من 5 نقاط وخلال 60 يوماً بأكثر من 8 نقاط، والسهم فوق متوسط 50، ويخترق قمة 20 يوماً بحجم فوق 1.2 ضعف المعتاد. لا يوقفه فلتر السوق: هدفه الأسهم التي تصمد حين يهبط السوق.",
    "fn": _rs, "nogate": True,
}}


def gate(sig, d, mkt):
    """فلتر السوق: يُبقي الإشارة فقط في الأيام التي كان فيها تاسي فوق متوسط 50."""
    if mkt is None:
        return sig
    m = mkt.reindex(d.index, method="ffill").fillna(True).astype(bool)
    return sig & m

# ============================================================
# 4) محاكاة الصفقة — نفس الخطة لكل الإشارات
# ============================================================

def plan_levels(row):
    trig = row["High"] * (1 + C.TRIGGER_BUFFER)
    atr = row["ATR"]
    return trig, trig - C.STOP_ATR * atr, trig + C.TARGET_ATR * atr


def simulate(d, i, trig, stop, target):
    """إشارة عند إغلاق اليوم i. الدخول في اليوم التالي فقط إذا اخترق السعر نقطة الدخول.
    عند ملامسة الوقف والهدف في اليوم نفسه نفترض الوقف (افتراض متحفظ)."""
    n = len(d)
    if i + 1 >= n:
        return {"status": "pending"}
    o, h, l, c = d["Open"].values, d["High"].values, d["Low"].values, d["Close"].values
    j = i + 1
    if h[j] < trig:
        return {"status": "noentry", "exit_i": j}
    entry = max(o[j], trig)
    risk = entry - stop
    if risk <= 0:
        return {"status": "noentry", "exit_i": j}
    last = i + C.HOLD_DAYS
    for k in range(j, min(last, n - 1) + 1):
        hit_stop = l[k] <= stop
        hit_tgt = h[k] >= target
        if hit_stop:
            px = min(o[k], stop) if k > j else stop
            return _close(entry, px, risk, "stop", j, k)
        if hit_tgt:
            px = max(o[k], target) if k > j else target
            return _close(entry, px, risk, "target", j, k)
    if last <= n - 1:
        return _close(entry, c[last], risk, "time", j, last)
    return {"status": "open", "entry": entry, "entry_i": j}


def _close(entry, px, risk, status, j, k):
    gross = (px / entry - 1) * 100
    net = gross - C.COST_PCT
    return {"status": status, "entry": entry, "exit": px, "entry_i": j, "exit_i": k,
            "ret": net, "R": (px - entry) / risk - (C.COST_PCT / 100 * entry) / risk}


def backtest(d, sig, code):
    trades, i, n = [], 0, len(d)
    idx = np.flatnonzero(sig.values)
    busy_until = -1
    for i in idx:
        if i <= busy_until or i < 120 or np.isnan(d["ATR"].iat[i]):
            continue
        trig, stop, tgt = plan_levels(d.iloc[i])
        res = simulate(d, i, trig, stop, tgt)
        if res["status"] in ("stop", "target", "time"):
            res.update(code=code, date=d.index[i], i=i)
            trades.append(res)
            busy_until = res["exit_i"]
        elif res["status"] == "noentry":
            busy_until = i
    return trades


# ============================================================
# 4ب) اختبار العمالقة بطريقة خروجهم هم (وقف متحرك بلا مدة قصيرة)
#     الدخول كما هو (اختراق قمة يوم الإشارة)، والوقف والخروج حسب منهج صاحب المؤشر
# ============================================================
# stop0(row, entry) وقف البداية · trail: عمود وقف متحرك يرتفع ولا ينزل · exit: خروج عند الإغلاق
# tgt(row, entry): هدف اختياري · hold: أقصى مدة بأيام التداول
OWN = {
    "turtle":    {"txt": "وقف 2×ATR، ثم خروج بكسر قاع 20 يوماً (السلاحف)، بلا هدف",
                  "stop0": lambda r, e: e - 2 * r.ATR, "trail": "LL20", "hold": 250},
    "darvas":    {"txt": "الوقف تحت قاع الصندوق، ويرتفع مع كل صندوق جديد (قاع 10 أيام)، بلا هدف",
                  "stop0": lambda r, e: r.LL10, "trail": "LL10", "hold": 250},
    "oneil":     {"txt": "وقف 8% تحت الدخول، وجني الربح عند +20%، أو البيع بإغلاق تحت متوسط 50",
                  "stop0": lambda r, e: e * 0.92, "tgt": lambda r, e: e * 1.20,
                  "exit": lambda d: d.Close < d.SMA50, "hold": 250},
    "minervini": {"txt": "وقف 7% أو تحت قاع القاعدة أيهما أقرب، ثم البيع بإغلاق تحت متوسط 50",
                  "stop0": lambda r, e: max(e * 0.93, r.LL10), "exit": lambda d: d.Close < d.SMA50, "hold": 250},
    "weinstein": {"txt": "وقف تحت قاع القاعدة (حده الأقصى 15%)، ثم البيع بإغلاق تحت متوسط 30 أسبوعاً",
                  "stop0": lambda r, e: max(r.LL20, e * 0.85), "exit": lambda d: d.Close < d.SMA150, "hold": 500},
    "livermore": {"txt": "وقف تحت منطقة التجمع (حده الأقصى 10%)، ثم البيع بإغلاق تحت متوسط 50",
                  "stop0": lambda r, e: max(r.LL20, e * 0.90), "exit": lambda d: d.Close < d.SMA50, "hold": 250},
    "holygrail": {"txt": "وقف تحت قاع يوم الإشارة، والهدف القمة السابقة (قمة 20 يوماً)، ومدة 15 يوماً",
                  "stop0": lambda r, e: r.Low, "tgt": lambda r, e: max(r.HH20, e + r.ATR), "hold": 15},
    "elder":     {"txt": "وقف «المنطقة الآمنة» تحت قاع يوم الإشارة، وهدف 3×ATR، ومدة 20 يوماً",
                  "stop0": lambda r, e: r.Low - 0.5 * r.ATR, "tgt": lambda r, e: e + 3 * r.ATR, "hold": 20},
    "kullamagi": {"txt": "وقف تحت قاع يوم الإشارة، ثم ركوب الموجة حتى إغلاق تحت متوسط 10",
                  "stop0": lambda r, e: r.Low, "exit": lambda d: d.Close < d.SMA10, "hold": 120},
    "crs_exp":   {"txt": "وقف الدورة تحت قاع منطقة بداية الانفجار، وهدف 2R، ومدة 10 أيام (الهدف والمدة من عندنا؛ الدورة لا تحددهما)",
                  "stop0": lambda r, e: r.CRS_EXP_STOP, "tgt": lambda r, e: e + 2 * (e - r.CRS_EXP_STOP), "hold": 10},
    "crs_vol":   {"txt": "وقف الدورة تحت قاع شمعة الكميات، وهدف 2R، ومدة 10 أيام (الهدف والمدة من عندنا)",
                  "stop0": lambda r, e: r.CRS_VOL_STOP, "tgt": lambda r, e: e + 2 * (e - r.CRS_VOL_STOP), "hold": 10},
    "crs_fb":    {"txt": "وقف الدورة تحت أدنى نقطة في الكسر الوهمي، وهدف 2R، ومدة 10 أيام (الهدف والمدة من عندنا)",
                  "stop0": lambda r, e: r.CRS_FB_STOP, "tgt": lambda r, e: e + 2 * (e - r.CRS_FB_STOP), "hold": 10},
    "crs_hr":    {"txt": "وقف تحت أدنى نقطة في النموذج، وهدف 2R، ومدة 10 أيام (الهدف والمدة من عندنا)",
                  "stop0": lambda r, e: r.CRS_HR_STOP, "tgt": lambda r, e: e + 2 * (e - r.CRS_HR_STOP), "hold": 10},
}


def simulate_own(d, i, spec, ex):
    n = len(d)
    if i + 1 >= n:
        return {"status": "pending"}
    o, h, l, c = d["Open"].values, d["High"].values, d["Low"].values, d["Close"].values
    row = d.iloc[i]
    trig = row["High"] * (1 + C.TRIGGER_BUFFER)
    j = i + 1
    if h[j] < trig:
        return {"status": "noentry", "exit_i": j}
    entry = max(o[j], trig)
    stop = float(spec["stop0"](row, entry))
    risk = entry - stop
    if not risk > 0:
        return {"status": "noentry", "exit_i": j}
    tgt = float(spec["tgt"](row, entry)) if spec.get("tgt") else None
    tr = d[spec["trail"]].values if spec.get("trail") else None
    last = min(i + spec["hold"], n - 1)
    for k in range(j, last + 1):
        if tr is not None and k > j and tr[k] == tr[k]:
            stop = max(stop, tr[k])
        if l[k] <= stop:
            return _close(entry, min(o[k], stop) if k > j else stop, risk, "stop", j, k)
        if tgt is not None and h[k] >= tgt:
            return _close(entry, max(o[k], tgt) if k > j else tgt, risk, "target", j, k)
        if ex is not None and ex[k]:
            return _close(entry, c[k], risk, "time", j, k)
    if i + spec["hold"] <= n - 1:
        return _close(entry, c[last], risk, "time", j, last)
    return {"status": "open"}


def backtest_own(d, sig, code, spec):
    trades, busy = [], -1
    ex = spec["exit"](d).fillna(False).values if spec.get("exit") else None
    for i in np.flatnonzero(sig.values):
        if i <= busy or i < 120 or np.isnan(d["ATR"].iat[i]):
            continue
        r = simulate_own(d, i, spec, ex)
        if r["status"] in ("stop", "target", "time"):
            r.update(code=code, date=d.index[i], i=i)
            trades.append(r); busy = r["exit_i"]
        elif r["status"] == "noentry":
            busy = i
    return trades


def baseline(d, code, mask=None):
    """المعيار العشوائي: نفس خطة الصفقة لو دخلنا في أي يوم بلا مؤشر."""
    out = []
    for i in range(120, len(d) - C.HOLD_DAYS - 1, 3):
        if mask is not None and not bool(mask.iat[i]):
            continue
        trig, stop, tgt = plan_levels(d.iloc[i])
        r = simulate(d, i, trig, stop, tgt)
        if r["status"] in ("stop", "target", "time"):
            r.update(code=code, date=d.index[i], i=i)
            out.append(r)
    return out

# ============================================================
# 5) الإحصاء
# ============================================================

def stats(tr):
    if not tr:
        return {"n": 0, "win": 0, "exp": 0, "expR": 0, "pf": 0, "t": 0, "aw": 0, "al": 0, "dd": 0}
    R = np.array([t["R"] for t in tr]); ret = np.array([t["ret"] for t in tr])
    wins, losses = ret[ret > 0], ret[ret <= 0]
    pf = wins.sum() / abs(losses.sum()) if losses.sum() != 0 else 9.99
    sd = R.std(ddof=1) if len(R) > 1 else 0
    t = R.mean() / (sd / math.sqrt(len(R))) if sd > 0 else 0
    eq = np.cumsum(R); dd = (np.maximum.accumulate(np.r_[0, eq])[1:] - eq).max()
    return {"n": len(tr), "win": len(wins) / len(tr) * 100, "exp": ret.mean(), "expR": R.mean(),
            "pf": min(pf, 9.99), "t": t, "aw": wins.mean() if len(wins) else 0,
            "al": losses.mean() if len(losses) else 0, "dd": dd}


def verdict(is_s, oos_s):
    if (oos_s["n"] >= C.MIN_TRADES and oos_s["expR"] > 0 and oos_s["pf"] >= C.MIN_PROFIT_FACTOR
            and oos_s["t"] >= C.MIN_T_STAT and is_s["expR"] > 0):
        return "ok", "معتمد"
    if oos_s["expR"] > 0 and is_s["expR"] > 0:
        return "watch", "تحت المراقبة"
    return "bad", "مرفوض"

# ============================================================
# 6) السجل الحي — الاختبار الأمين الذي لا يمكن خداعه
# ============================================================

JCOLS = ["signal_date", "code", "name", "strategy", "trigger", "stop", "target",
         "status", "entry", "exit", "ret", "R", "closed_date"]


def journal_path():
    return os.path.join(BASE, "demo_journal.csv" if DEMO else "journal.csv")


def load_journal():
    p = journal_path()
    if os.path.exists(p):
        j = pd.read_csv(p, dtype={"code": str})
        return j
    return pd.DataFrame(columns=JCOLS)


def update_journal(j, frames, names, today_signals):
    # أعمدة النص تبقى object حتى لا يرفض pandas كتابة التاريخ في عمود فارغ (float)
    for col in ("signal_date", "name", "strategy", "status", "closed_date"):
        j[col] = j[col].astype(object)
    for col in ("trigger", "stop", "target", "entry", "exit", "ret", "R"):
        j[col] = pd.to_numeric(j[col], errors="coerce").astype(float)
    # إضافة إشارات اليوم (مرة واحدة لكل سهم ومؤشر وتاريخ)
    keys = set(zip(j["signal_date"].astype(str), j["code"].astype(str), j["strategy"]))
    for s in today_signals:
        k = (s["date"], s["code"], s["key"])
        if k not in keys:
            j.loc[len(j)] = [s["date"], s["code"], s["name"], s["key"], round(s["trigger"], 2),
                             round(s["stop"], 2), round(s["target"], 2), "pending",
                             None, None, None, None, None]
    # تقييم الإشارات المفتوحة بالأسعار الجديدة
    for r in j.index:
        if j.at[r, "status"] not in ("pending", "open"):
            continue
        d = frames.get(str(j.at[r, "code"]))
        if d is None:
            continue
        sd = pd.Timestamp(j.at[r, "signal_date"])
        if sd not in d.index:
            continue
        i = d.index.get_loc(sd)
        res = simulate(d, i, j.at[r, "trigger"], j.at[r, "stop"], j.at[r, "target"])
        st = res["status"]
        j.at[r, "status"] = st
        if st in ("stop", "target", "time"):
            j.at[r, "entry"] = round(res["entry"], 2); j.at[r, "exit"] = round(res["exit"], 2)
            j.at[r, "ret"] = round(res["ret"], 2); j.at[r, "R"] = round(res["R"], 2)
            j.at[r, "closed_date"] = str(d.index[res["exit_i"]].date())
        elif st == "noentry":
            j.at[r, "closed_date"] = str(d.index[res["exit_i"]].date())
        elif st == "open":
            j.at[r, "entry"] = round(res["entry"], 2)
    return j


def seed_demo_journal(frames, names):
    """للنموذج التجريبي فقط: نحاكي تشغيل البرنامج يومياً خلال آخر 45 يوم تداول."""
    j = pd.DataFrame(columns=JCOLS)
    for code, d in frames.items():
        for key, s in STRATEGIES.items():
            sig = s["fn"](d).fillna(False)
            for i in range(len(d) - 45, len(d)):
                if sig.iat[i]:
                    trig, stop, tgt = plan_levels(d.iloc[i])
                    j.loc[len(j)] = [str(d.index[i].date()), code, names[code], key, round(trig, 2),
                                     round(stop, 2), round(tgt, 2), "pending",
                                     None, None, None, None, None]
    return j

# ============================================================
# 7) التقرير
# ============================================================

def fmt(x, p=2):
    try:
        return f"{x:,.{p}f}"
    except Exception:
        return "—"


def sgn(x, p=2, suf=""):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    if abs(x) < 0.5 * 10 ** -p:
        x = 0.0
    return f"<bdi>{'+' if x > 0 else ''}{x:.{p}f}{suf}</bdi>"


def bd(x):
    return f"<bdi>{x}</bdi>"


def svg_equity(points, split_date, w=420, h=160):
    """منحنى تراكمي بوحدة R. points = [(date, cumR)] — يظلل فترة الاختبار."""
    if len(points) < 2:
        return '<div class="empty">لا توجد صفقات كافية للرسم</div>'
    xs = [p[0].timestamp() for p in points]; ys = [p[1] for p in points]
    x0, x1 = min(xs), max(xs); y0, y1 = min(0, min(ys)), max(0, max(ys))
    pad = (y1 - y0) * 0.12 or 1; y0 -= pad; y1 += pad
    L, Rr, T, B = 8, 46, 10, 22
    X = lambda x: L + (x - x0) / (x1 - x0 or 1) * (w - L - Rr)
    Y = lambda y: T + (y1 - y) / (y1 - y0) * (h - T - B)
    path = "M" + " L".join(f"{X(x):.1f},{Y(y):.1f}" for x, y in zip(xs, ys))
    sx = X(max(x0, min(x1, split_date.timestamp())))
    zero = Y(0)
    ticks = ""
    for v in np.linspace(y0 + pad, y1 - pad, 3):
        ticks += (f'<line x1="{L}" x2="{w-Rr}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" class="grid"/>'
                  f'<text x="{w-Rr+6}" y="{Y(v)+4:.1f}" class="ax">{v:+.0f}R</text>')
    yrs = ""
    for yr in range(pd.Timestamp(x0, unit="s").year + 1, pd.Timestamp(x1, unit="s").year + 1):
        t = pd.Timestamp(f"{yr}-01-01").timestamp()
        yrs += f'<text x="{X(t):.1f}" y="{h-6}" class="ax" text-anchor="middle">{yr}</text>'
    data = json.dumps([[str(pd.Timestamp(x, unit="s").date()), round(y, 2)] for x, y in zip(xs, ys)])
    return f'''<svg viewBox="0 0 {w} {h}" class="chart eq" data-pts='{data}' data-l="{L}" data-r="{Rr}" data-x0="{x0}" data-x1="{x1}" data-y0="{y0}" data-y1="{y1}" data-t="{T}" data-b="{B}">
<rect x="{sx:.1f}" y="{T}" width="{w-Rr-sx:.1f}" height="{h-T-B}" class="oos"/>
<text x="{sx+6:.1f}" y="{T+13}" class="ax oosl">فترة الاختبار</text>
{ticks}<line x1="{L}" x2="{w-Rr}" y1="{zero:.1f}" y2="{zero:.1f}" class="zero"/>
<path d="{path}" class="line s1"/>{yrs}
<line class="xh" y1="{T}" y2="{h-B}" x1="-10" x2="-10"/><circle class="dot" r="4" cx="-10" cy="-10"/></svg>'''


def svg_price(d, w=420, h=170):
    s = d.tail(120)
    xs = list(range(len(s)))
    ser = [("Close", "s1", "السعر"), ("SMA20", "s2", "متوسط 20"), ("SMA50", "s3", "متوسط 50")]
    vals = pd.concat([s[k] for k, _, _ in ser]).dropna()
    y0, y1 = vals.min(), vals.max(); pad = (y1 - y0) * 0.08 or 1; y0 -= pad; y1 += pad
    L, Rr, T, B = 8, 52, 8, 20
    X = lambda x: L + x / (len(s) - 1) * (w - L - Rr)
    Y = lambda y: T + (y1 - y) / (y1 - y0) * (h - T - B)
    out = ""
    for v in np.linspace(y0 + pad, y1 - pad, 3):
        out += (f'<line x1="{L}" x2="{w-Rr}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" class="grid"/>'
                f'<text x="{w-Rr+6}" y="{Y(v)+4:.1f}" class="ax">{v:.2f}</text>')
    for k, cls, _ in reversed(ser):
        pts = [(X(i), Y(v)) for i, v in enumerate(s[k].values) if not np.isnan(v)]
        out += f'<path d="M{" L".join(f"{a:.1f},{b:.1f}" for a, b in pts)}" class="line {cls}"/>'
    for i in range(12, len(s) - 8, 30):
        out += f'<text x="{X(i):.1f}" y="{h-5}" class="ax" text-anchor="middle">{s.index[i].strftime("%m/%d")}</text>'
    data = json.dumps([[str(s.index[i].date()), round(float(s.Close.iat[i]), 2),
                        None if np.isnan(s.SMA20.iat[i]) else round(float(s.SMA20.iat[i]), 2),
                        None if np.isnan(s.SMA50.iat[i]) else round(float(s.SMA50.iat[i]), 2)]
                       for i in range(len(s))])
    return f'''<svg viewBox="0 0 {w} {h}" class="chart px" data-pts='{data}' data-l="{L}" data-r="{Rr}" data-y0="{y0}" data-y1="{y1}" data-t="{T}" data-b="{B}">{out}
<line class="xh" y1="{T}" y2="{h-B}" x1="-10" x2="-10"/><circle class="dot" r="4" cx="-10" cy="-10"/></svg>'''


def why(vcls, a, b):
    """شرح الحكم بلغة بسيطة."""
    if vcls == "ok":
        return "اجتاز كل الشروط: ربح بعد التكلفة بثبات في فترة لم يرها، وصفقاته كافية."
    r = []
    if b["n"] < C.MIN_TRADES:
        r.append(f"صفقاته قليلة ({b['n']}) فلا يمكن الحكم عليه")
    if b["expR"] <= 0:
        r.append("لم يربح بعد خصم التكلفة في فترة الاختبار")
    elif b["pf"] < C.MIN_PROFIT_FACTOR:
        r.append("ربحه ضعيف مقارنة بخسائره")
    if b["expR"] > 0 and b["n"] >= C.MIN_TRADES and b["t"] < C.MIN_T_STAT:
        r.append("نتيجته الإيجابية قد تكون صدفة")
    if a["expR"] <= 0:
        r.append("لم يربح في فترة البناء")
    pre = "فيه أمل لكن لم يثبت: " if vcls == "watch" else "لا تعتمد عليه: "
    return pre + "، ".join(r) + "."


def build_report(ctx):
    S = ctx
    tpl = open(os.path.join(BASE, "template.html"), encoding="utf-8").read()

    # --- إشارات الغد
    uni_codes = S["uni_codes"]

    def make_cards(sigs):
        out = ""
        divided = False
        for s in sigs:
            vcls, vtxt = S["verdicts"][s["key"]]
            if vcls == "bad" and not divided and out:
                out += '<div class="divider">للاطلاع فقط — مؤشرات لم تثبت في الاختبار</div>'
                divided = True
            st = S["oos"][s["key"]]
            rr = (s["target"] - s["trigger"]) / (s["trigger"] - s["stop"])
            agree = (" · " + "، ".join(s["agree"])) if s.get("agree") else ""
            if s.get("also"):
                agree += ' · <span class="tag mut">ومعه: ' + "، ".join(s["also"]) + "</span>"
            vr = s.get("volr")
            vol = f" · سيولة {bd(f'{vr:.1f}×')}" if vr is not None and vr == vr else ""
            ext = "" if s["code"] in uni_codes else ' · <span class="tag mut">خارج قائمة المقاصد</span>'
            out += f'''<article class="sig {vcls}">
  <header><div><h3>{s["name"]}</h3><span class="code">{s["code"]}</span></div>
  <span class="badge {vcls}"><i></i>{vtxt}</span></header>
  <p class="strat">{STRATEGIES[s["key"]]["name"]}{agree}{ext}</p>
  <div class="lv">
    <div><small>دخول فوق</small><b>{fmt(s["trigger"])}</b></div>
    <div class="st"><small>وقف</small><b>{fmt(s["stop"])}</b><em>{sgn((s["stop"]/s["trigger"]-1)*100,1,"%")}</em></div>
    <div class="tg"><small>هدف</small><b>{fmt(s["target"])}</b><em>{sgn((s["target"]/s["trigger"]-1)*100,1,"%")}</em></div>
  </div>
  <footer>عائد/مخاطرة {rr:.1f} · صلاحية يوم واحد · مدة الصفقة {C.HOLD_DAYS} أيام{vol}<br>
  سجل المؤشر في فترة الاختبار: إصابة {st["win"]:.0f}% · متوسط {sgn(st["expR"],2,"R")} · {st["n"]} صفقة</footer>
</article>'''
        return out

    cards = make_cards(S["signals"]) or '<div class="empty big">لا توجد إشارات في قائمتك لجلسة الغد. عدم الدخول قرار أيضاً.</div>'
    if S["scan"]:
        scan_cards = make_cards(S["scan"])
    else:
        scan_cards = '<div class="empty big">لا توجد فرص من الماسح تجتاز شروط السيولة والاعتماد اليوم.</div>'
    scan_note = (f'فُحص {S["nscan"]} سهماً من قائمة المقاصد. يظهر هنا كل سهم انطبقت عليه شروط مؤشر وسيولته كافية، '
                 f'وعلى كل بطاقة وسم يبيّن حالة المؤشر: معتمد أو تحت المراقبة أو مرفوض.')

    # --- اللحظي
    intra_html = I.render(S.get("intra"), {"fmt": fmt, "sgn": sgn, "bd": bd, "svg": svg_equity, "why": why})
    _H = {"fmt": fmt, "sgn": sgn, "bd": bd, "svg": svg_equity, "why": why}
    if S.get("hourly"):
        intra_html += '<h2 class="sub">إطار الساعة (الأضمن حسب رأيك: صفقات أقل وحركة أكبر من التكلفة)</h2>' + I.render(S["hourly"], _H)

    # --- التطهير
    prow = ""
    for code, name, pu in S["universe"]:
        prow += (f'<tr data-n="{name} {code}"><td>{name}<span class="code"> {code}</span></td>'
                 f'<td>{bd(f"{pu:.2f}")}</td>'
                 f'<td><input type="number" min="0" inputmode="numeric" class="sh" data-c="{code}" data-p="{pu}" placeholder="0"></td>'
                 f'<td class="amt">—</td></tr>')

    # --- مختبر المؤشرات
    def own_html(key):
        o = S.get("own", {}).get(key)
        if not o:
            return ""
        vc, vt = o["v"]; a, b = o["is"], o["oos"]
        return (f'<div class="own"><div class="ownh"><b>بطريقة خروج صاحبه</b><span class="badge {vc}"><i></i>{vt}</span></div>'
                f'<p>{OWN[key]["txt"]}.</p>'
                f'<table class="st"><thead><tr><th></th><td>فترة البناء</td><td>فترة الاختبار</td></tr></thead>'
                f'<tr><th>عدد الصفقات</th><td>{a["n"]}</td><td>{b["n"]}</td></tr>'
                f'<tr><th>نسبة الإصابة</th><td>{a["win"]:.1f}%</td><td>{b["win"]:.1f}%</td></tr>'
                f'<tr><th>متوسط بوحدة R</th><td>{sgn(a["expR"],2)}</td><td>{sgn(b["expR"],2)}</td></tr>'
                f'<tr><th>معامل الربح</th><td>{fmt(a["pf"])}</td><td>{fmt(b["pf"])}</td></tr>'
                f'<tr><th>الدلالة الإحصائية t</th><td>{sgn(a["t"],1)}</td><td>{sgn(b["t"],1)}</td></tr>'
                f'</table><em>متوسط مدة الصفقة: {o["hold"]:.0f} يوم تداول</em></div>')

    lab, crs = "", ""
    base = S["base"]
    for key, s in STRATEGIES.items():
        vcls, vtxt = S["verdicts"][key]
        a, b = S["is"][key], S["oos"][key]
        edge = b["expR"] - base["expR"]
        row = lambda lbl, f: f'<tr><th>{lbl}</th><td>{f(a)}</td><td>{f(b)}</td></tr>'
        nsig = S.get("sigkeys", {}).get(key, 0)
        brief = (f'من كل 100 صفقة ربحت {b["win"]:.0f} · ' + ("النتيجة ربح" if b["expR"] > 0 else "النتيجة خسارة")
                 + (f' · <b class="pos">له إشارة اليوم ({nsig})</b>' if nsig else ''))
        card = f'''<article class="strat-card fc" data-v="{vcls}" data-s="{1 if nsig else 0}"><details>
  <summary><header><h3>{s["name"]}</h3><span class="badge {vcls}"><i></i>{vtxt}</span></header>
  <p class="brief">{brief}</p><span class="more-t">التفاصيل ▾</span></summary>
  {('<p class="who">🏆 ' + s["who"] + '</p>') if s.get("who") else ''}{('<p class="who">📚 ' + s["course"] + ' — ' + s["lesson"] + '</p>') if s.get("course") else ''}
  <p class="rule">{s["rule"]}</p>
  <p class="why {vcls}">{why(vcls, a, b)}</p>
  {svg_equity(S["curves"][key], S["split"])}
  <table class="st">
   <thead><tr><th></th><td>فترة البناء</td><td>فترة الاختبار</td></tr></thead>
   {row("عدد الصفقات", lambda x: x["n"])}
   {row("نسبة الإصابة", lambda x: f'{x["win"]:.1f}%')}
   {row("متوسط الصفقة", lambda x: sgn(x["exp"],2,"%"))}
   {row("متوسط بوحدة R", lambda x: sgn(x["expR"],2))}
   {row("معامل الربح", lambda x: fmt(x["pf"]))}
   {row("الدلالة الإحصائية t", lambda x: sgn(x["t"],1))}
   {row("أقصى تراجع", lambda x: f'{x["dd"]:.1f}R')}
  </table>
  <p class="edge">الأفضلية على الدخول العشوائي في فترة الاختبار: <b class="{'pos' if edge>0 else 'neg'}">{sgn(edge,2,"R")}</b> لكل صفقة</p>
  {own_html(key)}
</details></article>'''
        if s.get("course"):
            crs += card
        else:
            lab += card

    def lab_head(keys):
        ok = [STRATEGIES[k]["name"] for k in keys if S["verdicts"][k][0] == "ok"]
        wt = [STRATEGIES[k]["name"] for k in keys if S["verdicts"][k][0] == "watch"]
        bad = sum(1 for k in keys if S["verdicts"][k][0] == "bad")
        t = ("✅ الناجح: " + "، ".join(ok)) if ok else "لا يوجد مؤشر ناجح حالياً"
        if wt:
            t += " · 🟡 تحت المراقبة: " + "، ".join(wt)
        t += f" · ❌ مرفوض: {bad}"
        return (f'<div class="labsum">{t}</div><div class="chips lf"><button class="on" data-f="best">الأفضل</button>'
                f'<button data-f="sig">لها إشارة اليوم</button><button data-f="all">الكل</button></div>'
                f'<div class="empty lfe" style="display:none">لا يوجد ما يطابق هذا الاختيار الآن.</div>')
    lab = lab_head([k for k, v in STRATEGIES.items() if not v.get("course")]) + '<div class="grid">' + lab + '</div>'
    crs = lab_head([k for k, v in STRATEGIES.items() if v.get("course")]) + '<div class="grid">' + crs + '</div>'

    # --- السجل الحي
    j = S["journal"]
    closed = j[j.status.isin(["stop", "target", "time"])].copy()
    live_rows = ""
    for key, s in STRATEGIES.items():
        c = closed[closed.strategy == key]
        n = len(c); w = (c.ret.astype(float) > 0).sum()
        live_rows += (f'<tr><th>{s["name"]}</th><td>{n}</td><td class="pos">{w}</td><td class="neg">{n-w}</td>'
                      f'<td>{(w/n*100 if n else 0):.0f}%</td><td>{sgn(c.R.astype(float).mean() if n else 0,2)}</td></tr>')
    tot_n = len(closed); tot_w = int((closed.ret.astype(float) > 0).sum()) if tot_n else 0
    last_day = closed.closed_date.max() if tot_n else None
    today_c = closed[closed.closed_date == last_day] if last_day else closed.iloc[0:0]
    tw = int((today_c.ret.astype(float) > 0).sum()); tl = len(today_c) - tw
    pend = j[j.status.isin(["pending", "open"])]
    lab_names = {"stop": ("neg", "وقف"), "target": ("pos", "هدف"), "time": ("", "انتهت المدة"),
                 "noentry": ("mut", "لم تتفعّل"), "pending": ("mut", "بانتظار"), "open": ("", "مفتوحة")}
    jrows = ""
    for _, r in j.sort_values("signal_date", ascending=False).head(40).iterrows():
        cls, txt = lab_names.get(r.status, ("", r.status))
        ret = sgn(float(r.ret), 2, "%") if pd.notna(r.ret) else "—"
        jrows += (f'<tr><td>{bd(str(r.signal_date)[5:])}</td><td>{r["name"]}</td><td>{STRATEGIES[r.strategy]["name"]}</td>'
                  f'<td><span class="tag {cls}">{txt}</span></td><td class="{"pos" if pd.notna(r.ret) and float(r.ret)>0 else ("neg" if pd.notna(r.ret) else "")}">{ret}</td></tr>')

    # --- الصفقات المفتوحة والمنتظرة (مع الأسعار)
    lp = S.get("lastpx", {})
    orows = ""
    for _, r in pend.sort_values("signal_date", ascending=False).iterrows():
        isopen = r.status == "open"
        ent = float(r.entry) if isopen and pd.notna(r.entry) else float(r.trigger)
        px, pdte = lp.get(str(r.code), (None, ""))
        if isopen and px:
            pl = (px / ent - 1) * 100
            now_c = f'{fmt(px)}<small class="{"pos" if pl > 0 else "neg"}">{pl:+.1f}%</small>'
        else:
            now_c = "—" if not px else fmt(px)
        st = '<span class="tag">مفتوحة</span>' if isopen else '<span class="tag mut">تنتظر الدخول</span>'
        orows += (f'<tr><td class="nm"><b>{r["name"]}</b><small>{STRATEGIES[r.strategy]["name"]}</small><small>{st} · {bd(str(r.signal_date)[5:])}</small></td>'
                  f'<td class="n">{fmt(ent)}</td><td class="n neg">{fmt(float(r.stop))}</td><td class="n pos">{fmt(float(r.target))}</td><td class="n">{now_c}</td></tr>')
    open_html = ""
    if orows:
        open_html = ('<h3 id="openpos" class="subh">الصفقات المفتوحة والمنتظرة (' + str(len(pend)) + ')</h3>'
                     '<div class="panel"><table class="tb opt"><thead><tr><th>السهم</th><th>الدخول</th><th>الوقف</th><th>الهدف</th><th>الآن</th></tr></thead>'
                     f'<tbody>{orows}</tbody></table>'
                     '<p class="note">«تنتظر الدخول»: تُفتح الصفقة إذا تجاوز السعر سعر الدخول في الجلسة التالية، وتُلغى إن لم يتجاوزه. «الآن» = آخر إغلاق يومي (وهي صفقات وهمية للاختبار).</p></div>')

    # --- الأسهم
    stocks = ""
    for code, d in S["frames"].items():
        last = d.iloc[-1]; prev = d.iloc[-2]
        ch = (last.Close / prev.Close - 1) * 100
        trend = ("pos", "صاعد") if last.SMA20 > last.SMA50 and last.Close > last.SMA50 else \
                (("neg", "هابط") if last.SMA20 < last.SMA50 and last.Close < last.SMA50 else ("mut", "متذبذب"))
        dist = (last.HH20 / last.Close - 1) * 100
        ex = []
        if last.Close < last.LL10:
            ex.append(("neg", "خروج: كسر قاع 10 أيام (قاعدة خروج السلاحف)"))
        if last.Close < last.SMA50 and prev.Close >= prev.SMA50 and last.VOLR >= 1.5:
            ex.append(("neg", "خروج: كسر متوسط 50 بسيولة عالية (قاعدة أونيل)"))
        if last.STDIR == -1 and prev.STDIR == 1:
            ex.append(("neg", "خروج: سوبرتريند انقلب هابطاً"))
        if last.Close < last.CHAND:
            ex.append(("neg", "خروج: الإغلاق تحت وقف شاندلير"))
        if last.Close < last.SMA20 and prev.Close >= prev.SMA20:
            ex.append(("warn", "تنبيه: كسر متوسط 20 اليوم — شدّد الوقف"))
        if last.RSI >= 80 or last.Close > last.SMA20 * 1.15:
            ex.append(("warn", "تصريف جزئي: صعود مفرط (RSI عالٍ أو بعيد عن متوسط 20) — جنِ جزءاً من الربح"))
        if not ex:
            ex.append(("pos", "لا إشارة خروج — ابقَ مع الاتجاه"))
        trail = max(last.CHAND, last.LL10)
        exits = "".join(f'<li class="{k}">{t}</li>' for k, t in ex)
        exit_html = (f'<div class="exit"><small>التصريف والخروج (لمن يملك السهم)</small><ul>{exits}</ul>'
                     f'<em>وقف متحرك مقترح: <b>{fmt(trail)}</b> (الأعلى بين قاع 10 أيام ووقف شاندلير: قمة 22 يوماً − 3×ATR)</em></div>')
        stocks += f'''<article class="stock">
  <header><div><h3>{S["names"][code]}</h3><span class="code">{code}</span></div>
  <div class="px"><b>{fmt(last.Close)}</b><em class="{'pos' if ch>0 else 'neg'}">{sgn(ch,2,"%")}</em></div></header>
  {svg_price(d)}
  <div class="vals"><span><i style="background:var(--s1)"></i>السعر <b>{fmt(last.Close)}</b></span><span><i style="background:var(--s2)"></i>متوسط 20 <b>{fmt(last.SMA20)}</b></span><span><i style="background:var(--s3)"></i>متوسط 50 <b>{fmt(last.SMA50)}</b></span></div>
  <div class="chips">
    <span><small>الاتجاه</small><b class="{trend[0]}">{trend[1]}</b></span>
    <span><small>RSI</small><b>{last.RSI:.0f}</b></span>
    <span><small>السيولة / المتوسط</small><b>{last.VOLR:.1f}×</b></span>
    <span><small>المسافة لقمة 20 يوم</small><b>{sgn(dist,1,"%")}</b></span>
  </div>
  {exit_html}
</article>'''

    m = S.get("mkt")
    if m is None:
        mkt_html = ""
    elif m["ok"]:
        mname = "تاسي" if m.get("src") == "tasi" else "مؤشر السوق (محسوب من الأسهم)"
        mkt_html = f'<div class="mkt ok">✓ {mname} فوق متوسط 50 ({bd(m["date"])}) — السوق يسمح بإشارات الشراء</div>'
    else:
        mname = "تاسي" if m.get("src") == "tasi" else "مؤشر السوق (محسوب من الأسهم)"
        mkt_html = f'<div class="mkt bad">✕ {mname} تحت متوسط 50 ({bd(m["date"])}) — الفلتر أوقف إشارات الشراء عدا مؤشر «القوة النسبية» الذي يبحث عن الأسهم التي تعاكس السوق. عدم الدخول قرار أيضاً.</div>'
    best = max(STRATEGIES, key=lambda k: S["oos"][k]["expR"])
    nm, ns = len(S["signals"]), len(S["scan"])
    nok = sum(1 for v in S["verdicts"].values() if v[0] == "ok")
    if m is not None and not m["ok"]:
        t_cls, t_head, t_sub = "bad", "لا دخول غداً", "السوق تحت متوسطه، والفلتر أوقف إشارات الشراء."
    elif nm + ns:
        nms = "، ".join(dict.fromkeys(x["name"] for x in (S["signals"] + S["scan"])))
        t_cls, t_head, t_sub = "ok", f"{nm + ns} إشارة لجلسة الغد", nms
    else:
        t_cls, t_head, t_sub = "mut", "لا إشارات اليوم", "عدم الدخول قرار أيضاً."
    t_foot = f"المؤشرات المعتمدة: {nok} من {len(STRATEGIES)}" + ("" if nok else " — لا تُنفَّذ إشارة قبل أن يثبت مؤشرها")
    today_html = (f'<div class="tmr {t_cls}"><small>ماذا أفعل غداً؟</small><b>{t_head}</b>'
                  f'<span>{t_sub}</span><em>{t_foot}</em></div>')
    rep = {
        "{{OWNER}}": C.OWNER, "{{LAB}}": C.LAB_NAME,
        "{{ASOF}}": bd(S["asof"]), "{{GEN}}": bd(S["gen"]),
        "{{DEMO}}": '<div class="demo">نموذج للمعاينة ببيانات تجريبية مولّدة — الأرقام والأسعار لا تمثل أي سهم حقيقي</div>' if DEMO else "",
        "{{NSIG}}": str(len(S["signals"]) + len(S["scan"])), "{{NSTOCKS}}": str(S["nall"]),
        "{{NOK}}": str(sum(1 for v in S["verdicts"].values() if v[0] == "ok")),
        "{{LIVEACC}}": f'{(tot_w/tot_n*100 if tot_n else 0):.0f}%', "{{LIVEN}}": str(tot_n),
        "{{TODAYW}}": str(tw), "{{TODAYL}}": str(tl), "{{TODAYD}}": bd(last_day or "—"),
        "{{PEND}}": str(len(pend)),
        "{{BEST}}": STRATEGIES[best]["name"],
        "{{MKT}}": mkt_html, "{{MOVERS}}": movers_html(S.get("movers"), (m or {}).get("sk"), m, uni_codes, set(S["frames"].keys())), "{{TODAY}}": today_html, "{{INTRA}}": intra_html, "{{SCANCARDS}}": scan_cards, "{{SCANNOTE}}": scan_note, "{{PURROWS}}": prow, "{{NSTRAT}}": str(len(STRATEGIES)), "{{CARDS}}": cards, "{{LABCARDS}}": lab, "{{CRSCARDS}}": crs, "{{LIVEROWS}}": live_rows, "{{OPENPOS}}": open_html, "{{JROWS}}": jrows or
            '<tr><td colspan="5" class="empty">يبدأ السجل من أول تشغيل، ويكبر يوماً بعد يوم</td></tr>',
        "{{STOCKS}}": stocks,
        "{{BASEEXP}}": sgn(base["expR"], 2), "{{BASEWIN}}": f'{base["win"]:.0f}%',
        "{{SPLIT}}": bd(S["split"].date()), "{{YEARS}}": str(C.YEARS),
        "{{STOPATR}}": str(C.STOP_ATR), "{{TGTATR}}": str(C.TARGET_ATR), "{{HOLD}}": str(C.HOLD_DAYS),
        "{{COST}}": str(C.COST_PCT), "{{MINTR}}": str(C.MIN_TRADES), "{{MINPF}}": str(C.MIN_PROFIT_FACTOR),
        "{{MINT}}": str(C.MIN_T_STAT), "{{TRAIN}}": str(int(C.TRAIN_SPLIT * 100)),
        "{{TEST}}": str(100 - int(C.TRAIN_SPLIT * 100)),
    }
    for k, v in rep.items():
        tpl = tpl.replace(k, v)
    return tpl

# ============================================================
# 8) التشغيل
# ============================================================

def main():
    print(f"◆ {C.LAB_NAME} — {'وضع المعاينة التجريبي' if DEMO else 'بيانات حقيقية'}")
    names = {c: n for c, n in C.WATCHLIST}
    mine = [c for c, _ in C.WATCHLIST]
    universe = load_universe()
    uni_codes = {c for c, _, _ in universe}
    for c, n, _ in universe:
        names.setdefault(c, n)
    todo = list(C.WATCHLIST) + [(c, n) for c, n, _ in universe if c not in mine]
    # شموع الـ 5 دقائق أولاً: تُستخدم لسد الشمعة اليومية إن تأخر ياهو، ثم لطبقة اللحظي
    fresh5 = {}
    if not DEMO:
        try:
            fresh5 = I.fetch_5m([c for c, _ in todo])
            print(f"  ✓ لحظي: جُلبت شموع {len(fresh5)} سهماً")
        except Exception as e:
            print("  ! تعذّر جلب شموع 5 دقائق:", e)
    frames, patched = {}, 0
    for k, (code, name) in enumerate(todo):
        df, src = load_demo(code, k + 1) if DEMO else load_real(code)
        if df is None:
            continue
        df, np_ = patch_daily(df, fresh5.get(code))
        patched += bool(np_)
        try:
            frames[code] = add_indicators(df)
        except Exception as e:
            print(f"  ✗ {code}: تعذّر حساب المؤشرات ({e})"); continue
        if k < len(mine) or src != "live":
            print(f"  ✓ {code} {name}: {len(df)} يوم ({src})")
    print(f"  ✓ تم تحميل {len(frames)} من {len(todo)} سهماً" + (f" — بُنيت شمعة اليوم من شموع 5 دقائق لـ {patched} سهماً (تأخر ياهو)" if patched else ""))
    if not frames:
        print("لا توجد بيانات. تحقق من الاتصال بالإنترنت."); return

    # فلتر السوق (تاسي)
    mkt, mkt_info, mdf = None, None, None
    sk = sahmk_tasi()
    movers = sahmk_movers()
    if C.MARKET_FILTER:
        mdf, msrc = load_demo("TASI", 99) if DEMO else load_real("TASI", ticker=C.TASI_TICKER, index=True)
        if mdf is not None:
            mkt = mdf["Close"] > mdf["Close"].rolling(50).mean()
            mkt_info = {"ok": bool(mkt.iloc[-1]), "date": str(mkt.index[-1].date()), "src": "tasi"}
            print(f"  ✓ فلتر تاسي ({msrc}): {'يسمح' if mkt_info['ok'] else 'يوقف'} الشراء")
        else:
            # بديل: مؤشر السوق محسوباً من متوسط حركة الأسهم المحمّلة (وزن متساوٍ)
            closes = pd.DataFrame({c: d["Close"] for c, d in frames.items()})
            ret = closes.pct_change().clip(-0.2, 0.2).mean(axis=1).fillna(0)
            idx_ = (1 + ret).cumprod()
            mkt = idx_ > idx_.rolling(50).mean()
            mkt_info = {"ok": bool(mkt.iloc[-1]), "date": str(mkt.index[-1].date()), "src": "breadth"}
            print(f"  ✓ تعذّر تحميل تاسي؛ استُخدم مؤشر السوق المحسوب من الأسهم: {'يسمح' if mkt_info['ok'] else 'يوقف'} الشراء")

    if sk is None and C.MARKET_FILTER and mdf is not None and len(mdf) > 1:     # بديل مجاني إن توقفت حصة «سهمك»
        v, pv = float(mdf["Close"].iat[-1]), float(mdf["Close"].iat[-2])
        sk = {"value": v, "chg": (v / pv - 1) * 100, "pts": v - pv, "date": str(mdf.index[-1].date()),
              "label": "إغلاق آخر جلسة · ياهو", "n": 0, "hist": mdf["Close"]}
        print("  ✓ تاسي من ياهو (بديل)")
    if sk is None and mkt_info is not None and mkt_info.get("src") == "breadth":
        _c = pd.DataFrame({c: d["Close"] for c, d in frames.items()})
        _r = float(_c.pct_change().clip(-0.2, 0.2).mean(axis=1).iloc[-1]) * 100
        sk = {"value": None, "chg": _r, "pts": None, "date": mkt_info["date"],
              "label": "مؤشر السوق من أسهمنا (متوسط حركتها) · آخر جلسة", "n": 0, "hist": None}
        print("  ✓ مؤشر السوق من أسهمنا (بديل)")
    if movers is None:
        _nm = {c: n for c, n in todo}
        movers = movers_from_frames(frames, _nm)
        if movers:
            print("  ✓ أعلى الأسهم من بياناتنا (بديل)")
    if mkt_info is not None and sk:
        mkt_info["sk"] = sk

    global MKT_IDX
    try:
        if C.MARKET_FILTER and mdf is not None:
            MKT_IDX = mdf["Close"]
        else:
            _cl = pd.DataFrame({c: d["Close"] for c, d in frames.items()})
            MKT_IDX = (1 + _cl.pct_change().clip(-0.2, 0.2).mean(axis=1).fillna(0)).cumprod()
    except Exception as e:
        print("  ! تعذّر بناء مؤشر السوق للقوة النسبية:", e)

    # تاريخ الفصل بين فترة البناء وفترة الاختبار (موحّد لكل الأسهم)
    all_dates = sorted(set().union(*[set(d.index) for d in frames.values()]))
    split = all_dates[int(len(all_dates) * C.TRAIN_SPLIT)]

    IS, OOS, curves, verdicts = {}, {}, {}, {}
    for key, s in STRATEGIES.items():
        tr = []
        for code, d in frames.items():
            _sg = s["fn"](d).fillna(False)
            tr += backtest(d, _sg if s.get("nogate") else gate(_sg, d, mkt), code)
        tr.sort(key=lambda t: t["date"])
        IS[key] = stats([t for t in tr if t["date"] < split])
        OOS[key] = stats([t for t in tr if t["date"] >= split])
        verdicts[key] = verdict(IS[key], OOS[key])
        cum = np.cumsum([t["R"] for t in tr])
        curves[key] = list(zip([t["date"] for t in tr], cum))
        print(f"  ▸ {s['name']}: اختبار {OOS[key]['n']} صفقة، إصابة {OOS[key]['win']:.0f}%، "
              f"متوسط {OOS[key]['expR']:+.2f}R → {verdicts[key][1]}")
    OWNR = {}
    for key, spec in OWN.items():
        st_ = STRATEGIES[key]; tr = []
        for code, d in frames.items():
            tr += backtest_own(d, gate(st_["fn"](d).fillna(False), d, mkt), code, spec)
        tr.sort(key=lambda t: t["date"])
        a_, b_ = stats([t for t in tr if t["date"] < split]), stats([t for t in tr if t["date"] >= split])
        hd = float(np.mean([t["exit_i"] - t["entry_i"] for t in tr])) if tr else 0
        OWNR[key] = {"is": a_, "oos": b_, "v": verdict(a_, b_), "hold": hd}
        print(f"  ▸ {st_['name']} (بخروج صاحبه): اختبار {b_['n']} صفقة، إصابة {b_['win']:.0f}%، "
              f"متوسط {b_['expR']:+.2f}R، معامل ربح {b_['pf']:.2f}، مدة {hd:.0f} يوماً → {OWNR[key]['v'][1]}")
    bl = []
    for code, d in frames.items():
        bl += [t for t in baseline(d, code, gate(pd.Series(True, index=d.index), d, mkt)) if t["date"] >= split]
    base = stats(bl)

    # إشارات الغد: من آخر جلسة لكل سهم، مرتبة بقوة المؤشر
    asof = max(d.index[-1] for d in frames.values())
    weight = {"ok": 2, "watch": 1, "bad": 0}
    signals = []
    blocked = bool(mkt_info) and not mkt_info["ok"]
    for code, d in frames.items():
        if d.index[-1] != asof:
            continue
        for key, s_ in STRATEGIES.items():
            if blocked and not s_.get("nogate"):
                continue
            if bool(s_["fn"](d).fillna(False).iat[-1]):
                trig, stop, tgt = plan_levels(d.iloc[-1])
                agree = [b["name"] for b in CORE.values() if bool(b["fn"](d).fillna(False).iat[-1])] if key == "council" else None
                signals.append({"code": code, "name": names[code], "key": key, "date": str(asof.date()),
                                "trigger": trig, "stop": stop, "target": tgt,
                                "w": weight[verdicts[key][0]], "e": OOS[key]["expR"],
                                "volr": float(d["VOLR"].iat[-1]), "agree": agree})
    signals.sort(key=lambda x: (-x["w"], -x["e"]))
    sigkeys = {}
    for x in signals:
        sigkeys[x["key"]] = sigkeys.get(x["key"], 0) + 1

    def pick(sigs):
        cc = {x["code"] for x in sigs if x["key"] == "council"}
        sigs = [x for x in sigs if x["key"] == "council" or x["code"] not in cc]
        # بطاقة واحدة لكل سهم: أقوى مؤشر، وتُذكر بقية المؤشرات التي اتفقت معه
        first, out = {}, []
        for x in sigs:
            if x["code"] in first:
                first[x["code"]].setdefault("also", []).append(STRATEGIES[x["key"]]["name"])
            else:
                first[x["code"]] = x; out.append(x)
        return out

    sig_mine = [x for x in signals if x["code"] in mine]
    display = pick(sig_mine)
    # الماسح: بقية السوق (النقي شرعاً) — بشرط سيولة كافية ومؤشر غير مرفوض
    sig_scan_all = pick([x for x in signals if x["code"] not in mine])
    def liquid(x):
        d = frames[x["code"]]
        return float((d["Close"] * d["Volume"]).rolling(20).mean().iat[-1]) >= C.SCAN_MIN_VALUE
    scan_ok = [x for x in sig_scan_all if liquid(x)][:C.SCAN_TOP]   # كل سهم انطبقت شروطه يظهر، ووسم المؤشر يبيّن حالته
    scan_hidden = len(sig_scan_all) - len(scan_ok)
    print(f"  ▸ الماسح: {len(sig_scan_all)} إشارة، عُرض منها {len(scan_ok)}")

    # طبقة اللحظي: شموع 5 دقائق (متأخرة ~15 دقيقة) -> 15 دقيقة، صفقات وهمية
    ictx = None
    try:
        codes_all = list(frames.keys())
        if DEMO:
            f5 = I.demo_frames(codes_all[:40])
        else:
            fresh = {c: v for c, v in fresh5.items() if c in frames} or I.fetch_5m(codes_all)
            n_sh = I.store(fresh)
            print(f"  ✓ لحظي: حُدِّث {n_sh} ملف يومي")
            f5 = I.load_store()
        ictx = I.run(f5, names, stats, verdict)
        if ictx and not DEMO:
            import json
            vj = {k: {"cls": v["verdict"][0], "txt": v["verdict"][1], "expR": float(v["oos"]["expR"]), "n": int(v["oos"]["n"])}
                  for k, v in ictx["res"].items()}
            os.makedirs(os.path.join(BASE, "data"), exist_ok=True)
            json.dump(vj, open(os.path.join(BASE, "data", "intraday_verdicts.json"), "w", encoding="utf-8"), ensure_ascii=False)
    except Exception as e:
        print("  ! تعذّر تشغيل طبقة اللحظي:", e)

    # إطار الساعة (سنتان من شموع الساعة)
    hctx = None
    if not DEMO:
        try:
            h1 = HR.fetch_1h(list(frames.keys()))
            print(f"  ✓ ساعة: جُلبت شموع {len(h1)} سهماً")
            hctx = HR.run(h1, names, stats, verdict)
        except Exception as e:
            print("  ! تعذّر تشغيل إطار الساعة:", e)

    j = seed_demo_journal(frames, names) if DEMO and not os.path.exists(journal_path()) else load_journal()
    j = update_journal(j, frames, names, sig_mine + [x for x in scan_ok if x["w"] >= 1])
    j.to_csv(journal_path(), index=False, encoding="utf-8-sig")

    html = build_report({
        "sigkeys": sigkeys, "movers": movers, "hourly": hctx, "intra": ictx, "signals": display, "scan": scan_ok, "scan_hidden": scan_hidden, "nscan": len([c for c in frames if c in uni_codes]),
        "nall": len(frames), "universe": universe, "uni_codes": uni_codes, "mkt": mkt_info, "verdicts": verdicts, "own": OWNR, "is": IS, "oos": OOS, "curves": curves,
        "split": split, "base": base, "journal": j, "frames": {c: frames[c] for c in mine if c in frames}, "names": names,
        "lastpx": {c: (float(d["Close"].iat[-1]), str(d.index[-1].date())) for c, d in frames.items() if len(d)},
        "asof": str(asof.date()), "gen": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
    })
    out_dir = C.OUTPUT_DIR if os.path.isabs(C.OUTPUT_DIR) else os.path.join(BASE, C.OUTPUT_DIR)
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "stock_lab_DEMO.html" if DEMO else "stock_lab_report.html")
    open(out, "w", encoding="utf-8").write(html)
    print(f"◆ إشارات الغد: {len(display)} — التقرير: {out}")


if __name__ == "__main__":
    main()
