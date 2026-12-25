"""صفحة فريق التداول داخل موقع الأسهم، بلغة بسيطة وبتصميم الموقع نفسه: desk/reports/site.html"""
import json
import os
import re
from html import escape as e

import pandas as pd

from desk import data
from desk.engine import core
from desk.engine.dashboard import read_csv, read_text
from desk.engine.paper_engine import REPORTS, STATE, TRADES, winners
from desk.risk.risk_wall import load_limits

OUT = os.path.join(REPORTS, "site.html")
CSS = """<style>
body{padding-bottom:24px}.framed .top{display:none}
.say{font-size:17px;line-height:1.8;margin:8px 0}.say li{margin:8px 0}.say ul{padding-inline-start:1.2em;margin:0}
.paper{display:inline-block;background:#fff3d6;color:#7a4b00;border-radius:99px;padding:6px 14px;font-weight:600;font-size:15px;margin:4px 0 12px}
.rl{display:flex;justify-content:space-between;gap:12px;padding:12px 0;border-top:1px solid var(--line)}.rl:first-child{border:0}
.rl small{display:block;color:var(--t2);font-size:14px}.rl>b{white-space:nowrap}
</style>"""


def money(x):
    return f"<bdi>{x:,.0f}</bdi>"


def pct(x):
    cls = "pos" if x > 0.00005 else "neg" if x < -0.00005 else ""
    return f'<b class="{cls}"><bdi dir="ltr">{x * 100:+.1f}%</bdi></b>' if cls else "<b>0%</b>"


def rows(items, empty):
    if not items:
        return f'<p class="say">{empty}</p>'
    return "".join(f'<div class="rl"><div>{a}<small>{b}</small></div>{c}</div>' for a, b, c in items)


def build():
    names, start = data.names(), load_limits()["start_cash"]
    state = json.loads(read_text(STATE))
    verdicts = json.loads(read_text(os.path.join(REPORTS, "verdicts.json")) or "{}")
    verdicts = {s: verdicts[s] for s in core.STRATEGIES if s in verdicts}
    brief = [x.lstrip("- ").strip() for x in read_text(os.path.join(REPORTS, "brief.md")).splitlines() if x.strip()]
    main, watch, win = state["main"], state["watch"], winners()
    head = re.search(r"<head>.*?</head>", read_text(os.path.join(data.ROOT, "template.html")), re.S).group(0)
    head = re.sub(r"<title>.*?</title>", "<title>فريق التداول | مختبر الأسهم</title>", head).replace("</head>", CSS + "</head>")

    def stock(code):
        return f"<b>{e(names.get(code, code))}</b> <bdi>{e(code)}</bdi>"
    if win:
        status = f"{len(win)} من الطرق اجتازت الاختبار، والفريق يتداول بها وهميًا."
    else:
        status = "الفريق ينتظر: لم تنجح أي طريقة تداول في الاختبار بعد، فالرصيد باقٍ نقدًا."
    open_pos = [(stock(p["code"]), f'{"الحساب الرئيسي" if a == "main" else "حساب التجربة"} · شراء بسعر {p["entry"]:.2f} · وقف الخسارة {p["stop"]:.2f}',
                 pct(p["last"] / p["entry"] - 1)) for a in ("main", "watch") for p in state[a]["positions"]]
    trades = [(f'{e(t["side"])} {stock(t["code"])}', f'{"الحساب الرئيسي" if t["account"] == "main" else "حساب التجربة"} · {e(t["date"])} · {e(t["reason"])}',
               f'<b>{float(t["price"]):.2f}</b>') for t in read_csv(TRADES)[-10:][::-1]]
    tests = [(f"<b>{e(core.strategy(s).NAME)}</b>", f'{v["trades"]} صفقة في الاختبار · {"نجحت" if v["pass"] else "لم تنجح"}', pct(v["mean"]))
             for s, v in verdicts.items()]
    now = pd.Timestamp.now(tz="Asia/Riyadh")
    page = f"""<!doctype html><html lang="ar" dir="rtl">{head}<body>
<div class="top"><div class="wrap"><div class="brand"><div><h1>فريق التداول <span>◆</span></h1></div>
<div class="asof">آخر جلسة<b><bdi>{e(main["last_date"])}</bdi></b>حُدِّث <bdi>{now:%Y-%m-%d %H:%M}</bdi></div></div>
<a class="livelink" href="index.html" target="_top">← المختبر الكامل</a></div></div>
<main class="wrap" style="padding-top:16px">
<span class="paper">تداول وهمي، بلا أموال حقيقية</span>
<div class="panel"><p class="say"><b>{status}</b></p>
<p class="say">يبحث الفريق عن طريقة تداول تربح فعلًا في السوق السعودي، ويجرّبها بمال وهمي قبل أن يُخاطر أحد بريال واحد.</p></div>
<div class="kpis"><div class="kpi"><small>الحساب الرئيسي</small><b>{money(main["equity"])}</b><em>ريال وهمي · بدأ بـ {money(start)}</em></div>
<div class="kpi"><small>حساب التجربة</small><b>{money(watch["equity"])}</b><em>ريال وهمي · يجرّب الطرق التي لم تنجح بعد</em></div></div>
<h2 class="sub">موجز الفريق</h2><div class="panel say"><ul>{"".join(f"<li>{e(b)}</li>" for b in brief)}</ul></div>
<h2 class="sub">الأسهم التي يملكها الفريق وهميًا</h2><div class="panel">{rows(open_pos, "لا يملك أي سهم الآن.")}</div>
<h2 class="sub">آخر العمليات الوهمية</h2><div class="panel">{rows(trades, "لم ينفذ أي عملية بعد.")}</div>
<h2 class="sub">الطرق التي اختبرها الفريق</h2><p class="lead">الرقم هو متوسط ربح الصفقة أو خسارتها بعد العمولة، على أسعار سابقة لم تُضبط عليها الطريقة، بوقف خسارة 3% من سعر الدخول.</p>
<div class="panel">{rows(tests, "لا توجد اختبارات بعد.")}</div>
<div class="foot">الأرقام وهمية وللتعلم، وليست توصية ولا نصيحة استثمارية. حُدِّث <bdi>{now:%Y-%m-%d %H:%M}</bdi> بتوقيت الرياض.</div></main>
<script>if(self!==top)document.documentElement.classList.add('framed')</script></body></html>"""
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(page)
    return OUT


if __name__ == "__main__":
    print(build())
