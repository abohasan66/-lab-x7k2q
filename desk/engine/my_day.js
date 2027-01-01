// حالة محفظة صاحب المشروع الوهمية الآن، حتى لو لم يفتح المنصة: آخر نسخة أرسلها، ثم توصيات المستشار وأوامر المحادثة والأسعار بعدها.
//   node desk/engine/my_day.js [اليوم]      يطبع المراكز والأوامر وصفقات اليوم مع سبب كل ربح أو خسارة
// الناتج شخصي: للرسالة في الخيط فقط، ولا يُكتب في هذا المستودع لأنه عام.
const D = require('../web/engine.js'), fs = require('fs'), path = require('path'), { execSync } = require('child_process');
const ROOT = path.join(__dirname, '../..'), SITE = 'https://abohasan66.github.io/-lab-x7k2q/';
const box = f => JSON.parse(execSync(`gh api repos/abohasan66/my-paper-trades/contents/${f} --jq .content | base64 -d`, { shell: '/bin/bash' }));
const web = f => JSON.parse(execSync(`curl -sf --max-time 30 "${SITE}px/${f}?x=${Date.now()}"`, { maxBuffer: 1e9 }));
const now = new Date(Date.now() + 108e5).toISOString().slice(0, 19), day = process.argv[2] || now.slice(0, 10);
const t = box('trades.json'), mail = box('orders.json'), orders = mail.orders, px = web('index.json'), book = t.book, way = t.way || 'fixed', auto = t.auto || { on: true, since: '' };
// صفحة الموقع هي ما يراه جواله: السجل والأسماء منها، لا من الفرع
const page = execSync(`curl -sf --max-time 60 "${SITE}trade.html?x=${Date.now()}"`, { maxBuffer: 1e9 }).toString(), data = JSON.parse(page.match(/<script type="application\/json" id="d">([\s\S]*?)<\/script>/)[1]);
const S = data.stocks, name = c => S[c] ? S[c].n : c, mins = y => +y.slice(0, 2) * 60 + +y.slice(3, 5), hhmm = n => String(n / 60 | 0).padStart(2, '0') + ':' + String(n % 60).padStart(2, '0');
const cache = {}, get = d => cache[d] = cache[d] || web(d + '.json');
function live() {                                // الاختيار نفسه في trade.js (signal وliveNow)
  if (!px.live) return null;
  const x = Object.entries(px.live.sig).map(([c, m]) => { const k = Object.entries(m).filter(([a]) => a !== 'ihm').map(a => a[1]).sort(); return { c, t: k[2] }; }).filter(y => y.t && S[y.c] && S[y.c].pure && S[y.c].val >= data.minval).sort((a, b) => a.t < b.t ? -1 : a.t > b.t ? 1 : S[b.c].val - S[a.c].val)[0];
  if (!x || hhmm(mins(x.t) + 30) >= '14:45') return null;
  const b = (get(px.live.day).s[x.c] || []).filter(z => z[0] < (mins(x.t) + 15 - 600) / 5);
  return b.length ? { day: px.live.day, code: x.c, time: hhmm(mins(x.t) + 30), ref: b[b.length - 1][4] } : null;
}
const list = auto.on ? D.autoOrders(data.advice.rows, live(), data.advice.low, data.advice.high).filter(x => x.at >= (auto.since || '')) : [];
const from = [...Object.values(book).map(s => s.cursor ? s.cursor.day : s.created.slice(0, 10)), ...D.waiting(book, list).map(x => x.at.slice(0, 10))].sort()[0], days = px.days.filter(d => d >= from).map(get);
for (const k in book) D.week(book[k]), D.revoke(book[k], k, mail.cancels || [], days), D.inbox(book[k], k, orders, way, c => !!S[c], days);
D.auto(book, list, way, c => !!S[c], days);
for (const s of Object.values(book)) { D.run(s, days); D.tidy(s); }
const n = x => x.toFixed(2), out = [`الآن ${now} · أسعار ${px.asof} · آخر نسخة من جواله ${t.at} · الشراء التلقائي ${auto.on ? 'يعمل' : 'متوقف'} · الطريقة ${way}`, `الرصيد ${n(D.total(book))} من ${book.close.start}`];
for (const k in book) {
  for (const [c, p] of Object.entries(book[k].pos)) { const l = D.levels(p); out.push(`مركز | ${k} | ${name(c)} ${c} | ${p.q} سهم | شراء ${n(p.avg)} ${p.t} | الآن ${n(p.last)} (${n((p.last / p.avg - 1) * 100)}%، ${n(p.q * (p.last - p.avg))} ريال) | وقف ${l.stop} هدف ${l.target} | ${p.src}`); }
  for (const o of book[k].ord) out.push(`أمر منتظر | ${k} | ${o.side} ${name(o.code)} ${o.code} | ${o.q} سهم | نطاق ${o.min || '-'} إلى ${o.max || '-'} | ${o.src}`);
  for (const x of book[k].hist.filter(x => x.to.slice(0, 10) === day)) out.push(`بيع اليوم | ${k} | ${name(x.code)} ${x.code} | شراء ${n(x.buy)} ${x.from} | بيع ${n(x.sell)} ${x.to} | صافي ${n(x.pnl)} (${n(x.ret * 100)}%) | ${x.src} | السبب: ${D.reason(x, data.tasi)}`);
  for (const x of book[k].note.filter(x => x.t.slice(0, 10) === day)) out.push(`ملاحظة | ${k} | ${name(x.code)} | ${x.t} | ${x.m}`);
}
console.log(out.join('\n'));
