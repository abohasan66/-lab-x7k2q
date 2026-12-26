"""يبني لوحة المتابعة من ملفات reports في صفحة واحدة: desk/reports/dashboard.html"""
import csv
import json
import os
from html import escape as e

import pandas as pd

from desk import data
from desk.backtest.backtest import REPORTS
from desk.engine import core
from desk.engine.paper_engine import EQUITY, ENGINE_LOG, STATE, TRADES, winners
from desk.risk.risk_wall import STOP_FLAG, load_limits

OUT = os.path.join(REPORTS, "dashboard.html")
SHIFTS = [("الباحث وقائد الفريق", "موجز الصباح", "كل يوم 8:12 صباحًا"),
          ("محرك التنفيذ وجدار المخاطر والمدقّق", "بعد الإغلاق", "الأحد إلى الخميس 8:17 مساءً"),
          ("الفريق كله", "مختبر الأفكار الجديدة", "السبت 8:12 صباحًا")]

CSS = """
:root{color-scheme:light dark;--bg:light-dark(#fff,#10191e);--ink:light-dark(#121212,#eef2f4);--mute:light-dark(#55606a,#a9b6bf);
--red:light-dark(#c90f08,#ff6a5e);--slate:light-dark(#2e6f8e,#7fc0de);--panel:light-dark(#e3ecf0,#1b2930);--line:light-dark(#c3ced4,#354750)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.7 "IBM Plex Sans Arabic",Tahoma,sans-serif;overflow-x:clip}
section{padding:clamp(28px,4vw,52px) max(5vw,16px)}section>*{max-width:1100px;margin-inline:auto}
.panel{background:var(--panel)}
h1{font-size:clamp(32px,6vw,50px);line-height:1.2;margin:0 auto 12px;font-weight:700;text-wrap:balance}
h2{font-size:24px;line-height:1.3;margin:0 auto 14px}p{margin:0 auto 14px}.note{color:var(--mute);font-size:14px}
.tab{width:56px;height:10px;background:var(--red);margin:0 0 18px}
.nums{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:18px 28px;margin-top:24px}
.nums div{border-top:2px solid var(--ink);padding-top:8px}.nums b{display:block;font-size:30px;line-height:1.25}.nums span{color:var(--mute);font-size:14px}
.row{display:grid;grid-template-columns:minmax(0,11em) minmax(0,1fr);gap:4px 16px;padding:12px 0;border-top:1px solid var(--line)}
.row small{display:block;color:var(--mute);font-size:14px}
.bar{display:grid;grid-template-columns:minmax(0,1fr) 5em;align-items:center;gap:10px;font-size:14px}
.bar i{display:block;height:16px;background:var(--red)}.bar i.up{background:var(--slate)}.bar i.mkt{background:var(--mute);opacity:.55}
.bar bdi{white-space:nowrap}
ul{padding-inline-start:1.2em;max-width:70ch!important}li{margin:6px 0}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:15px}th,td{text-align:start;padding:9px 6px;border-top:1px solid var(--line)}th{color:var(--mute);font-weight:500}
svg{display:block;width:100%;height:auto}.alert{border:2px solid var(--red);padding:12px 16px}
@media(max-width:560px){.row{grid-template-columns:minmax(0,1fr)}table{font-size:14px}}
"""


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_text(path):
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8") as f:
        return f.read()


def pct(x, digits=1):
    return f"<bdi dir=ltr>{x * 100:+.{digits}f}%</bdi>"


def label(sid):
    return e(core.strategy(sid).NAME)


def bars(verdicts):
    top = max(max(abs(v["mean"]), abs(v["mean"] - v["excess"])) for v in verdicts.values())
    out = ""
    for sid, v in verdicts.items():
        market = v["mean"] - v["excess"]
        passed = sum(v["gates"].values())

        def bar(x, cls, what):
            return (f'<div class=bar><div>{what}<i class="{cls}" style="width:{max(abs(x) / top * 100, 1):.0f}%"></i></div>'
                    f"{pct(x)}</div>")
        out += (f'<div class=row><div><b>{label(sid)}</b><small>{v["trades"]} صفقة، اجتازت {passed} من {len(v["gates"])}</small></div><div>'
                + bar(v["mean"], "up" if v["mean"] > 0 else "", "متوسط الصفقة")
                + bar(market, "mkt", "السوق في الأيام نفسها") + "</div></div>")
    return out


