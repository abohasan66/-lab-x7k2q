"""خانة «ملخصي» في موقع الأسهم: desk/reports/summary.html

الموقع عام، فالصفحة تحمل حقائق كل الأسهم، وأسهم المستخدم وكمياته تبقى في متصفح جهازه فقط.
"""
import glob
import json
import math
import os
import re
from html import escape as e

import pandas as pd

import config
from desk import data
from desk.engine import core
from desk.engine.dashboard import read_text
from desk.engine.paper_engine import REPORTS, winners
from desk.risk.risk_wall import load_limits

OUT = os.path.join(REPORTS, "summary.html")
STOP = 0.03       # وقف الخسارة من سعر الدخول، كما طلب صاحب المشروع
# البنوك خارج دراسة المقاصد: «ما عدا البنوك التي لها هيئاتها الشرعية الخاصة»
BANKS = {"1010", "1020", "1030", "1050", "1060", "1080", "1120", "1140", "1150", "1180"}


def num(x, digits=2):
    return round(float(x), digits) if x is not None and math.isfinite(x) else None


def facts(scanned=()):
    """آخر قراءة لكل سهم له بيانات في الموقع."""
    pure = data.names()
    labels = {**dict(config.WATCHLIST), **pure}
    views = opinions()
    out = {}
    for path in sorted(glob.glob(os.path.join(data.DATA, "[0-9][0-9][0-9][0-9].csv"))):
        code = os.path.basename(path)[:4]
        d = pd.read_csv(path, index_col=0, parse_dates=True).sort_index().dropna()
        if code not in labels or len(d) < 21:
            continue
        i = data.indicators(d).iloc[-1]
        prev = d.iloc[-21:-1]
        out[code] = {"n": labels[code], "pure": code in pure, "scan": code in scanned,
                     "view": "بنك" if code in BANKS else views.get(code, "غير مذكور"), "day": str(d.index[-1].date()), "px": num(i.Close),
                     "chg": num(i.Close / d.Close.iloc[-2] - 1, 4), "chg20": num(i.Close / d.Close.iloc[-21] - 1, 4),
                     "s50": num(i.SMA50), "s200": num(i.SMA200), "lo": num(prev.Low.min()), "hi": num(prev.High.max()),
                     "stop": num(i.Close * (1 - STOP)), "val": num(i.AVGVAL / 1e6, 1)}
    return out


def opinions():
    """رأي مركز المقاصد كما ورد في تقريره (القوائم المالية لعام 2025)."""
    path = os.path.join(data.ROOT, "maqased_2025.csv")
    return dict(pd.read_csv(path, dtype=str)[["code", "class"]].values)


def rule_signals(frames, chosen, last):
    """إشارات الدخول في آخر جلسة. شرط الخروج يخص من دخل بالقاعدة نفسها، فلا يُعرض على مالك السهم."""
    out = {}
    for sid, saved in chosen.items():
        for code, s in core.signals(frames, sid, saved["params"]).items():
            if s.index[-1] == last and s.entry.iloc[-1]:
                out.setdefault(code, []).append(sid)
    return out


def candidates(signals, win, stocks, limits):
    """سهم جديد يظهر فقط إذا كان نقيًا وسائلًا وأعطته قاعدة ناجحة إشارة دخول."""
    return sorted(c for c, items in signals.items()
                  if c in stocks and stocks[c]["pure"] and (stocks[c]["val"] or 0) * 1e6 >= limits["min_avg_value"]
                  and any(sid in win for sid in items))


def site_verdict():
    """عدد مؤشرات الموقع المعتمدة كما تظهر في صفحته الرئيسية."""
    m = re.search(r"مؤشرات معتمدة</small><b>(\d+)<span[^>]*>\s*/\s*(\d+)",
                  read_text(os.path.join(data.ROOT, "site", "index.html")))
    return (int(m[1]), int(m[2])) if m else None


