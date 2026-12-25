# -*- coding: utf-8 -*-
"""الجلسة الآن: آخر شموع 5 دقائق (متأخرة ~15 دقيقة) -> إشارات اللحظي الظاهرة حالياً + حالة قائمتي.
يُشغَّل كل 10 دقائق أثناء الجلسة: python live.py --out _site/live.html"""
import os, re, sys, json, html, datetime as dt
import pandas as pd
import config as C
import intraday as I

BASE = os.path.dirname(os.path.abspath(__file__))
DEMO = "--demo" in sys.argv


EXTRA = '''<style>.wlb{overflow-x:auto;background:#fff;border:1px solid rgba(120,150,200,.2);border-radius:16px;padding:4px 6px}
table.wl{width:100%;border-collapse:collapse;font-size:14.5px}table.wl th{font-size:12.5px;color:#7b8794;font-weight:600;text-align:center;padding:8px 4px;white-space:nowrap}
table.wl td{padding:9px 4px;border-top:1px solid rgba(120,150,200,.15);text-align:center}table.wl td.nm{text-align:right}
table.wl td.nm b{display:block;font-size:15px}table.wl td.nm small{color:#7b8794;font-size:12px}
table.wl td.n{direction:ltr;unicode-bidi:isolate;font-variant-numeric:tabular-nums}table.wl .pos{color:#0b8f4d}table.wl .neg{color:#d23b3b}
.wln{font-size:12.5px;color:#7b8794;margin:8px 4px}</style>
<script>if(window.top!==window){document.addEventListener('DOMContentLoaded',function(){var a=document.querySelector('.livelink');if(a)a.style.display='none'})}</script>
'''