def line_chart(rows, start):
    main = [float(r["equity"]) / start - 1 for r in rows if r["account"] == "main"]
    watch = [float(r["equity"]) / start - 1 for r in rows if r["account"] == "watch"]
    mk = [float(r["market"]) for r in rows if r["account"] == "main"]
    if len(main) < 3:
        return "<p class=note>يظهر الرسم بعد ثلاث جلسات من التداول الورقي.</p>"
    market = [m / mk[0] - 1 for m in mk]
    lo, hi = min(main + watch + market + [0]), max(main + watch + market + [0])
    span = (hi - lo) or 0.01

    def path(v):
        return " ".join(f"{i / (len(v) - 1) * 700:.1f},{200 - (x - lo) / span * 180:.1f}" for i, x in enumerate(v))
    return ('<svg viewBox="0 0 700 210" role=img aria-label="أداء الحسابين مقابل السوق">'
            + "".join(f'<polyline points="{path(v)}" fill=none stroke="var({c})" stroke-width=3 />'
                      for v, c in ((market, "--mute"), (watch, "--slate"), (main, "--red"))) + "</svg>"
            f"<p class=note>الأحمر: الرئيسي {pct(main[-1], 2)}. الأزرق: المراقبة {pct(watch[-1], 2)}. الرمادي: السوق {pct(market[-1], 2)}.</p>")


def table(head, rows, empty):
    if not rows:
        return f"<p>{empty}</p>"
    return ("<div class=scroll><table><tr>" + "".join(f"<th>{h}" for h in head) + "</tr>"
            + "".join("<tr>" + "".join(f"<td>{c}" for c in r) + "</tr>" for r in rows) + "</table></div>")