def journal():
    """إشارات الموقع التي ما زالت معلّقة أو مفتوحة."""
    out = {}
    path = os.path.join(data.ROOT, "journal.csv")
    if os.path.exists(path):
        j = pd.read_csv(path, dtype={"code": str}, encoding="utf-8-sig")
        for r in j[j.status.isin(["pending", "open"])].itertuples():
            out.setdefault(r.code, []).append({"d": str(r.signal_date), "t": num(r.trigger), "s": num(r.stop)})
    return out


def paper(stocks):
    """سطر نصيحة المستشار، ورابط منصة التداول الوهمي."""
    book = json.loads(read_text(os.path.join(REPORTS, "advice.json")) or "{}")
    r = next((x for x in book.get("rows", []) if x["kind"] == "next" and x["status"] == "pending"), None)
    say = "لا توجد نصيحة جديدة للجلسة القادمة."
    if r and r["code"] in stocks:
        past, close = book["past"]["next"], stocks[r["code"]]["px"]
        say = (f'نصيحة الجلسة القادمة: <b>{e(stocks[r["code"]]["n"])}</b>، وعليه {len(r["methods"])} من الإشارات. '
               f'هذا الاختيار نجح سابقًا {past["win"] / past["n"]:.0%} فقط، فجرّبه وهميًا. '
               f'تُلغى إذا كان السعر خارج {close * (1 + book["low"]):.2f} إلى {close * (1 + book["high"]):.2f}.')
    return f"""<h2 class="sub">التداول الوهمي</h2><div class="panel"><p>{say}</p>
<a class="livelink" href="trade.html" target="_top">افتح منصة التداول الوهمي</a></div>"""


CSS = """<style>
body{padding-bottom:24px}.framed .top{display:none}
.sm p{font-size:17px;line-height:1.8;margin:6px 0}.sm h3{margin:0 0 4px;font-size:20px}
.sm .panel{margin-bottom:14px}.sm small{color:var(--t2);font-size:14px}
.tag{display:inline-block;border-radius:99px;padding:3px 12px;font-size:14px;font-weight:600;background:var(--card2)}
.tag.bad{background:#fde4e4;color:#9b1c1c}.tag.ok{background:#dcf5e3;color:#0b5d22}.tag.mid{background:#fff3d6;color:#7a4b00}
.hd{display:flex;justify-content:space-between;align-items:start;gap:10px}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin:10px 0}
.two label{font-size:14px;color:var(--t2)}.two input,.two select{width:100%;margin:4px 0 0;font-size:16px;min-height:44px}
.rm{background:none;border:0;color:var(--neg);font:inherit;font-size:14px;min-height:44px;padding:0 6px}
.chips2{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0}.chips2 button{font:inherit;font-size:15px;min-height:44px;padding:0 14px;border-radius:99px;border:1px solid var(--line);background:#fff;color:var(--t1)}
.chips2 button[aria-pressed=true]{background:#e3efff;color:#0d3d80;border-color:#0d3d80}
#all{max-height:70vh;overflow-y:auto}.li{display:grid;grid-template-columns:minmax(0,1fr) auto 44px;gap:10px;align-items:center;padding:10px 0;border-top:1px solid var(--line)}
.li:first-child{border:0}.px2{text-align:left;line-height:1.4}.pls{width:44px;height:44px;border-radius:12px;border:1px solid var(--line);background:#fff;font-size:20px;color:#0d3d80}.pls:disabled{color:var(--pos);background:#dcf5e3}
.big2{font-size:24px;font-weight:700}
</style>"""