def arg(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def e(x):
    return html.escape(str(x))


def saved_closes(name):
    """إغلاقات رسمية محفوظة في data/ (تشمل مزاد الإغلاق، بخلاف آخر شمعة 5 دقائق)."""
    p = os.path.join(BASE, "data", name + ".csv")
    if not os.path.exists(p):
        return None
    x = pd.read_csv(p, index_col=0, parse_dates=True)["Close"].dropna().sort_index()
    return x if len(x) else None


def close_before(closes, day, prev_day):
    """إغلاق الجلسة السابقة لـ day، أو None إن لم يصل ملفنا إلى prev_day. لا نعوّضه بشمعة 5 دقائق."""
    if closes is None:
        return None
    x = closes[closes.index < pd.Timestamp(day)]
    if x.empty or x.index[-1] < pd.Timestamp(prev_day) or x.iloc[-1] <= 0:
        return None
    return float(x.iloc[-1])


def day_quote(code, d, now):
    """(آخر سعر، إغلاق الجلسة السابقة) ليوم آخر شمعة. بعد انتهاء الجلسة يُؤخذ الإغلاق الرسمي إن كان محفوظاً."""
    days = d.index.normalize()
    day = days[-1]
    before = days[days < day]
    if len(before) == 0:
        return float(d["Close"].iloc[-1]), None
    closes = saved_closes(code)
    px = float(d["Close"].iloc[-1])
    done = day.date() < now.date() or now.hour * 60 + now.minute >= 15 * 60 + 20
    if done and closes is not None and day in closes.index:
        px = float(closes.loc[day])
    return px, close_before(closes, day, before[-1])


def yahoo_tasi(now):
    """بديل بلا حصة: تاسي من ياهو (شموع 5 دقائق ثم اليومي)."""
    try:
        import yfinance as yf
        t = yf.Ticker(C.TASI_TICKER)
        h = t.history(period="5d", interval="5m")
        if h is None or h.empty:
            h = t.history(period="10d", interval="1d")
        if h is None or len(h) < 2:
            return None
        idx = h.index.tz_convert("Asia/Riyadh") if getattr(h.index, "tz", None) is not None else h.index
        days = pd.Series(idx.date, index=h.index)
        lastd = days.iloc[-1]
        prev = h["Close"][days < lastd]
        if prev.empty:
            return None
        v = float(h["Close"].iloc[-1])
        pv = close_before(saved_closes("tasi_sahmk"), lastd, days[days < lastd].iloc[-1])
        live = lastd == now.date() and 10 <= now.hour < 15
        return {"value": v, "chg": (v / pv - 1) * 100 if pv else None, "pts": v - pv if pv else None, "date": str(lastd),
                "label": ("أثناء الجلسة · ياهو" if live else "إغلاق آخر جلسة · ياهو")}
    except Exception as ex:
        print("  ! تاسي من ياهو:", str(ex)[:80])
        return None


PX_KEEP = 30          # جلسات تبقى في site/px لمنصة التداول الوهمي


def write_px(f5, snap, outdir, now):
    """أسعار منصة التداول الوهمي: site/px/<التاريخ>.json لكل جلسة، وindex.json لآخر تحديث.

    الشمعة [رقمها من 10:00 كل 5 دقائق، افتتاح، أعلى، أدنى، إغلاق، حجم]، ورقم 62 هو إغلاق المزاد 15:10.
    final تعني أن الجلسة اكتملت ولن تتغير.
    """
    folder = os.path.join(outdir, "px")
    os.makedirs(folder, exist_ok=True)
    tasi = saved_closes("tasi_sahmk")
    days, closes = {}, {}
    for c, d in f5.items():
        if d.empty:
            continue
        closes[c] = saved_closes(c)
        for ts, o, h, l, x, v in d[["Open", "High", "Low", "Close", "Volume"]].itertuples():
            i = (ts.hour * 60 + ts.minute - 600) // 5
            if 0 <= i < 62:
                days.setdefault(ts.normalize(), {}).setdefault(c, []).append(
                    [i, round(o, 3), round(h, 3), round(l, 3), round(x, 3), int(v) if v == v else 0])
    for day, s in days.items():
        final = day.date() < now.date() or (tasi is not None and day in tasi.index)
        if final:
            for c, bars in s.items():
                x = closes[c]
                # الملف اليومي معدّل بالتوزيعات: فرق أكبر من 3% عن آخر شمعة ليس مزاد إغلاق
                if x is not None and day in x.index and abs(x[day] / bars[-1][4] - 1) < 0.03:
                    bars.append([62] + [round(float(x[day]), 3)] * 4 + [0])
        name = str(day.date())
        with open(os.path.join(folder, name + ".json"), "w", encoding="utf-8") as f:
            json.dump({"day": name, "final": bool(final), "s": s}, f, separators=(",", ":"))
    files = sorted(x for x in os.listdir(folder) if re.fullmatch(r"\d{4}-\d\d-\d\d\.json", x))
    for old in files[:-PX_KEEP]:
        os.remove(os.path.join(folder, old))
    live = None
    if snap:
        sig = {}
        for x in snap["sigs"]:
            sig.setdefault(x["code"], {})[x["key"]] = x["t0"]
        live = {"day": str(snap["last"].date()), "sig": sig}
    with open(os.path.join(folder, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"asof": max(d.index[-1] for d in f5.values() if not d.empty).strftime("%Y-%m-%d %H:%M"),
                   "days": [x[:-5] for x in files[-PX_KEEP:]], "live": live}, f, separators=(",", ":"))
    print("px:", len(files), "جلسة")


def write_market(f5, names, uni_codes, mine, outdir, now):
    """يكتب market_frag.html: تاسي من «سهمك» (طلب واحد) + أعلى الأسهم محسوبة من شموع 5 دقائق (بلا حصة)."""
    import lab
    frag_path = os.path.join(outdir, "market_frag.html")
    last_bar = max((d.index[-1] for d in f5.values() if not d.empty), default=None)
    tasi = saved_closes("tasi_sahmk")
    if last_bar is not None and tasi is not None and pd.Timestamp(last_bar).normalize() in tasi.index:
        # إغلاق هذه الجلسة الرسمي محفوظ، والصفحة الرئيسية تعرضه: ملف فارغ يبقيها كما هي
        open(frag_path, "w", encoding="utf-8").write("")
        print("market_frag: فارغ، الإغلاق الرسمي في الصفحة الرئيسية")
        return
    sk = lab.sahmk_tasi() if (now.minute // 5) % 2 == 0 else None     # «سهمك» كل 10 دقائق فقط لحفظ الحصة
    if sk:
        sk["label"] = "أثناء الجلسة · متأخر 15 دقيقة"
    else:
        sk = yahoo_tasi(now)
    rows = []
    gl = max((d.index[-1] for d in f5.values() if not d.empty), default=None)
    if gl is not None:
        day = pd.Timestamp(gl).normalize()
        for c, d in f5.items():
            if d.empty or c not in names:
                continue
            ix = d.index.normalize()
            t, pv = d[ix == day], d[ix < day]
            if t.empty or pv.empty:
                continue
            px, pdc = day_quote(c, d, now)
            if pdc is None:
                continue
            rows.append({"symbol": c, "name": names[c], "price": px, "change_percent": (px / pdc - 1) * 100,
                         "volume": float(t["Volume"].sum()), "value": float((t["Close"] * t["Volume"]).sum())})
    if sk is None and rows:
        sk = {"value": None, "chg": sum(r["change_percent"] for r in rows) / len(rows), "pts": None, "date": str(now.date()),
              "label": "مؤشر السوق من أسهمنا (متوسط حركتها) · متأخر 15 دقيقة"}
    if sk and rows and (sk.get("raw") or {}).get("advancing") is None:
        sk["br"] = {"up": sum(1 for r in rows if r["change_percent"] > 0.005), "down": sum(1 for r in rows if r["change_percent"] < -0.005)}
        sk["br"]["flat"] = len(rows) - sk["br"]["up"] - sk["br"]["down"]
    mv = {}
    if rows:
        mv["gainers"] = sorted(rows, key=lambda r: -r["change_percent"])[:7]
        mv["losers"] = sorted(rows, key=lambda r: r["change_percent"])[:7]
        mv["volume"] = sorted(rows, key=lambda r: -r["volume"])[:7]
        mv["value"] = sorted(rows, key=lambda r: -r["value"])[:7]
    mkt = None
    try:
        m = re.search(r'<span class="st (ok|bad)">', open(os.path.join(outdir, "index.html"), encoding="utf-8").read())
        if m:
            mkt = {"ok": m.group(1) == "ok"}
    except Exception:
        pass
    frag = lab.movers_html(mv or None, sk, mkt, uni_codes, mine, asof=now.strftime("%H:%M"), src="أسهمنا (قائمتك + المقاصد)")
    open(frag_path, "w", encoding="utf-8").write(frag or "")
    print("market_frag:", len(frag or ""), "حرفاً")


def main():
    out = arg("--out", os.path.join(BASE, "live.html"))
    uni = pd.read_csv(os.path.join(BASE, C.UNIVERSE_FILE), dtype={"code": str}, encoding="utf-8-sig")
    names = {c: n for c, n in C.WATCHLIST}
    for _, r in uni.iterrows():
        names.setdefault(r.code.strip(), r["name"].strip())
    mine = [c for c, _ in C.WATCHLIST]
    codes = list(dict.fromkeys(mine + [c.strip() for c in uni.code]))
    if DEMO:
        f5 = I.demo_frames(codes[:40])
    else:
        f5 = I.fetch_5m(codes, period="5d")
    print(f"جُلبت شموع {len(f5)} سهماً")
    vpath = os.path.join(BASE, "data", "intraday_verdicts.json")
    verd = json.load(open(vpath, encoding="utf-8")) if os.path.exists(vpath) else {}
    snap = I.snapshot(f5, names, set(mine), verd) if f5 else None

    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(hours=3)
    tpl = open(os.path.join(BASE, "template.html"), encoding="utf-8").read()
    head = re.search(r"<head>.*?</head>", tpl, re.S).group(0)
    head = re.sub(r"<title>.*?</title>", "<title>الجلسة الآن — مختبر الأسهم</title>", head)
    if snap is None:
        body = '<div class="empty big">لا توجد شموع حالياً. السوق مغلق أو البيانات غير متاحة. تعمل الصفحة أثناء الجلسة (10 صباحاً إلى 3 عصراً، الأحد إلى الخميس).</div>'
        asof = "—"
    else:
        last = snap["last"]
        asof = last.strftime("%Y-%m-%d %H:%M")
        stale = (now - last.to_pydatetime()).total_seconds() / 60
        state = "الجلسة جارية" if stale < 40 and 10 <= now.hour < 15 else "آخر بيانات متاحة (السوق مغلق أو متأخر)"
        sigs = snap["sigs"]
        def rank(x):
            v = verd.get(x["key"], {"cls": "bad", "expR": -9})
            return (not x["active"], -{"ok": 2, "watch": 1, "bad": 0}[v["cls"]], not x["mine"], x["t"])
        sigs.sort(key=rank)
        good = [x for x in sigs if x["active"]]
        rest = [x for x in sigs if not x["active"]]

        def card(x):
            v = verd.get(x["key"], {"cls": "bad", "txt": "غير مختبر"})
            s = I.ISTRAT[x["key"]]
            atr = x["atr"]
            ago = "قائمة الآن" if x["active"] else "انتهت"
            return f'''<article class="sig {v["cls"]}">
  <header><div><h3>{e(x["name"])}</h3><span class="code">{e(x["code"])}{" · قائمتي" if x["mine"] else ""}</span></div>
  <span class="badge {v["cls"]}"><i></i>{e(v["txt"])}</span></header>
  <p class="strat">{e(s["name"])} · ظهرت {e(x["t"])} · {ago}{" · تكررت " + str(x["n"]) + " مرات" if x["n"] > 1 else ""}</p>
  <div class="lv"><div><small>سعر الإشارة</small><b>{x["px"]:.2f}</b></div>
  <div class="st"><small>وقف تقريبي</small><b>{x["px"] - atr:.2f}</b></div>
  <div class="tg"><small>هدف تقريبي</small><b>{x["px"] + 1.5 * atr:.2f}</b></div></div>
  <footer>صفقة وهمية بتأخر 15 دقيقة · الخروج بالوقف أو الهدف أو إغلاق الجلسة{" · حجم " + format(x["rvol"], ".1f") + "×" if x["rvol"] else ""}</footer>
</article>'''
        for r_ in snap["rows"]:
            px_, pdc_ = day_quote(r_["code"], f5[r_["code"]], now)
            r_["px"], r_["chg"] = px_, (px_ / pdc_ - 1) * 100 if pdc_ else None
        body = f'<div class="tmr {"ok" if good else "mut"}"><small>{e(state)}</small><b>{len(good)} إشارة قائمة الآن</b>' \
               f'<span>آخر شمعة <bdi>{e(asof)}</bdi> · الأسعار متأخرة نحو 10 إلى 15 دقيقة. التنفيذ والسعر اللحظي في تطبيق سهم.</span>' \
               f'<em>{len(rest)} إشارة ظهرت اليوم وانتهت شروطها (تبقى مسجّلة بوقت ظهورها)</em></div>'
        order = {c: i for i, c in enumerate(mine)}
        wl = sorted(snap["rows"], key=lambda r: order.get(r["code"], 99))
        def f(v, spec):
            return "—" if v is None else format(v, spec)
        trs = ""
        for r in wl:
            ch = r["chg"]; cls = "pos" if (ch or 0) > 0 else ("neg" if (ch or 0) < 0 else "")
            vw = r["vwap"]
            trs += (f'<tr><td class="nm"><b>{e(r["name"])}</b><small>{e(r["code"])}</small></td><td class="n">{r["px"]:.2f}</td>'
                    f'<td class="n {cls}">{"—" if ch is None else format(ch, "+.2f") + "%"}</td>'
                    f'<td class="n">{f(r["rvol"], ".1f")}×</td><td class="n {"pos" if vw > 0 else "neg"}">{format(vw, "+.1f")}%</td></tr>')
        if trs:
            body += ('<h2 class="sub">أسهم قائمتي الآن</h2><div class="wlb"><table class="wl"><thead><tr><th>السهم</th><th>السعر</th>'
                     '<th>التغيّر</th><th>الحجم</th><th>عن VWAP</th></tr></thead><tbody>' + trs +
                     '</tbody></table></div><p class="wln">التغيّر عن إغلاق أمس. الحجم النسبي: حجم الشمعة مقارنة بالمعتاد في الوقت نفسه. VWAP: متوسط سعر اليوم مرجّحاً بالحجم.</p>')
        body += '<h2 class="sub">إشارات قائمة الآن</h2><div class="grid">' + ("".join(card(x) for x in good[:20]) or
                '<div class="empty big">لا توجد إشارة قائمة الآن.</div>') + '</div>'
        if rest:
            body += '<h2 class="sub">ظهرت اليوم وانتهت (' + str(len(rest)) + ')</h2><div class="grid">' + \
                    "".join(card(x) for x in rest[:40]) + '</div>'
    page = f'''<!doctype html><html lang="ar" dir="rtl">{head}<body>
<div class="top"><div class="wrap"><div class="brand"><div><h1>الجلسة الآن <span>◆</span></h1>
<div class="owner">{e(C.OWNER)}</div></div><div class="asof">آخر شمعة<b><bdi>{e(asof)}</bdi></b>حُدِّث <bdi>{now.strftime("%H:%M")}</bdi></div></div>
<a class="livelink" href="index.html" target="_top">← المختبر الكامل</a></div></div>
<main class="wrap" style="padding-top:16px">{body}
<div class="foot">أسعار Yahoo متأخرة عن السوق. هذه مراقبة وصفقات وهمية وليست توصية ولا نصيحة استثمارية.</div></main>
{EXTRA}
<meta http-equiv="refresh" content="300"></body></html>'''
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    open(out, "w", encoding="utf-8").write(page)
    print("تم:", out)
    try:
        if not DEMO and f5:
            write_px(f5, snap, os.path.dirname(os.path.abspath(out)), now)
    except Exception as ex:
        print("  ! تعذّر تحديث أسعار المنصة:", str(ex)[:120])
    try:
        if not DEMO and f5:
            write_market(f5, names, set(str(c).strip() for c in uni.code), set(mine), os.path.dirname(os.path.abspath(out)), now)
    except Exception as ex:
        print("  ! تعذّر تحديث السوق:", str(ex)[:120])


if __name__ == "__main__":
    main()
