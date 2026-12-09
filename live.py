# -*- coding: utf-8 -*-
"""الجلسة الآن: آخر شموع 5 دقائق (متأخرة ~15 دقيقة) -> إشارات اللحظي الظاهرة حالياً + حالة قائمتي.
يُشغَّل كل 10 دقائق أثناء الجلسة: python live.py --out _site/live.html"""
import os, re, sys, json, html, datetime as dt
import pandas as pd
import config as C
import intraday as I

BASE = os.path.dirname(os.path.abspath(__file__))
DEMO = "--demo" in sys.argv


def arg(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def e(x):
    return html.escape(str(x))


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
            return (-{"ok": 2, "watch": 1, "bad": 0}[v["cls"]], not x["mine"], -v["expR"])
        sigs.sort(key=rank)
        good = [x for x in sigs if verd.get(x["key"], {"cls": "bad"})["cls"] != "bad"]
        rest = [x for x in sigs if x not in good]

        def card(x):
            v = verd.get(x["key"], {"cls": "bad", "txt": "غير مختبر"})
            s = I.ISTRAT[x["key"]]
            atr = x["atr"]
            ago = "الشمعة الأخيرة" if x["ago"] == 0 else "قبل شمعة"
            return f'''<article class="sig {v["cls"]}">
  <header><div><h3>{e(x["name"])}</h3><span class="code">{e(x["code"])}{" · قائمتي" if x["mine"] else ""}</span></div>
  <span class="badge {v["cls"]}"><i></i>{e(v["txt"])}</span></header>
  <p class="strat">{e(s["name"])} · ظهرت {e(x["t"])} ({ago})</p>
  <div class="lv"><div><small>سعر الإشارة</small><b>{x["px"]:.2f}</b></div>
  <div class="st"><small>وقف تقريبي</small><b>{x["px"] - atr:.2f}</b></div>
  <div class="tg"><small>هدف تقريبي</small><b>{x["px"] + 1.5 * atr:.2f}</b></div></div>
  <footer>صفقة وهمية بتأخر 15 دقيقة · الخروج بالوقف أو الهدف أو إغلاق الجلسة{" · حجم " + format(x["rvol"], ".1f") + "×" if x["rvol"] else ""}</footer>
</article>'''
        body = f'<div class="tmr {"ok" if good else "mut"}"><small>{e(state)}</small><b>{len(good)} إشارة لمؤشرات مقبولة</b>' \
               f'<span>آخر شمعة <bdi>{e(asof)}</bdi> · الأسعار متأخرة نحو 10 إلى 15 دقيقة. التنفيذ والسعر اللحظي في تطبيق سهم.</span>' \
               f'<em>{len(rest)} إشارة أخرى لمؤشرات غير معتمدة (للمراقبة فقط)</em></div>'
        body += '<h2 class="sub">إشارات الآن</h2><div class="grid">' + ("".join(card(x) for x in good[:20]) or
                '<div class="empty big">لا إشارات لمؤشرات مقبولة الآن. عدم الدخول قرار أيضاً.</div>') + '</div>'
        if rest:
            body += '<details class="more"><summary>إشارات لمؤشرات غير معتمدة (' + str(len(rest)) + ')</summary><div class="grid">' + \
                    "".join(card(x) for x in rest[:30]) + '</div></details>'
        rows = sorted(snap["rows"], key=lambda r: -(abs(r["chg"]) if r["chg"] is not None else 0))
        tr = ""
        for r in rows:
            cc = "pos" if (r["chg"] or 0) > 0 else "neg"
            tr += (f'<tr><td>{e(r["name"])}<span class="code"> {e(r["code"])}</span></td><td><bdi>{r["px"]:.2f}</bdi></td>'
                   f'<td class="{cc}"><bdi>{(r["chg"] or 0):+.2f}%</bdi></td><td><bdi>{r["vwap"]:+.2f}%</bdi></td>'
                   f'<td><bdi>{(r["rvol"] or 0):.1f}×</bdi></td><td>{"✓" if r["orb"] else "—"}</td></tr>')
        body += ('<h2 class="sub">قائمتي الآن</h2><div class="panel"><table class="tb livetb"><thead><tr><th>السهم</th><th>السعر</th>'
                 '<th>التغير</th><th>VWAP</th><th>حجم</th><th>قمة 15د</th></tr></thead><tbody>' + tr + '</tbody></table></div>')
    page = f'''<!doctype html><html lang="ar" dir="rtl">{head}<body>
<div class="top"><div class="wrap"><div class="brand"><div><h1>الجلسة الآن <span>◆</span></h1>
<div class="owner">{e(C.OWNER)}</div></div><div class="asof">آخر شمعة<b><bdi>{e(asof)}</bdi></b>حُدِّث <bdi>{now.strftime("%H:%M")}</bdi></div></div>
<a class="livelink" href="index.html">← المختبر الكامل</a></div></div>
<main class="wrap" style="padding-top:16px">{body}
<div class="foot">أسعار Yahoo متأخرة عن السوق. هذه مراقبة وصفقات وهمية وليست توصية ولا نصيحة استثمارية.</div></main>
<meta http-equiv="refresh" content="300"></body></html>'''
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    open(out, "w", encoding="utf-8").write(page)
    print("تم:", out)


if __name__ == "__main__":
    main()