SCRIPT = r"""
if(self!==top)document.documentElement.classList.add('framed');
{
const D=JSON.parse(document.getElementById('d').textContent),S=D.stocks,KEY='my_summary_v1',$=i=>document.getElementById(i);
const el=(t,c,x)=>{const n=document.createElement(t);if(c)n.className=c;if(x!=null)n.textContent=x;return n};
const f=(x,d=2)=>x==null?'—':'\u2068'+x.toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d})+'\u2069';
const p=x=>x==null?'—':'\u2066'+(x>0?'+':'')+(x*100).toFixed(1)+'%\u2069';
let my={};try{my=JSON.parse(localStorage.getItem(KEY))||{}}catch(e){}
const save=()=>{try{localStorage.setItem(KEY,JSON.stringify(my))}catch(e){$('warn').hidden=false}};
const find=t=>{t=t.trim();if(S[t])return t;const m=t.match(/\d{4}/);if(m&&S[m[0]])return m[0];
  const k=Object.keys(S).filter(c=>S[c].n===t);return k.length===1?k[0]:null};
function trend(s){
  if(s.s50==null||s.s200==null)return['بيانات قصيرة','mid'];
  if(s.px>s.s50&&s.px>s.s200)return['اتجاه صاعد','ok'];
  if(s.px<s.s50&&s.px<s.s200)return['اتجاه هابط','bad'];
  return['اتجاه مختلط','mid']}
function card(c){
  const s=S[c],m=my[c],a=el('div','panel'),h=el('div','hd'),t=el('div');
  t.append(el('h3','',s.n+' '+c));t.append(el('span','tag '+trend(s)[1],trend(s)[0]));
  t.append(' ',el('span','tag '+(s.view==='نقية'?'ok':s.view==='غير متوافقة'?'bad':'mid'),s.view));
  const r=el('button','rm','إزالة');r.onclick=()=>{delete my[c];save();draw()};h.append(t,r);a.append(h);
  a.append(el('p','','آخر إغلاق '+f(s.px)+' ('+p(s.chg)+')، وفي 20 جلسة '+p(s.chg20)+'.'+(s.day<D.day?' آخر تداول له '+s.day+'.':'')));
  a.append(el('p','',s.px<s.lo?'تنبيه: أغلق تحت أدنى سعر في 20 جلسة ('+f(s.lo)+').':s.px>s.hi?'أغلق فوق أعلى سعر في 20 جلسة ('+f(s.hi)+').':'يتحرك بين '+f(s.lo)+' و'+f(s.hi)+' منذ 20 جلسة.'));
  const note={'بنك':'لا تشمل دراسة المقاصد البنوك، لأن لها هيئاتها الشرعية الخاصة. راجع هيئة البنك نفسه.','مختلطة':'تصنفه دراسة المقاصد لعام 2025 شركة مختلطة، وليست نقية.','غير متوافقة':'تصنفه دراسة المقاصد لعام 2025 شركة غير متوافقة.','قطاع عام':'تضعه دراسة المقاصد في قسم خاص بشركات القطاع العام، وتجيز تداوله مع التطهير احتياطًا.','غير مذكور':'لم يُذكر في دراسة المقاصد لعام 2025.'}[s.view];
  if(note)a.append(el('p','',note));
  const sig=D.signals[c]||[],j=D.journal[c]||[];
  a.append(el('p','',!s.scan?'قواعد الفريق لا تفحص هذا السهم'+(s.pure?'.':' لأنها تعمل على القائمة النقية فقط.'):sig.length?'القواعد: '+sig.map(x=>D.rules[x].n+' تعطي إشارة دخول'+(D.rules[x].win?'':' (قاعدة لم تنجح في الاختبار)')).join('، ')+'.':'القواعد: لا إشارة دخول عليه اليوم.'));
  if(j.length)a.append(el('p','','الموقع: عليه '+(j.length===1?'إشارة قائمة':j.length+' إشارات قائمة')+' في السجل الحي، بسعر دخول '+f(j[0].t)+' ووقف '+f(j[0].s)+'.'));
  const g=el('div','two');
  for(const[k,x]of[['q','عدد أسهمك (اختياري)'],['b','سعر شرائك (اختياري)']]){
    const l=el('label','',x),i=el('input','srch');i.type='number';i.inputMode='decimal';i.min=0;i.step='any';i.id=k+c;i.value=m[k]??'';
    i.oninput=()=>{const v=parseFloat(i.value);if(v>0)m[k]=v;else delete m[k];save();pl()};l.append(i);g.append(l)}
  a.append(g);const o=el('p');a.append(o);
  function pl(){o.textContent='';if(!m.b)return;const st=m.b*(1-D.stop);
    o.textContent='وقف 3% من سعر شرائك: '+f(st)+(s.px<=st?'. آخر إغلاق تحته.':'. آخر إغلاق فوقه.');
    if(!m.q)return;const w=m.q*(s.px-m.b);o.textContent+=' '+(w>=0?'ربحك الآن ':'خسارتك الآن ')+f(Math.abs(w),0)+' ريال ('+p(s.px/m.b-1)+') قبل العمولة.'}
  pl();return a}
function draw(){
  const b=$('mine');b.replaceChildren();const k=Object.keys(my).filter(c=>S[c]);
  if(!k.length)b.append(el('p','','لم تضف أي سهم بعد. اختر من الأزرار أو اكتب الاسم أو الرمز.'));
  k.forEach(c=>b.append(card(c)));
  const q=$('quick');q.replaceChildren();D.watch.filter(c=>S[c]&&!my[c]).forEach(c=>{const x=el('button','','+ '+S[c].n);x.type='button';x.onclick=()=>{my[c]={};save();draw()};q.append(x)});all()}
$('add').onsubmit=e=>{e.preventDefault();const c=find($('code').value);
  if(!c){$('msg').textContent='لم أجد هذا السهم. جرّب الرمز من أربعة أرقام.';return}
  $('msg').textContent='';$('code').value='';my[c]=my[c]||{};save();draw()};
for(const c in S){const o=el('option');o.value=S[c].n+' '+c;$('list').append(o)}
let kind='all';
const order={ok:0,mid:1,bad:2};
function all(){
  const q=$('gq2').value.trim(),b=$('all');b.replaceChildren();
  const k=Object.keys(S).filter(c=>S[c].pure&&(!q||(S[c].n+' '+c).includes(q))&&(kind==='all'||(kind==='sig'?D.signals[c]:trend(S[c])[1]===kind)))
    .sort((x,y)=>order[trend(S[x])[1]]-order[trend(S[y])[1]]||(S[y].val||0)-(S[x].val||0));
  $('cnt').textContent=f(k.length,0)+' سهم';
  k.forEach(c=>{const s=S[c],r=el('div','li'),l=el('div'),z=el('div','px2'),a=el('button','pls',my[c]?'✓':'+');
    l.append(el('b','',s.n),' ',el('small','',c),el('br'),el('span','tag '+trend(s)[1],trend(s)[0]));
    (D.signals[c]||[]).forEach(x=>l.append(' ',el('span','tag '+(D.rules[x].win?'ok':'mid'),'دخول: '+D.rules[x].n+(D.rules[x].win?'':' (لم تنجح)'))));
    z.append(el('b','',f(s.px)),el('br'),el('small',s.chg>0?'pos':s.chg<0?'neg':'',p(s.chg)));
    a.type='button';a.setAttribute('aria-label',(my[c]?'موجود في أسهمي: ':'أضف إلى أسهمي: ')+s.n);a.disabled=!!my[c];
    a.onclick=()=>{my[c]={};save();draw()};r.append(l,z,a);b.append(r)});
  if(!k.length)b.append(el('p','',kind==='sig'?'لا توجد إشارة دخول من أي قاعدة في آخر جلسة.':'لا توجد نتائج.'))}
$('gq2').oninput=all;
document.querySelectorAll('#kinds button').forEach(b=>b.onclick=()=>{kind=b.dataset.k;document.querySelectorAll('#kinds button').forEach(x=>x.setAttribute('aria-pressed',x===b));all()});
function calc(){
  const c=find($('cs').value),a=parseFloat($('ca').value),o=$('cout');o.replaceChildren();
  if(!c||!(a>0)){o.append(el('p','','اختر السهم والمبلغ ليظهر الحساب.'));return}
  const s=S[c],fee=D.fee,n=Math.floor(a/(s.px*(1+fee)));
  if(n<1){o.append(el('p','','المبلغ أقل من سعر سهم واحد.'));return}
  const cost=n*s.px*(1+fee),at=x=>cost-n*x*(1-fee),risk=at(s.stop);
  o.append(el('p','big2',f(n,0)+' سهم بسعر '+f(s.px)));
  o.append(el('p','','التكلفة مع العمولة التقديرية: '+f(cost,0)+' ريال.'));
  o.append(el('p','','إذا بعت عند وقف خسارة 3%، أي بسعر '+f(s.stop)+'، تخسر مع العمولة نحو '+f(risk,0)+' ريال ('+p(-risk/cost)+').'));
  o.append(el('p','','إذا هبط السهم 30% دون أن تبيع، تخسر نحو '+f(at(s.px*.7),0)+' ريال.'));
  o.append(el('small','','الوقف لا يعمل وحده: ضعه أمرًا لدى الوسيط. وقد تخسر أكثر من 3% إذا افتتح السهم على هبوط: حدث هذا في 8% من صفقات الوقف في اختبارنا، وأسوؤها نحو 11%.'));
  if(!s.pure)o.append(el('p','','رأي دراسة المقاصد في هذا السهم: '+(s.view==='بنك'?'البنوك خارج الدراسة، ولها هيئاتها الشرعية الخاصة':s.view)+'.'))}
// رابط شخصي مثل summary.html#add=2200,2222 يضيف الأسهم في هذا المتصفح، ولا يصل ما بعد # إلى الخادم
function fromLink(){const m=location.hash.match(/^#add=([\d,]+)$/);if(!m)return;
  m[1].split(',').forEach(c=>{if(S[c])my[c]=my[c]||{}});save();history.replaceState(null,'',location.pathname)}
addEventListener('hashchange',()=>{fromLink();draw()});
$('cs').oninput=$('ca').oninput=calc;fromLink();draw();calc()}
"""