def build():
    names, limits = data.names(), load_limits()
    state = json.loads(read_text(STATE))
    verdicts = json.loads(read_text(os.path.join(REPORTS, "verdicts.json")) or "{}")
    verdicts = {s: verdicts[s] for s in core.STRATEGIES if s in verdicts}
    _, market = data.load()
    win, main, watch = winners(), state["main"], state["watch"]
    if win:
        head = f"{len(win)} من {len(verdicts)} قواعد اجتازت الاختبار وتتداول ورقيًا"
    else:
        head = f"لم تنجح أي من القواعد الـ{len(verdicts)}، فالحساب الرئيسي ينتظر نقدًا"

    def who(code):
        return f"{e(names.get(code, code))} <bdi>{e(code)}</bdi>"
    positions = [[("الرئيسي" if a == "main" else "المراقبة"), who(p["code"]), label(p["strategy"]),
                  f'{p["entry"]:.2f}', f'{p["stop"]:.2f}', pct(p["last"] / p["entry"] - 1)]
                 for a in ("main", "watch") for p in state[a]["positions"]]
    orders = [[("الرئيسي" if a == "main" else "المراقبة"), who(o["code"]), label(o["strategy"]), f'{o["close"]:.2f}']
              for a in ("main", "watch") for o in state[a]["orders"]]
    fills = [[e(t["date"]), "الرئيسي" if t["account"] == "main" else "المراقبة", e(t["side"]), who(t["code"]),
              e(t["price"]), e(t["reason"])] for t in read_csv(TRADES)[-12:][::-1]]
    ideas = read_csv(os.path.join(REPORTS, "ideas.csv"))
    states = {"new": "تنتظر الاختبار", "failed": "رسبت", "passed": "نجحت", "dropped": "استُبعدت", "rejected": "لم تنجح", "waiting": "صفقاتها قليلة، تنتظر"}
    week = str((pd.Timestamp(main["last_date"]) - pd.Timedelta(days=4)).date())
    alerts = [x for x in read_text(ENGINE_LOG).splitlines() if ("تنبيه" in x or "خطأ" in x) and x[:10] >= week]
    if os.path.exists(STOP_FLAG):
        alerts.append("الشراء متوقف: ملف STOP.flag موجود")
    brief = [x.lstrip("- ").strip() for x in read_text(os.path.join(REPORTS, "brief.md")).splitlines() if x.strip()]
    start = limits["start_cash"]
    now = pd.Timestamp.now(tz="Asia/Riyadh")
    page = f"""<!DOCTYPE html><html lang=ar dir=rtl><head><meta charset=utf-8><title>مكتب التداول الورقي</title>
<meta name="claude:search" content="لوحة متابعة لفريق وكلاء يتداول ورقيًا في السوق السعودي. تعرض رصيد الحسابين ونتائج اختبار القواعد والمراكز والأفكار ومواعيد الورديات. صفحة عربية بيضاء بأشرطة حمراء ورمادية.">
<meta name=viewport content="width=device-width,initial-scale=1">
<link rel=stylesheet href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+Arabic:wght@400;500;700&display=swap"><style>{CSS}</style></head><body>
<section><div><div class=tab></div><h1>{head}</h1>
<p>تداول ورقي في السوق السعودي، بلا أموال حقيقية. آخر جلسة <bdi>{e(main["last_date"])}</bdi>، وحُدِّثت اللوحة <bdi>{now:%Y-%m-%d %H:%M}</bdi> بتوقيت الرياض.</p></div>
{"<div class=alert>" + "<br>".join(e(a) for a in alerts[-5:]) + "</div>" if alerts else ""}
<div class=nums><div><b>{main["equity"]:,.0f}</b><span>ريال في الحساب الرئيسي ({pct(main["equity"] / start - 1, 2)})</span></div>
<div><b>{watch["equity"]:,.0f}</b><span>ريال في حساب المراقبة ({pct(watch["equity"] / start - 1, 2)})</span></div>
<div><b>{e(market.LABEL.iloc[-1])}</b><span>حالة السوق حسب مؤشر المكتب</span></div>
<div><b>{len(positions)}</b><span>مراكز مفتوحة، و{len(orders)} أوامر للجلسة القادمة</span></div></div></section>
<section class=panel><h2>كل قاعدة خضعت لاختبار على بيانات لم تُضبط عليها</h2>
<p class=note>متوسط عائد الصفقة بعد العمولة والانزلاق، بوقف خسارة 3% من سعر الدخول. الفترة: آخر 30% من التاريخ، حتى 24 ديسمبر 2026.</p><div>{bars(verdicts) if verdicts else ""}</div></section>
<section><h2>موجز القائد</h2><ul>{"".join(f"<li>{e(b)}" for b in brief)}</ul></section>
<section class=panel><h2>المراكز والأوامر</h2><p class=note>الرئيسي يتداول القواعد الناجحة فقط. المراقبة تجرّب القواعد التي لم تنجح على جلسات جديدة، ولا تُحسب نتيجتها للرئيسي.</p>
{table(["الحساب", "السهم", "القاعدة", "الدخول", "الوقف", "الآن"], positions, "لا توجد مراكز مفتوحة.")}
{table(["الحساب", "السهم", "القاعدة", "آخر إغلاق"], orders, "لا توجد أوامر للجلسة القادمة.")}
<div>{line_chart(read_csv(EQUITY), start)}</div></section>
<section><h2>آخر التنفيذات</h2>{table(["التاريخ", "الحساب", "النوع", "السهم", "السعر", "السبب"], fills, "لم تُنفذ أي صفقة ورقية بعد.")}</section>
<section class=panel><h2>أفكار الباحث</h2><div>{"".join(f'<div class=row><div><b>{e(i["id"])}</b><small>{e(states.get(i["status"], i["status"]))}</small></div><div>{e(i["idea"])}</div></div>' for i in ideas[-8:][::-1]) or "<p>لا توجد أفكار بعد.</p>"}</div></section>
<section><h2>الورديات وحدود المخاطر</h2><div>{"".join(f"<div class=row><div><b>{w}</b><small>{t}</small></div><div>{r}</div></div>" for r, w, t in SHIFTS)}</div>
<div class=nums><div><b>{limits["risk_per_trade"]:.1%}</b><span>أقصى مخاطرة في الصفقة</span></div><div><b>{limits["max_positions"]}</b><span>مراكز مفتوحة كحد أقصى لكل حساب</span></div>
<div><b>{limits["daily_loss_stop"]:.0%}</b><span>خسارة يومية توقف الشراء</span></div><div><b>{limits["max_drawdown"]:.0%}</b><span>تراجع كلي يوقف الشراء</span></div></div>
<p class=note style="margin-top:24px">معلومات للتعلم وليست توصية استثمارية، ولا تعد بربح.</p></section></body></html>"""
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(page)
    return OUT


if __name__ == "__main__":
    print(build())