def build():
    frames, market = data.load()
    limits, win, stocks = load_limits(), winners(), facts(frames)
    chosen = json.loads(read_text(os.path.join(REPORTS, "tuned.json")))["chosen"]
    chosen = {s: chosen[s] for s in core.STRATEGIES if s in chosen}
    last = market.index[-1]
    signals = rule_signals(frames, chosen, last)
    new = candidates(signals, win, stocks, limits)
    site = site_verdict()
    mood = market.LABEL.iloc[-1]
    broad = sum(d.Close.iloc[-1] > d.SMA50.iloc[-1] for d in frames.values()) / len(frames)
    if new:
        fresh = "".join(f'<p><b>{e(stocks[c]["n"])}</b> <bdi>{c}</bdi>: إغلاق {stocks[c]["px"]:.2f}، ووقف 3% عند {stocks[c]["stop"]:.2f}. '
                        f'إشارة من: {e("، ".join(core.strategy(s).NAME for s in signals[c] if s in win))}.</p>' for c in new)
    else:
        why = "لم تنجح أي قاعدة في الاختبار بعد" if not win else "لم تعطِ القواعد الناجحة إشارة دخول اليوم"
        fresh = f'<p><b>لا يوجد سهم جديد يستحق الدخول اليوم.</b></p><p>السبب: {why}. حين يتغير ذلك يظهر السهم هنا.</p>'
    lab = f"<p>مؤشرات الموقع: {site[0]} معتمدة من {site[1]}.</p>" if site else ""
    payload = json.dumps({"day": str(last.date()), "stocks": stocks, "signals": signals, "journal": journal(),
                          "rules": {s: {"n": core.strategy(s).NAME, "win": s in win} for s in chosen},
                          "watch": [c for c, _ in config.WATCHLIST], "fee": limits["fee_per_side"], "stop": STOP},
                         ensure_ascii=False).replace("<", "\\u003c")
    head = re.search(r"<head>.*?</head>", read_text(os.path.join(data.ROOT, "template.html")), re.S).group(0)
    head = re.sub(r"<title>.*?</title>", "<title>ملخصي | مختبر الأسهم</title>", head).replace("</head>", CSS + "</head>")
    page = f"""<!doctype html><html lang="ar" dir="rtl">{head}<body>
<div class="top"><div class="wrap"><div class="brand"><div><h1>ملخصي <span>◆</span></h1></div>
<div class="asof">أسعار إغلاق<b><bdi>{last.date()}</bdi></b></div></div>
<a class="livelink" href="index.html" target="_top">← المختبر الكامل</a></div></div>
<main class="wrap sm" style="padding-top:16px">
<div class="panel"><h3>الخلاصة</h3>
<p>السوق: <b>{e(mood)}</b>. {broad:.0%} من الأسهم النقية فوق متوسط 50 يومًا.</p>
<p>قواعد الفريق: {len(win)} ناجحة من {len(chosen)}.</p>{lab}</div>
{paper(stocks)}
<h2 class="sub">أسهمي</h2>
<p class="lead">تبقى قائمتك وكمياتك في هذا الجهاز فقط، ولا يراها أحد من زوار الموقع.</p>
<p id="warn" class="lead" hidden>المتصفح يمنع الحفظ، فستختفي القائمة عند إغلاق الصفحة.</p>
<form id="add"><input class="srch" id="code" list="list" placeholder="اسم السهم أو رمزه" aria-label="اسم السهم أو رمزه" autocomplete="off"><button class="dbtn">أضف السهم</button></form>
<datalist id="list"></datalist><p id="msg" role="status"></p><div class="chips2" id="quick"></div><div id="mine"></div>
<h2 class="sub">سهم جديد يستحق الدخول</h2>
<p class="lead">يظهر هنا فقط سهم من القائمة النقية المحفوظة في الموقع (دراسة المقاصد، القوائم المالية لعام 2025)، سائل، وأعطته قاعدة ناجحة إشارة دخول.</p>
<div class="panel">{fresh}</div>
<h2 class="sub">القائمة العامة</h2>
<p class="lead">أسهم القائمة النقية المحفوظة في الموقع، ومعها أرامكو من قسم القطاع العام. الأقوى اتجاهًا ثم الأكثر سيولة أولًا. الاتجاه يصف السعر فقط: صاعد يعني فوق متوسطي 50 و200 يوم، وليس توصية بالشراء.</p>
<input class="srch" id="gq2" type="search" placeholder="ابحث في القائمة" aria-label="ابحث في القائمة">
<div class="chips2" id="kinds"><button type="button" data-k="all" aria-pressed="true">الكل</button><button type="button" data-k="ok" aria-pressed="false">صاعد</button><button type="button" data-k="mid" aria-pressed="false">مختلط</button><button type="button" data-k="bad" aria-pressed="false">هابط</button><button type="button" data-k="sig" aria-pressed="false">عليه إشارة</button></div>
<p class="lead" id="cnt" role="status"></p><div class="panel" id="all"></div>
<h2 class="sub">لو اشتريت بمبلغ محدد</h2><div class="panel"><div class="two">
<label>السهم<input class="srch" id="cs" list="list" value="2200" autocomplete="off"></label>
<label>المبلغ بالريال<input class="srch" id="ca" type="number" inputmode="decimal" min="0" value="5000"></label></div><div id="cout" aria-live="polite"></div></div>
<div class="foot">معلومات من أسعار الإغلاق، وليست توصية بالشراء أو البيع. راجع القائمة النقية من مصدرها قبل الشراء.</div></main>
<script type="application/json" id="d">{payload}</script><script>{SCRIPT}</script></body></html>"""
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(page)
    return OUT


if __name__ == "__main__":
    print(build())
