{
const D = JSON.parse(document.getElementById('d').textContent), S = D.stocks, $ = i => document.getElementById(i);
const el = (t, c, x) => { const n = document.createElement(t); if (c) n.className = c; if (x != null) n.textContent = x; return n; };
const btn = (c, x, f) => { const b = el('button', c, x); b.type = 'button'; b.onclick = f; return b; };
const iso = x => '\u2066' + x + '\u2069';
const f = (x, d = 2) => x == null ? '—' : iso(x.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }));
const sg = (x, d = 0) => iso((x >= .5 / 10 ** d ? '+' : x <= -.5 / 10 ** d ? '-' : '') + Math.abs(x).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }));
const pc = (x, d = 2) => x == null ? '—' : iso((x > 0 ? '+' : '') + (x * 100).toFixed(d) + '%');
const cls = x => x > 0.00001 ? 'pos' : x < -0.00001 ? 'neg' : '';
const now = () => new Date(Date.now() + 108e5).toISOString().slice(0, 19);
const WD = ['الأحد', 'الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت'];
const wd = d => WD[new Date(d + 'T12:00Z').getUTCDay()], short = t => wd(t.slice(0, 10)) + ' ' + iso(t.slice(5, 10).replace('-', '/') + (t.length > 10 ? ' ' + t.slice(11, 16) : ''));
const trading = t => new Date(t.slice(0, 10) + 'T12:00Z').getUTCDay() < 5, open = t => trading(t) && t.slice(11, 16) >= '10:00' && t.slice(11, 16) < '15:00';
const name = c => S[c] ? S[c].n : c;

// قسمان بمحفظتين مستقلتين. مفتاح قسم الإغلاق هو مفتاح النسخة الأولى، فتبقى المحفظة المحفوظة كما هي
const SEC = { close: { key: 'paper_desk_v1', kind: 'next', n: 'على الإغلاق', say: 'التوصية تصلك مساءً من سعر الإغلاق الرسمي، وتشتري عند افتتاح الجلسة التالية.' },
  live: { key: 'paper_desk_live_v1', kind: 'live', n: 'لحظي', say: 'أسعارنا متأخرة نحو 15 دقيقة. افحص السعر من منصة «سهم» قبل أي دخول. للتجربة الوهمية فقط.' } };
const get = k => { try { return localStorage.getItem(k); } catch (e) { return null; } };
let saved = true, sec = 'close'; try { if (sessionStorage.getItem('paper_desk_section') === 'live') sec = 'live'; } catch (e) { }   // نبدأ بتوصيات الإغلاق عند كل فتح جديد
const book = {};
for (const k in SEC) { try { book[k] = JSON.parse(get(SEC[k].key)); } catch (e) { } if (!book[k] || book[k].v !== 1) book[k] = Desk.fresh(k === 'live' ? book.close.start : 100000, now()); Desk.week(book[k]); }
let st = book[sec];
// طريقة البيع المختارة تسري على أوامر الشراء الجديدة فقط. كل صفقة تحتفظ بطريقتها
const WAY = { fixed: '3% ثابتة', trail: 'وقف متحرك' };
const waySay = w => w === 'trail' ? 'تبدأ بوقف عند خسارة 3%. إذا وصل الربح 3% صار البيع عند ربح 2%، وعند 5% يصير 4%، وهكذا مع كل 1%، ولا ينزل.' : 'بيع تلقائي عند ربح 3% أو خسارة 3%.';
let way = get('paper_desk_exit') === 'trail' ? 'trail' : 'fixed';
function setWay(w) { way = w; try { localStorage.setItem('paper_desk_exit', w); } catch (e) { } }
const save = () => { book[sec] = st; try { for (const k in SEC) localStorage.setItem(SEC[k].key, JSON.stringify(book[k])); sessionStorage.setItem('paper_desk_section', sec); } catch (e) { saved = false; } };
let px = { days: [], live: null, asof: null }, cache = {}, tab = 'port', filter = 'all', span = 7, sheet = null, failed = false;

// ---------- الأسعار
async function load() {
  try {
    const r = await fetch('px/index.json?' + Date.now(), { cache: 'no-store' }); if (!r.ok) throw 0;
    px = await r.json(); failed = false;
    const last = px.days[px.days.length - 1], from = [...Object.values(book).map(s => s.cursor ? s.cursor.day : s.created.slice(0, 10)), ...Desk.waiting(book, autoList()).map(x => x.at.slice(0, 10))].sort()[0];
    const need = px.days.filter(d => d >= from || d === last);
    await Promise.all(need.map(async d => {
      if (cache[d] && (cache[d].final || cache[d].tag === px.asof)) return;
      const q = await fetch('px/' + d + '.json?' + encodeURIComponent(px.asof)); if (!q.ok) throw 0;
      cache[d] = { ...await q.json(), tag: px.asof };
    }));
    // أوامر المحادثة تُقرأ قبل حساب الشموع الجديدة، حتى تُنفذ بسعر وقتها. إن تعذرت قراءتها ننتظر دقيقتين ثم نكمل
    if (!await fetchBox(need.map(d => cache[d])) && ++boxFail < 3) { draw(); return; } boxFail = 0;
    const was = events().length; Desk.auto(book, autoList(), way, c => !!S[c], need.map(d => cache[d]));
    for (const s of Object.values(book)) Desk.run(s, need.filter(d => d >= s.created.slice(0, 10)).map(d => cache[d])), Desk.tidy(s); save();
    const e = events(); if (e.length > was) toast(e.find(x => x));
  } catch (e) { failed = true; }
  draw();
}
let boxFail = 0;
async function fetchBox(days) {
  if (!link || link.bad) return true;
  try {
    const g = await api('/contents/orders.json', link.key); if (g.status === 404) return true;
    if (g.status === 401 || g.status === 403) { link.bad = true; keep(); linkView(); return true; } if (!g.ok) return false;
    const j = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob((await g.json()).content.replace(/\s/g, '')), c => c.charCodeAt(0)))); let n = 0;
    let off = 0; for (const k in book) off += Desk.revoke(book[k], k, j.cancels || [], days); if (off) { save(); toast('أُلغي أمر بطلبك في المحادثة.'); }
    for (const k in book) n += Desk.inbox(book[k], k, j.orders || [], way, c => !!S[c], days);
    if (n) { save(); toast(n === 1 ? 'وصل أمر وهمي من محادثتك مع كلود.' : 'وصلت ' + n + ' أوامر وهمية من محادثتك مع كلود.'); }
    return true;
  } catch (e) { return false; }
}
// رصيد واحد للقسمين: خسارة أحدهما تُخصم من النقد المتاح في الآخر
const avail = () => Desk.spare(book, st);
// شراء توصيات المستشار من هذا الرصيد. يعمل في المتصفح المربوط، ويوقفه صاحبه متى شاء. ما فات وهو متوقف لا يُشترى لاحقًا
const autoSet = () => { try { return JSON.parse(get('paper_desk_auto')); } catch (e) { return null; } };
const autoOn = () => { const a = autoSet(); return a ? a.on : !!link; };
const liveNow = () => { const l = signal(), t = l && hhmm(mins(l.t) + 30); return l && l.g && t < '14:45' ? { day: px.live.day, code: l.c, time: t, ref: l.g.ref } : null; };
const autoList = () => autoOn() ? Desk.autoOrders(D.advice.rows, liveNow(), D.advice.low, D.advice.high).filter(x => x.at >= ((autoSet() || {}).since || '')) : [];
const lastDay = () => cache[px.days[px.days.length - 1]];
function quote(c) {
  const s = S[c], d = lastDay(), b = d && d.s[c];
  if (!s) return { p: st.pos[c] ? st.pos[c].last : null, ch: null };
  if (!b || !b.length || d.day < s.day) return { p: s.px, ch: s.pc ? s.px / s.pc - 1 : null, day: s.day };
  const base = s.day < d.day ? s.px : s.pc, p = b[b.length - 1][4];
  return { p, ch: base ? p / base - 1 : null, day: d.day };
}
const equity = (s = st) => s.cash + Object.entries(s.pos).reduce((a, [c, p]) => a + p.q * quote(c).p, 0);
// أول لحظة تداول بعد إرسال الأمر. أمر السوق نُفذ فعلًا إذا مرت، ولو لم يصل السعر بعد
function fillTime(t) {
  const h = t.slice(11, 16); if (trading(t) && h < '15:10') return h < '10:00' ? t.slice(0, 10) + 'T10:00:00' : t;
  return nextDay(t) + 'T10:00:00';
}
function nextDay(t) { let d = new Date(t.slice(0, 10) + 'T12:00Z'); do d = new Date(+d + 864e5); while (d.getUTCDay() > 4); return d.toISOString().slice(0, 10); }
function when(t) {
  const h = t.slice(11, 16);
  if (trading(t) && h < '10:00') return 'ينفذ عند افتتاح جلسة اليوم.';
  if (trading(t) && h < '15:10') return 'ينفذ بسعر السوق الآن، ويظهر لك السعر بعد نحو 20 دقيقة لأن أسعارنا متأخرة.';
  return (open(now()) ? '' : 'السوق مغلق. ') + 'ينفذ عند افتتاح جلسة ' + wd(nextDay(t)) + '.';
}

// في قسم الإغلاق يُؤجل الشراء المرسل أثناء الجلسة إلى الافتتاح التالي
const effective = t => sec === 'close' && trading(t) && t.slice(11, 16) >= '10:00' && t.slice(11, 16) < '15:15' ? t.slice(0, 10) + 'T15:15:00' : t;
const range = c => { const p = quote(c).p; return [Math.round(p * (1 + D.advice.low) * 100) / 100, Math.round(p * (1 + D.advice.high) * 100) / 100]; };

// ---------- المستشار
const won = m => D.methods[m] ? Math.round(D.methods[m].win * 100) : null;
const list = m => m.map(x => D.methods[x] ? D.methods[x].n : x).join('، ');
const pending = () => D.advice.rows.find(r => r.kind === 'next' && r.status === 'pending');
const nextAdvice = () => { const r = sec === 'close' && pending(); return r && now() < nextDay(r.day) + 'T10:00:00' ? r : null; };
// حالة نصائح المستشار بأسعار الجلسة الحالية، قبل أن يحدّثها التقرير المسائي
function followed() {
  const d = lastDay();
  return D.advice.rows.map(x => {
    if (x.status === 'closed' || x.status === 'skipped' || !d || d.day <= D.advice.day) return x;
    let y = x, bars = d.s[x.code] || [];
    if (x.status === 'pending') { if (!bars.length || d.day !== nextDay(x.day)) return x; const e = bars[0][1], g = e / S[x.code].px - 1; if (S[x.code].day < d.day && (g < D.advice.low || g > D.advice.high)) return { ...x, status: 'skipped', opened: e, entry_day: d.day }; y = { ...x, status: 'open', entry: e, entry_day: d.day, stop: e * .97, target: e * 1.03 }; }
    for (const b of bars) { const px = b[3] <= y.stop ? Math.min(b[1], y.stop) : b[2] >= y.target ? Math.max(b[1], y.target) : null; if (px) return { ...y, status: 'closed', exit: px, exit_day: d.day, ret: px / y.entry - 1 - D.advice.cost }; }
    return y;
  });
}
const mins = y => +y.slice(0, 2) * 60 + +y.slice(3, 5), hhmm = n => String(n / 60 | 0).padStart(2, '0') + ':' + String(n % 60).padStart(2, '0');
const liveAdvice = () => sec === 'live' ? signal() : null;
function signal() {
  if (!px.live || px.live.day !== now().slice(0, 10)) return null;
  const x = Object.entries(px.live.sig).map(([c, m]) => { const t = Object.entries(m).filter(([k]) => k !== 'ihm').sort((a, b) => a[1] < b[1] ? -1 : 1); return { c, m: t.map(y => y[0]), t: t.length >= 3 ? t[2][1] : null }; })
    .filter(y => y.t && S[y.c] && S[y.c].pure && S[y.c].val >= D.minval);
  x.sort((a, b) => a.t < b.t ? -1 : a.t > b.t ? 1 : S[b.c].val - S[a.c].val);
  const l = x[0]; if (!l) return null;
  l.at = hhmm(mins(l.t) + 15); l.late = mins(now().slice(11, 16)) > mins(l.t) + 90;      // الشمعة 15 دقيقة، فالإشارة تكتمل بنهايتها
  const d = lastDay(), b = d && d.day === px.live.day && d.s[l.c] || [], k = (mins(l.at) - 600) / 5, x0 = b.filter(z => z[0] < k), x1 = b.filter(z => z[0] >= k);
  l.g = x0.length ? { ref: x0[x0.length - 1][4], before: Math.max(...x0.map(z => z[2])), after: Math.max(0, ...x1.map(z => z[2])), low: Math.min(Infinity, ...x1.map(z => z[3])) } : null;
  return l;
}
// ما كتبه المستخدم من أسعار «سهم»، ويبقى إذا أعيد رسم الصفحة. النتيجة صالحة 3 دقائق
let chk = { c: null, p: '', h: '', r: null, t: 0 };
const num = x => parseFloat(x.replace(/[٠-٩]/g, d => '٠١٢٣٤٥٦٧٨٩'.indexOf(d)).replace(/[٫،,]/g, '.'));
function checkCard(l) {
  if (chk.c !== l.c) chk = { c: l.c, p: '', h: '', r: null, t: 0 }; if (chk.r && Date.now() - chk.t > 18e4) chk.r = null;
  const k = el('form', 'card call wait'); k.append(el('small', 'muted', 'إشارة أثناء الجلسة، الساعة ' + iso(l.at)), el('p', 'word', name(l.c) + ': افحص السعر أولًا'), el('p', '', 'اتفقت عليه ' + l.m.length + ' طرق عند سعر ' + f(l.g.ref) + '. اكتب الرقمين من منصة «سهم»:'));
  const row = el('div', 'two'), put = (t, id, key) => { const w = el('div', 'f'), b = el('label', '', t), i = el('input', 'in'); b.htmlFor = i.id = id; i.inputMode = 'decimal'; i.autocomplete = 'off'; i.value = chk[key]; i.oninput = () => { chk[key] = i.value; chk.r = null; out.replaceChildren(); }; w.append(b, i); row.append(w); };
  put('السعر الآن', 'chkp', 'p'); put('أعلى سعر اليوم', 'chkh', 'h');
  const out = el('div'), go = el('button', 'b main', 'افحص السعر'); out.setAttribute('role', 'status'); go.style.width = '100%';
  const say = () => { const r = chk.r; out.replaceChildren(); if (!r) return; if (r.ok === null) { out.append(el('p', 'err', r.m)); return; }
    const z = el('div', 'verd ' + (r.ok ? 'yes' : 'no')); z.append(el('b', '', r.ok ? 'تمم' : 'فات، لا تدخل'), el('span', '', r.m)); out.append(z);
    if (r.ok) { const b = btn('b buy', 'اشترِ وهميًا', () => ticket(l.c, 'buy', 'advice')); b.style.width = '100%'; out.append(el('p', 'muted', (way === 'trail' ? '' : 'هدف 3% عند ' + f(num(chk.p) * 1.03) + '، و') + 'وقف 3% عند ' + f(num(chk.p) * .97) + '. النتيجة صالحة 3 دقائق.'), b); } };
  k.onsubmit = e => { e.preventDefault(); chk.r = Desk.check(l.g, num(chk.p), num(chk.h)); chk.t = Date.now(); if (document.activeElement) document.activeElement.blur(); say(); };
  k.append(row, go, out, el('p', 'muted', 'الفحص يمنع الدخول المتأخر ولا يضمن الربح: ' + (p => 'هذه الإشارات ربحت سابقًا ' + Math.round(p.win / p.n * 100) + ' من كل 100.')(D.advice.past.live))); say(); return k;
}
const liveSig = c => px.live && px.live.day === now().slice(0, 10) ? Object.keys(px.live.sig[c] || {}).filter(k => k !== 'ihm') : [];
const sigs = c => sec === 'live' ? liveSig(c) : S[c].v;
function verdict(c) {
  const p = st.pos[c], q = quote(c).p;
  if (p) { const v = Desk.levels(p);
    if (v.stop != null && q <= v.stop) return ['اخرج', 'out', Desk.locked(p) != null ? 'رجع السعر إلى الوقف المتحرك.' : 'نزل السعر إلى وقف الخسارة.'];
    if (v.target != null && q >= v.target) return ['اخرج', 'out', 'وصل السعر إلى هدف الربح.'];
    return ['احتفظ', 'wait', p.tr ? 'السعر فوق الوقف المتحرك.' : 'السعر بين الوقف والهدف.']; }
  const n = nextAdvice(), l = liveAdvice(), s = S[c];
  if (n && n.code === c) return ['ادخل', 'go', 'هو نصيحة الجلسة القادمة: ' + n.methods.length + ' طرق أعطت إشارة عليه.'];
  if (l && l.c === c && !l.late) return ['افحص السعر', 'wait', 'اتفقت عليه ' + l.m.length + ' طرق لحظية الساعة ' + iso(l.at) + '. افحص سعره في «المستشار» قبل الدخول.'];
  if (sec === 'live') { const m = liveSig(c); return m.length ? ['راقب', 'wait', 'عليه الآن إشارة من: ' + list(m) + '. الدخول يحتاج اتفاق ثلاث طرق.'] : ['انتظر', '', 'لا توجد إشارة لحظية عليه.']; }
  if (s.v.length) return ['راقب', 'wait', 'عليه إشارة من: ' + list(s.v) + '. نجحت سابقًا ' + Math.max(...s.v.map(won)) + ' من كل 100 على الأكثر.'];
  return ['انتظر', '', 'لا توجد إشارة دخول عليه من أي طريقة.'];
}

// ---------- الرسم
function chart(points, lines = [], label = '') {
  const W = 340, H = 150, y0 = Math.min(...points, ...lines.map(l => l[0])), y1 = Math.max(...points, ...lines.map(l => l[0])), pad = (y1 - y0 || y1 * .01) * .08;
  const X = i => 4 + i * (W - 58) / Math.max(1, points.length - 1), Y = v => H - 8 - (v - y0 + pad) * (H - 16) / (y1 - y0 + 2 * pad), up = points[points.length - 1] >= points[0], k = up ? '#0b6b2a' : '#b3282a';
  const path = points.map((v, i) => (i ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(v).toFixed(1)).join('');
  const d = el('div'); d.innerHTML = `<svg class="ch" viewBox="0 0 ${W} ${H}" role="img"><path d="${path}L${X(points.length - 1)} ${H}L4 ${H}Z" fill="${k}" opacity=".08"/><path d="${path}" fill="none" stroke="${k}" stroke-width="2" stroke-linejoin="round"/>${lines.map(l => `<line x1="4" x2="${W - 54}" y1="${Y(l[0])}" y2="${Y(l[0])}" stroke="${l[1]}" stroke-dasharray="4 4"/>`).join('')}${(lines.length ? lines : [[y1, '#4f4f4f'], [y0, '#4f4f4f']]).map(l => `<text x="${W - 50}" y="${Y(l[0]) + 4}" font-size="12.5" fill="${l[1]}">${l[0] >= 1000 ? Math.round(l[0]).toLocaleString('en-US') : l[0].toFixed(2)}</text>`).join('')}</svg>`;
  d.firstChild.setAttribute('aria-label', label); return d;
}

// ---------- محفظتي
const use = k => { sec = k; st = book[k]; save(); };
const buyer = x => x.src === 'auto' ? 'اشتراه المستشار' : x.src === 'chat' ? 'من المحادثة' : x.src === 'advice' ? 'اشتريته بنصيحة المستشار' : 'اشتريته أنت';
// ما حدث في المحفظة، الأحدث أولًا: شراء أو بيع في أي قسم
const events = () => Object.values(book).flatMap(s => [...Object.entries(s.pos).map(([c, p]) => [p.t, 'شراء ' + f(p.q, 0) + ' سهم من ' + name(c) + ' بسعر ' + f(p.avg) + '.']), ...s.hist.flatMap(x => [[x.from, ''], [x.to, 'بيع ' + name(x.code) + (x.pnl >= 0 ? ' بربح ' : ' بخسارة ') + f(Math.abs(x.pnl), 0) + ' ريال.']])]).sort((a, b) => a[0] < b[0] ? 1 : -1).map(x => x[1]);
function posCard(c, p, sk) {
  const q = quote(c).p, v = Desk.levels(p), w = p.q * q - cost(p), a = el('div', 'card'), h = el('div', 'hd'), t = el('div'); t.append(el('h3', '', 'مركزك'), el('span', 'tag ' + (w > 0 ? 'go' : w < 0 ? 'out' : ''), w > 0 ? 'رابح' : w < 0 ? 'خاسر' : 'بلا تغير')); const e = el('div', 'end'); e.append(el('b', cls(w), sg(w) + ' ريال'), el('span', 'n ' + cls(w), pc(w / cost(p))));
  h.append(t, e); a.append(h);
  const k = el('div', 'kv'); for (const [x, y] of [['الكمية', f(p.q, 0)], ['متوسط التكلفة', f(p.avg)], ['القيمة السوقية', f(p.q * q, 0)]]) { const z = el('div'); z.append(el('small', '', x), el('b', '', y)); k.append(z); } a.append(k);
  if (v.stop != null && v.target != null) {
    const tr = el('div', 'track'), i = el('i'); i.style.left = Math.max(0, Math.min(100, (q - v.stop) / (v.target - v.stop) * 100)) + '%'; tr.append(i);
    const n = el('div', 'ends'); n.append(el('span', '', 'وقف ' + f(v.stop)), el('span', '', 'هدف ' + f(v.target))); a.append(tr, n);
  } else if (p.tr) { const k = Desk.locked(p); a.append(el('p', '', 'وقف متحرك: يُباع إذا نزل إلى ' + f(v.stop) + (k != null ? '، أي ربح نحو ' + iso(k + '%') + ' قبل العمولة.' : '. يبدأ بالصعود عند ' + f(p.avg * 1.03) + '.')));
  } else a.append(el('p', 'muted', 'وقف: ' + f(v.stop) + ' · هدف: ' + f(v.target)));
  a.append(el('p', 'muted', buyer(p) + ' ' + short(p.t) + '. ' + (p.hold == null ? 'بلا مدة محددة.' : p.hold === 0 ? 'يُباع عند إغلاق اليوم نفسه.' : 'المدة: مضت ' + f(p.held, 0) + ' من ' + f(p.hold, 0) + ' جلسات بعد يوم الشراء، ثم يُباع عند الإغلاق.')));
  const b = btn('b', p.tr ? 'عدّل الوقف والمدة' : 'عدّل الوقف والهدف', () => { use(sk); edit(c); }); b.style.width = '100%'; b.style.marginTop = '12px'; a.append(b); return a;
}
// ربح السهم بعد عمولة شرائه، فيطابق مجموع القائمة قيمة المحفظة
const cost = p => p.q * p.avg * (1 + Desk.FEE);
const owns = () => Object.keys(book).flatMap(s => Object.keys(book[s].pos).map(c => [s, c]));
const homeOf = c => (owns().find(x => x[1] === c) || [open(now()) ? 'live' : 'close'])[0];      // أمرك أثناء الجلسة ينفذ الآن، وخارجها عند الافتتاح
function port() {
  const a = $('pos'), k = owns(); a.replaceChildren();
  if (!k.length) { a.append(el('p', 'none', 'لا تملك أسهمًا الآن.')); return; }
  const h = el('div', 'hr'); for (const x of ['السهم', 'السعر', 'الربح/الخسارة']) h.append(el('span', '', x)); a.append(h);
  k.sort((x, y) => quote(y[1]).p * book[y[0]].pos[y[1]].q - quote(x[1]).p * book[x[0]].pos[x[1]].q).forEach(([s, c]) => {
    const p = book[s].pos[c], q = quote(c).p, w = p.q * q - cost(p), b = btn('hr', null, () => { use(s); detail(c); }), l = el('div'), m = el('div'), e = el('div');
    l.append(el('b', '', name(c)), el('small', '', f(p.q, 0) + ' سهم'), el('small', '', 'التكلفة ' + f(p.avg)));
    m.append(el('b', 'n', f(q)), el('small', '', 'القيمة'), el('small', 'n', f(p.q * q, 0)));
    e.append(el('b', 'n ' + cls(w), sg(w)), el('span', 'n ' + cls(w), pc(w / cost(p)))); b.append(l, m, e); a.append(b); });
}
function orders() {
  const o = $('ord'), w = Object.keys(book).flatMap(s => book[s].ord.map(x => [s, x])); o.replaceChildren(); if (!w.length) o.append(el('p', 'card muted', 'لا توجد أوامر قائمة.'));
  w.forEach(([s, x]) => { const c = el('div', 'card'), h = el('div', 'hd'), t = el('div'), side = el('span', 'tag ' + (x.side === 'buy' ? 'go' : 'out'), x.side === 'buy' ? 'شراء' : 'بيع'); t.append(el('h3', '', name(x.code)), side, el('p', '', f(x.q, 0) + ' سهم ' + (x.limit ? 'بسعر ' + f(x.limit) + '، لجلسة واحدة' : 'بسعر السوق')), el('p', 'muted', (x.src === 'auto' ? 'أرسله المستشار ' : 'أُرسل ') + short(x.sent || x.at) + '.' + (x.min ? ' يُلغى إذا افتتح خارج ' + f(x.min) + ' إلى ' + f(x.max) + '.' : '')));
    h.append(t, btn('b', 'إلغاء', () => { if (!x.limit && now() >= fillTime(x.at)) return toast('نُفذ الأمر في السوق. ننتظر وصول السعر المتأخر فقط.'); Desk.cancel(book[s], x.id); save(); draw(); })); c.append(h);
    c.append(el('p', 'muted', x.limit ? 'ينفذ إذا وصل السعر إلى حدك.' : now() < fillTime(x.at) ? when(x.at) : 'نُفذ، وننتظر وصول سعر الساعة ' + iso(fillTime(x.at).slice(11, 16)) + '.')); o.append(c); });
  // كل تنفيذ في سطر: الشراء، ثم البيع مع ربحه أو خسارته وسببه
  const done = Object.values(book).flatMap(s => [...Object.entries(s.pos).map(([c, p]) => ({ t: p.t, c, q: p.q, p: p.avg, src: p.src })), ...s.hist.flatMap(x => [{ t: x.from, c: x.code, q: x.q, p: x.buy, src: x.src }, { t: x.to, c: x.code, q: x.q, p: x.sell, x }])]).sort((x, y) => x.t < y.t ? 1 : x.t > y.t ? -1 : x.x ? -1 : 1).slice(0, 40), l = $('done'); l.replaceChildren(); if (!done.length) l.append(el('p', 'none', 'لم يُنفذ أي أمر بعد.'));
  done.forEach(d => { const z = el('div', 'r'), i = el('div'), e = el('div', 'end'); i.append(el('span', 'tag ' + (d.x ? 'out' : 'go'), d.x ? 'بيع' : 'شراء'), ' ', el('b', '', name(d.c)), el('br'), el('small', '', f(d.q, 0) + ' سهم · ' + short(d.t) + (d.src === 'auto' ? ' · المستشار' : ''))); if (d.x) i.append(el('br'), el('span', '', Desk.reason(d.x, D.tasi))); e.append(el('b', 'n', f(d.p))); if (d.x) e.append(el('b', 'n ' + cls(d.x.pnl), sg(d.x.pnl)), el('span', 'n ' + cls(d.x.pnl), pc(d.x.ret))); z.append(i, e); l.append(z); });
  const n = $('notes'); n.replaceChildren(); Object.values(book).flatMap(s => s.note).sort((x, y) => x.t < y.t ? -1 : 1).slice(-3).reverse().forEach(x => n.append(el('p', 'muted', short(x.t) + ' · ' + name(x.code) + ': ' + x.m)));
}

// ---------- السوق
function market() {
  const q = $('q').value.trim(), b = $('stocks'); b.replaceChildren();
  let k = Object.keys(S).filter(c => (!q || (S[c].n + ' ' + c).includes(q)) && (filter === 'all' || filter === 'pure' && S[c].pure || filter === 'sig' && sigs(c).length || filter === 'up' || filter === 'down'));
  const ch = c => quote(c).ch || 0;
  k.sort(filter === 'up' ? (x, y) => ch(y) - ch(x) : filter === 'down' ? (x, y) => ch(x) - ch(y) : filter === 'sig' ? (x, y) => sigs(y).length - sigs(x).length : (x, y) => S[y].val - S[x].val);
  if (filter === 'up' || filter === 'down') k = k.slice(0, 30);
  k.forEach(c => { const z = quote(c), r = btn('r', null, () => { use(homeOf(c)); detail(c); }), l = el('div'), e = el('div', 'end'); l.append(el('b', '', S[c].n), ' ', el('small', '', c)); 
    const m = sigs(c).length; if (m) l.append(el('br'), el('span', 'tag wait', m === 1 ? 'إشارة واحدة' : 'إشارات: ' + m)); else if (!S[c].pure) l.append(el('br'), el('small', '', S[c].view));
    e.append(el('b', 'n', f(z.p)), el('span', 'n ' + cls(z.ch), pc(z.ch))); r.append(l, e); b.append(r); });
  if (!k.length) b.append(el('p', 'muted', filter === 'sig' ? (sec === 'live' ? 'لا توجد إشارات لحظية الآن. تظهر أثناء الجلسة.' : 'لا توجد إشارات.') : 'لا توجد نتيجة. جرّب الرمز من أربعة أرقام.'));
}
function show(node) { const d = $('dlg'); $('body').replaceChildren(node); if (!d.open) d.showModal(); d.scrollTop = 0; }
const close = () => { $('dlg').close(); sheet = null; };
function head(title, sub) { const h = el('div', 'hd'), t = el('div'); t.append(el('h3', '', title)); if (sub) t.append(el('p', 'muted', sub)); const x = btn('x', '✕', close); x.setAttribute('aria-label', 'إغلاق'); h.append(t, x); return h; }
function detail(c, mode = 'day') {
  const s = S[c], z = quote(c), a = el('div'), v = verdict(c), d = lastDay(); a.append(head(s.n + ' ' + c, s.pure ? 'من القائمة النقية' : 'ليس في القائمة النقية: ' + s.view));
  const p = el('p'); p.append(el('span', 'big n', f(z.p)), ' ', el('b', 'n ' + cls(z.ch), pc(z.ch))); a.append(p);
  const g = el('div', 'seg'); for (const [m, x] of [['day', 'آخر جلسة'], ['long', '3 أشهر']]) { const b = btn('', x, () => detail(c, m)); b.setAttribute('aria-pressed', m === mode); g.append(b); } a.append(g);
  const own = st.pos[c] ? Desk.levels(st.pos[c]) : null, lines = own && mode === 'day' ? [[own.stop, '#b3282a'], [own.target, '#0b6b2a']].filter(l => l[0]) : [];
  const pts = mode === 'day' ? (d && d.s[c] || []).map(b => b[4]) : s.c; a.append(pts.length > 1 ? chart(pts, lines, 'حركة سعر ' + s.n) : el('p', 'muted', 'لا توجد شموع لهذه الجلسة.'));
  if (st.pos[c]) a.append(posCard(c, st.pos[c], sec));
  const t = el('div', 'card'); t.append(el('span', 'tag ' + v[1], 'المستشار: ' + v[0]), el('p', '', v[2])); a.append(t);
  a.append(el('p', 'muted', 'الاتجاه: ' + s.tr + '. متوسط التداول اليومي ' + f(s.val, 1) + ' مليون ريال.'));
  const b = el('div', 'btns'); if (st.pos[c]) b.append(btn('b sell', 'بيع', () => ticket(c, 'sell'))); b.append(btn('b buy', 'شراء', () => ticket(c, 'buy'))); a.append(b); show(a);
}

// ---------- نافذة الأمر
function field(label, id, val, attr = {}) { const w = el('div', 'f'), l = el('label', '', label), i = el('input', 'in'); l.htmlFor = i.id = id; i.type = 'number'; i.inputMode = 'decimal'; i.step = 'any'; i.min = 0; i.value = val; Object.assign(i, attr); w.append(l, i); return [w, i]; }
function ticket(c, side, src) {
  const z = quote(c).p, a = el('form'), buy = side === 'buy', p = st.pos[c]; let kind = 'mkt';
  a.append(head((buy ? 'شراء ' : 'بيع ') + name(c), 'آخر سعر ' + f(z) + ' ريال، متأخر نحو 15 دقيقة'));
  const seg = el('div', 'seg'); const kb = [['mkt', 'بسعر السوق'], ['lim', 'بسعر أحدده']].map(([k, x]) => { const b = btn('', x, () => { kind = k; upd(); }); seg.append(b); return [k, b]; }); a.append(seg);
  const [lw, li] = field('السعر الذي تقبله', 'lim', z.toFixed(2)); a.append(lw);
  const max = () => buy ? Math.floor(avail() / ((kind === 'lim' && +li.value || z) * (1 + Desk.FEE))) : p.q - Desk.selling(st, c);
  const qw = el('div', 'f'), ql = el('label', '', 'عدد الأسهم'), row = el('div', 'qty'), qi = el('input', 'in'); ql.htmlFor = qi.id = 'qty'; qi.type = 'number'; qi.inputMode = 'numeric'; qi.min = 1; qi.step = 1; qi.value = buy ? Math.max(1, Math.floor(max() * .1)) : max();
  const stp = (x, n) => { const b = btn('b', x, () => { qi.value = Math.max(1, (parseInt(qi.value) || 0) + n * Math.max(1, Math.round(max() / 100))); upd(); }); b.setAttribute('aria-label', n > 0 ? 'زد العدد' : 'أنقص العدد'); return b; };
  row.append(stp('+', 1), qi, stp('−', -1)); qw.append(ql, row); a.append(qw);
  const ch = el('div', 'chips'); (buy ? [.1, .25, .5, 1] : [.25, .5, 1]).forEach(x => ch.append(btn('', x === 1 ? 'الكل' : iso(x * 100 + '%') + (buy ? ' من النقد' : ''), () => { qi.value = Math.max(1, Math.floor(max() * x)); upd(); }))); a.append(ch);
  let ti, si, tb, hold = Desk.WEEK, xb = [], xs;
  if (buy) { const g = el('div', 'seg'); g.setAttribute('role', 'group'); g.setAttribute('aria-label', 'طريقة البيع'); xb = Object.keys(WAY).map(k => { const b = btn('', WAY[k], () => { setWay(k); upd(); }); g.append(b); return [k, b]; }); xs = el('p', 'muted'); a.append(el('label', '', 'طريقة البيع'), g, xs); }
  if (buy) { const w = el('div', 'three'), [tw, t1] = field('بع عند ربح %', 'tp', 3), [sw, s1] = field('بع عند خسارة %', 'sl', 3), hw = el('div', 'f'), hl = el('label', '', 'مدة الصبر'), hs = el('select', 'in'); hl.htmlFor = hs.id = 'hold'; [['0', 'اليوم نفسه'], ['1', 'يوم'], ['2', 'يومان'], ['3', '3 أيام'], ['5', 'أسبوع'], ['', 'مفتوحة']].forEach(([v, x]) => { const o = el('option', '', x); o.value = v; hs.append(o); }); hs.value = '5'; hs.onchange = () => { hold = hs.value ? +hs.value : null; }; hw.append(hl, hs); w.append(tw, sw, hw); a.append(w); ti = t1; si = s1; tb = tw; }
  let band = null, bi = null;
  if (buy && sec === 'close' && !open(now())) { band = range(c); const w = el('label', 'card ck'); bi = el('input'); bi.type = 'checkbox'; bi.checked = true; bi.id = 'band'; w.append(bi, el('span', '', 'ألغِ الشراء إذا افتتح السهم خارج النطاق من ' + f(band[0]) + ' إلى ' + f(band[1]))); a.append(w); }
  const sum = el('div', 'card sum'), err = el('p', 'err'); err.setAttribute('role', 'alert'); a.append(sum, el('p', 'muted', when(buy ? effective(now()) : now())), err);
  const okb = el('button', 'b ' + side, buy ? 'أرسل أمر الشراء' : 'أرسل أمر البيع'); okb.style.width = '100%'; a.append(okb);
  const pct = i => { const v = parseFloat(i.value); return v > 0 && v < 100 ? v / 100 : null; };
  function upd() {
    kb.forEach(([k, b]) => b.setAttribute('aria-pressed', k === kind)); lw.hidden = kind !== 'lim'; if (bi) bi.parentNode.hidden = kind === 'lim'; err.textContent = ''; const tr = buy && way === 'trail'; if (buy) { xb.forEach(([k, b]) => b.setAttribute('aria-pressed', k === way)); xs.textContent = waySay(way); tb.hidden = tr; }
    const q = parseInt(qi.value) || 0, r = kind === 'lim' && +li.value || z, cost = q * r, fee = cost * Desk.FEE; sum.replaceChildren();
    const line = (x, y, k) => sum.append(el('span', '', x), el('b', k || '', y));
    if (buy) { line('قيمة الأسهم', f(cost)); line('العمولة', f(fee)); line('الإجمالي', f(cost + fee) + ' ريال'); const paid = cost + fee, at = m => q * r * m * (1 - Desk.FEE) - paid;
      if (tr) line('إذا وصل ' + f(r * 1.03) + ' ثم رجع إلى ' + f(r * 1.02), sg(at(1.02)) + ' ريال', cls(at(1.02))); else if (pct(ti)) line('إذا وصل الهدف ' + f(r * (1 + pct(ti))), sg(at(1 + pct(ti))) + ' ريال', 'pos'); if (pct(si)) line('إذا وصل الوقف ' + f(r * (1 - pct(si))), sg(at(1 - pct(si))) + ' ريال', 'neg'); line('النقد المتاح', f(avail()));
    } else { const net = cost - fee, w = net - q * p.avg * (1 + Desk.FEE); line('يصلك بعد العمولة', f(net) + ' ريال'); line(w >= 0 ? 'ربح الصفقة' : 'خسارة الصفقة', sg(w) + ' ريال', cls(w)); }
  }
  a.noValidate = true; a.oninput = upd;
  a.onsubmit = e => { e.preventDefault(); const real = now(), t = buy ? effective(real) : real, o = { sent: real, code: c, side, q: Number(qi.value), ref: z, limit: kind === 'lim' ? Number(li.value) : null, src: src || 'me' };
    if (buy) Object.assign(o, way === 'trail' ? { tp: null, sl: pct(si), hold, tr: true } : { tp: pct(ti), sl: pct(si), hold }, bi && bi.checked && !o.limit ? { min: band[0], max: band[1] } : {}); const m = buy && o.q * (o.limit || z) * (1 + Desk.FEE) > avail() + .005 ? 'الرصيد المتاح لا يكفي.' : Desk.place(st, o, t); if (m) { err.textContent = m; return; } save(); close(); go('orders'); toast('وصل الأمر. ' + (o.limit ? 'ينفذ إذا وصل السعر إلى حدك خلال جلسة واحدة.' : when(t))); };
  upd(); show(a);
}
function edit(c) {
  const p = st.pos[c], a = el('form'), w = el('div', 'three'); a.append(head((p.tr ? 'الوقف المتحرك: ' : 'وقف وهدف ') + name(c), 'النسبة من سعر شرائك ' + f(p.avg)));
  const [t, ti] = field('بع عند ربح %', 'tp', p.tp == null ? '' : +(p.tp * 100).toFixed(2)), [s, si] = field('بع عند خسارة %', 'sl', p.sl == null ? '' : +(p.sl * 100).toFixed(2)), [h, hi] = field('أيام الصبر', 'hold', p.hold ?? '', { step: 1 }); w.append(t, s, h); t.hidden = !!p.tr;
  const o = el('p', 'muted'), g = i => { const v = parseFloat(i.value); return v > 0 && v < 100 ? v / 100 : null; }, u = () => { const v = Desk.levels({ avg: p.avg, tp: g(ti), sl: g(si), tr: p.tr, hi: p.hi }); o.textContent = p.tr ? 'يُباع الآن إذا نزل إلى ' + f(v.stop) + '. ' + (Desk.locked(p) != null ? 'ارتفع الوقف فوق سعر الشراء، فلم تعد نسبة الخسارة مؤثرة.' : '') : 'هدف ' + f(v.target) + '، ووقف ' + f(v.stop) + '. اترك الخانة فارغة لإلغائها.'; };
  const b = el('button', 'b main', 'احفظ'); b.style.width = '100%'; a.append(w, o, b); a.noValidate = true; a.oninput = u; u();
  a.onsubmit = e => { e.preventDefault(); p.tp = p.tr ? null : g(ti); p.sl = g(si); const n = parseInt(hi.value); p.hold = n >= 0 ? n : null; save(); close(); draw(); toast('حُفظ التعديل، ويسري على الأسعار التي لم تصل بعد.'); }; show(a);
}

// ---------- المستشار
// أسهم نقية مرتفعة 3% أو أكثر الآن. قائمة مراقبة فقط: الشراء منها لم يربح في التجربة (desk/backtest/open_strength.py)
const strong = () => lastDay() && lastDay().day === now().slice(0, 10) ? Object.keys(S).filter(c => S[c].pure && S[c].val >= D.minval && lastDay().s[c] && quote(c).ch >= .03).sort((x, y) => quote(y).ch - quote(x).ch).slice(0, 5) : [];
function strongView() {
  const b = $('strong'), k = strong(), live = true; b.replaceChildren(); $('strongbox').hidden = !lastDay() || lastDay().day !== now().slice(0, 10) || !k.length;
  $('strongh').textContent = open(now()) ? 'الأقوى الآن' : 'الأقوى اليوم'; $('strongo').hidden = live; b.hidden = !live || !k.length;
  $('strongnote').textContent = !live ? k.map(c => name(c) + ' ' + pc(quote(c).ch)).join('، ') + '. للمراقبة والتجربة في قسم «لحظي».' : k.length ? 'راقبها أو جرّبها وهميًا، فهي ليست نصيحة دخول. جرّبنا شراء ما ارتفع 3% في أول 5 دقائق بقاعدتك: ربح 48 من كل 100 (149 تجربة)، والتعادل يحتاج 59.' : 'لا يوجد الآن سهم نقي مرتفع 3% أو أكثر بسيولة كافية.';
  k.forEach(c => { const q = quote(c), x = el('button', 'r'), i = el('div'), n = el('div', 'end'); x.type = 'button'; i.append(el('b', '', name(c)), el('br'), el('small', '', q.ch >= .09 ? 'قريب من حد الارتفاع اليومي' : 'راقب')); n.append(el('b', 'n', f(q.p)), el('b', 'n ' + cls(q.ch), pc(q.ch))); x.append(i, n); x.onclick = () => { use(homeOf(c)); detail(c); }; b.append(x); });
}
function adviceView() {
  const a = $('adv'); if (a.contains(document.activeElement) && document.activeElement.tagName === 'INPUT') return; a.replaceChildren(); const n = nextAdvice(), l = liveAdvice();
  const call = (title, c, why, m, ps, rg) => { const k = el('div', 'card call'); k.append(el('small', 'muted', title), el('p', 'word', 'ادخل: ' + name(c)), el('p', '', why)); if (rg) { const z = el('p', 'rng'); z.append(el('small', '', 'اشترِ فقط إذا كان السعر بين'), el('b', 'n', f(rg[0]) + ' و ' + f(rg[1])), el('small', '', 'خارج هذا النطاق التوصية ملغاة، سواء ارتفع السهم أو هبط.')); k.append(z); } k.append(el('p', 'muted', 'الطرق: ' + list(m) + '.')); const q = quote(c).p; k.append(way === 'trail' ? el('p', '', 'بع إذا نزل إلى ' + f(q * .97) + ' (خسارة 3%). إذا وصل ' + f(q * 1.03) + ' ارفع مستوى البيع إلى ' + f(q * 1.02) + '، ثم ارفعه 1% مع كل 1% صعود. وإلا فعند إغلاق ثاني جلسة بعد الشراء.') : el('p', '', 'بع عند ربح 3% (نحو ' + f(q * 1.03) + ') أو خسارة 3% (نحو ' + f(q * .97) + ')، وإلا فعند إغلاق ثاني جلسة بعد الشراء.'), el('p', 'muted', ps)); const b = el('div', 'btns'); b.append(btn('b', 'شاهد السهم', () => detail(c)), ...(st.pos[c] || st.ord.some(x => x.code === c) ? [btn('b', 'الأمر قائم', () => go('orders'))] : [btn('b buy', 'اشترِ وهميًا', () => ticket(c, 'buy', 'advice'))])); k.append(b); a.append(k); };
  const rate = p => 'هذا الاختيار نجح سابقًا ' + Math.round(p.win / p.n * 100) + ' مرة من كل 100 (' + f(p.n, 0) + ' تجربة).';
  if (l && l.late) { const k = el('div', 'card'); k.append(el('p', '', 'اختار المستشار أثناء جلسة اليوم ' + name(l.c) + ' الساعة ' + iso(l.at) + '، وفات وقت الدخول.')); a.append(k); }
  else if (l && l.g && autoOn() && !liveNow()) a.append(el('p', 'card', 'ظهرت إشارة على ' + name(l.c) + ' قرب نهاية الجلسة، فلا يشتريها المستشار.'));
  else if (l && l.g && autoOn()) { const k = el('div', 'card call'); k.append(el('p', 'word', 'اشترِ: ' + name(l.c)), el('p', '', 'اتفقت عليه ' + l.m.length + ' طرق. يشتريه المستشار من رصيدك الساعة ' + iso(liveNow().time) + '، ويظهر في «المحفظة».')); a.append(k); }
  else if (l && l.g) a.append(checkCard(l));
  if (n) call('للجلسة القادمة، عند الافتتاح', n.code, n.methods.length === 1 ? 'أعطت طريقة واحدة إشارة عليه.' : 'أعطت ' + n.methods.length + ' طرق إشارة عليه، وهو الأكثر اتفاقًا في القائمة النقية.', n.methods, rate(D.advice.past.next), range(n.code));
  if (!n && (!l || l.late)) { const k = el('div', 'card'); k.append(el('p', '', sec === 'live' ? 'لا توجد نصيحة لحظية الآن. تظهر إذا اتفقت ثلاث طرق على سهم واحد، ولا يكتمل ذلك قبل نحو 11:05 بسبب تأخر الأسعار.' : 'لا توجد توصية الآن. تصدر توصية الجلسة القادمة نحو الساعة 8:30 مساءً من أيام التداول.')); a.append(k); }
  const o = $('advopen'); o.replaceChildren(); const r = followed().filter(x => x.kind === SEC[sec].kind && x.status !== 'pending' && x.entry_day).slice(-8).reverse(); $('advh').hidden = !r.length;
  r.forEach(x => { if (x.status === 'skipped') { const c = el('div', 'card'); c.append(el('h3', '', name(x.code)), el('p', 'muted', 'أُلغيت التوصية: افتتح ' + short(x.entry_day) + ' عند ' + f(x.opened) + '، خارج النطاق.')); o.append(c); return; }
    const c = el('div', 'card'), h = el('div', 'hd'), t = el('div'), q = quote(x.code).p, out = x.status === 'closed' || q <= x.stop || q >= x.target, g = x.status === 'closed' ? x.ret : q / x.entry - 1;
    t.append(el('h3', '', name(x.code)), el('p', 'muted', 'دخل ' + short(x.entry_day) + ' بسعر ' + f(x.entry) + (x.status === 'closed' ? '، وخرج ' + short(x.exit_day) + ' بسعر ' + f(x.exit) + '.' : '. هدف ' + f(x.target) + ' ووقف ' + f(x.stop) + '.'))); const e = el('div', 'end'); e.append(el('span', 'tag ' + (out ? 'out' : 'wait'), x.status === 'closed' ? 'خرج' : out ? 'اخرج الآن' : 'احتفظ'), el('b', 'n ' + cls(g), pc(g))); h.append(t, e); c.append(h); if (x.trail) c.append(el('p', 'muted', 'بالوقف المتحرك: ' + (x.trail.status === 'closed' ? 'خرج بسعر ' + f(x.trail.price) + '، النتيجة ' : 'ما زالت مفتوحة، ') + pc(x.trail.ret) + '.')); o.append(c); });
}

// ---------- النتائج
function shift(d, n) { return new Date(+new Date(d + 'T12:00Z') - n * 864e5).toISOString().slice(0, 10); }
function change(series, first, n, end) {           // التغير منذ بداية الفترة: [ريال، نسبة]
  if (!series.length && end == null) return null; const from = n ? shift(now().slice(0, 10), n) : '0', old = series.filter(x => x[0] < from).pop(), base = old ? old[1] : first, last = end ?? series[series.length - 1][1]; return [last - base, last / base - 1]; }
function whole() { const B = Object.values(book), base = book.close.start, days = [...new Set(B.flatMap(s => s.eq.map(x => x[0])))].sort(); return days.map(d => [d, base + B.reduce((a, s) => a + ((s.eq.filter(x => x[0] <= d).pop() || [0, s.start])[1] - s.start), 0)]); }
function results() {
  document.querySelectorAll('#span button').forEach(b => b.setAttribute('aria-pressed', +b.dataset.n === span));
  const b = $('rows'); b.replaceChildren(); const W = whole(), base = book.close.start, t0 = Object.values(book).map(s => s.created).sort()[0].slice(0, 10), from = span ? shift(now().slice(0, 10), span) : '0', T = D.tasi, tb = [...T].filter(x => x[0] <= t0).pop() || T[0], start = span && from > t0 ? [...T].filter(x => x[0] < from).pop() || tb : tb;
  const me = change(W, base, span, base + Object.values(book).reduce((a, s) => a + equity(s) - s.start, 0)), lt = T[T.length - 1];
  for (const [x, y] of [['محفظتي', me], ['مؤشر تاسي', [null, lt[1] / start[1] - 1]]]) { const r = el('tr'); r.append(el('td', '', x), el('td', cls(y[1]), y[0] == null ? '—' : sg(y[0]) + ' ريال'), el('td', cls(y[1]), pc(y[1]))); b.append(r); }
  const h = Object.values(book).flatMap(s => s.hist).sort((x, y) => x.to < y.to ? -1 : 1).filter(x => x.to.slice(0, 10) >= from), s = Desk.score(h), k = $('stats'); k.replaceChildren();
  for (const [x, y] of [['صفقات منتهية', f(s.n, 0)], ['ربح منها', f(s.win, 0)], ['متوسط الصفقة بعد العمولة', pc(s.mean)]]) k.append(el('span', '', x), el('b', '', y));
  const e = $('curve'); e.replaceChildren(); if (W.length > 1) e.append(chart([base, ...W.map(x => x[1])], [], 'قيمة محفظتك بعد كل جلسة'));
  const all = Object.values(book).flatMap(s => s.hist), adv = D.advice.rows.filter(x => x.status === 'closed'), avg = x => x.reduce((a, y) => a + y, 0) / x.length, wb = $('ways'); wb.replaceChildren();
  for (const w in WAY) { const mine = all.filter(x => !!x.tr === (w === 'trail')).map(x => x.ret), his = w === 'trail' ? adv.filter(x => x.trail && x.trail.status === 'closed').map(x => x.trail.ret) : adv.map(x => x.ret), r = el('tr'); r.append(el('td', '', WAY[w]));
    for (const v of [mine, his]) { const d = el('td', v.length ? cls(avg(v)) : 'muted', v.length ? pc(avg(v)) : '—'); d.append(el('br'), el('small', 'muted', v.length ? 'عدد الصفقات ' + f(v.length, 0) : 'لا صفقات')); r.append(d); } wb.append(r); }
  const l = $('hist'); l.replaceChildren(); if (!h.length) l.append(el('p', 'muted', 'لم تنتهِ أي صفقة في هذه الفترة. تظهر هنا بعد أول بيع.'));
  h.slice(-40).reverse().forEach(x => { const r = el('div', 'r'), i = el('div'), n = el('div', 'end'); i.append(el('b', '', name(x.code)), ' ', el('small', '', x.why + (x.why === 'الوقف المتحرك' ? '' : ' · ' + WAY[x.tr ? 'trail' : 'fixed']) + (x.src === 'advice' || x.src === 'auto' ? ' · من المستشار' : '')), el('br'), el('span', '', Desk.reason(x, D.tasi)), el('br'), el('small', '', f(x.q, 0) + ' سهم · شراء ' + f(x.buy) + ' ' + short(x.from) + ' · بيع ' + f(x.sell) + ' ' + short(x.to))); n.append(el('b', 'n ' + cls(x.pnl), sg(x.pnl)), el('span', 'n ' + cls(x.pnl), pc(x.ret))); r.append(i, n); l.append(r); });
}

function draw() {
  $('exitsay').textContent = waySay(way) + ' يسري اختيارك على المشتريات الجديدة فقط.'; document.querySelectorAll('#exit button').forEach(b => b.setAttribute('aria-pressed', b.dataset.x === way)); document.querySelectorAll('#auto button').forEach(b => b.setAttribute('aria-pressed', (b.dataset.a === 'on') === autoOn())); $('autosay').textContent = autoOn() ? 'يشتري المستشار توصياته ويبيعها من رصيدك الوهمي، بنحو 10% لكل صفقة. تستطيع إلغاء أمر الافتتاح قبل الساعة 10:00.' : 'لن يشتري المستشار شيئًا. ترى توصياته، وترسل الأوامر بنفسك.';
  strongView(); const sg0 = signal(), hot = !autoOn() && sec === 'close' && sg0 && sg0.g && !sg0.late && !st.pos[sg0.c]; $('sigbox').hidden = !hot; if (hot) $('sigsay').textContent = name(sg0.c) + '، الساعة ' + iso(sg0.at) + '. لا تدخل قبل فحص السعر.';
  // رقم واحد لكل القسمين، حتى لا تبدو خسارة أحدهما كأنها اختفت عند فتح الآخر
  const t = now(), L = lastDay(), B = Object.values(book), base = book.close.start, all = B.reduce((a, s) => a + equity(s) - s.start, 0), q = base + all, held = B.reduce((a, s) => a + equity(s) - s.cash, 0);
  const day = B.reduce((a, s) => { if (!L || L.day < s.created.slice(0, 10)) return a; const p = s.eq.filter(x => x[0] < L.day).pop(); return a + equity(s) - (p ? p[1] : s.start); }, 0);
  $('tot').textContent = f(q); $('all').textContent = sg(all) + ' ريال (' + pc(all / base) + ')'; $('all').className = 'n ' + (all > .005 ? 'g' : all < -.005 ? 'l' : '');
  $('which').textContent = 'قيمة المحفظة (ريال وهمي)'; $('ttl').textContent = document.querySelector('.tabs [data-t=' + tab + '] span').textContent; document.querySelector('.acct').hidden = tab !== 'port'; $('orig').textContent = 'المبلغ الأصلي ' + f(base, 0); $('other').hidden = !!link || tab !== 'port';
  $('cash').textContent = f(avail(), 0); $('val').textContent = f(held, 0); $('day').textContent = sg(day); $('day').className = 'n ' + (day > .005 ? 'g' : day < -.005 ? 'l' : '');
  $('st').className = 'st' + (open(t) ? ' on' : ''); $('sttx').textContent = failed ? 'تعذر جلب الأسعار، نعرض آخر إغلاق' : (open(t) ? 'الجلسة مفتوحة' : 'السوق مغلق') + (lastDay() && lastDay().final && !open(t) ? ' · إغلاق ' + short(lastDay().day) : px.asof ? ' · أسعار ' + short(px.asof.replace(' ', 'T')) : '');
  $('nosave').hidden = saved; $('say').textContent = SEC[sec].say; document.querySelectorAll('#sec button').forEach(b => b.setAttribute('aria-pressed', b.dataset.s === sec));
  document.querySelectorAll('.view').forEach(v => { v.hidden = v.id !== 'v-' + tab; }); document.querySelectorAll('.tabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.t === tab));
  ({ port, market, orders, advice: adviceView, results })[tab]();
}
function go(t) { tab = t; draw(); scrollTo(0, 0); }
let tm; function toast(x) { const t = $('toast'); t.textContent = x; t.hidden = false; clearTimeout(tm); tm = setTimeout(() => { t.hidden = true; }, 6000); }

document.querySelectorAll('#auto button').forEach(b => b.onclick = () => { const on = b.dataset.a === 'on'; if (on === autoOn()) return; try { localStorage.setItem('paper_desk_auto', JSON.stringify({ on, since: now() })); } catch (e) { saved = false; } draw(); load(); });
document.querySelectorAll('#sec button').forEach(b => b.onclick = () => { sec = b.dataset.s; st = book[sec]; save(); draw(); });
document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => go(b.dataset.t));
document.querySelectorAll('#flt button').forEach(b => b.onclick = () => { filter = b.dataset.k; document.querySelectorAll('#flt button').forEach(x => x.setAttribute('aria-pressed', x === b)); market(); });
document.querySelectorAll('#span button').forEach(b => b.onclick = () => { span = +b.dataset.n; results(); });
$('q').oninput = market; $('dlg').onclick = e => { if (e.target === $('dlg')) close(); };
$('reset').onclick = () => {
  const a = el('form'); a.append(head('ابدأ من جديد', 'تُحذف محفظتك وسجل صفقاتك من هذا الجهاز نهائيًا.')); const [w, i] = field('الرصيد الوهمي بالريال', 'cap', book.close.start); const b = el('button', 'b sell', 'احذف وابدأ'); b.style.width = '100%'; a.append(w, b); a.noValidate = true;
  a.onsubmit = e => { e.preventDefault(); const v = parseFloat(i.value); if (!(v >= 100)) return; for (const k in SEC) book[k] = Desk.fresh(v, now()); st = book[sec]; save(); close(); go('port'); load(); }; show(a);
};
// كشف نصي مقروء لصفقات القسمين الوهمية فقط. لا يُرسل شيء من الصفحة: المستخدم ينسخه ويلصقه بنفسه
function report() {
  const n = (x, d = 2) => x == null ? '-' : x.toFixed(d), p = x => x == null ? '-' : (x * 100).toFixed(2) + '%', at = t => t.slice(0, 16).replace('T', ' ');
  const who = x => x.src === 'chat' ? 'من المحادثة' : x.src && x.src !== 'me' ? 'نصيحة المستشار' : 'اختياري', L = ['صفقاتي الوهمية · أسعار ' + (px.asof || '-')];
  for (const k in SEC) {
    const s = book[k], eq = equity(s);
    L.push('', '== ' + SEC[k].n + ' ==', 'القيمة ' + n(eq) + ' من ' + n(s.start, 0) + ' (' + p(eq / s.start - 1) + ')، النقد ' + n(s.cash));
    for (const [c, x] of Object.entries(s.pos)) { const l = Desk.levels(x); L.push(['مفتوحة', c, name(c), x.q + ' سهم', 'شراء ' + n(x.avg) + ' ' + at(x.t), 'الآن ' + n(quote(c).p), 'وقف ' + n(l.stop), 'هدف ' + n(l.target), 'صبر ' + x.held + '/' + (x.hold ?? '-'), WAY[x.tr ? 'trail' : 'fixed'], who(x)].join(' | ')); }
    for (const o of s.ord) L.push(['معلق', o.side === 'buy' ? 'شراء' : 'بيع', o.code, name(o.code), o.q + ' سهم', o.limit ? 'بسعر ' + n(o.limit) : 'بسعر السوق', 'أُرسل ' + at(o.at)].join(' | '));
    for (const x of s.hist.slice(-40)) L.push(['منتهية', x.code, name(x.code), x.q + ' سهم', 'شراء ' + n(x.buy) + ' ' + at(x.from), 'بيع ' + n(x.sell) + ' ' + at(x.to), x.why, 'صافي ' + n(x.pnl) + ' (' + p(x.ret) + ')', WAY[x.tr ? 'trail' : 'fixed'], who(x)].join(' | '));
    if (!s.hist.length && !s.ord.length && !Object.keys(s.pos).length) L.push('لا توجد صفقات.');
  }
  return L.join('\n');
}
$('send').onclick = async () => { try { await navigator.clipboard.writeText(report()); toast('نُسخت صفقاتك. الصقها الآن في محادثتك مع كلود.'); } catch (e) { toast('المتصفح منع النسخ.'); } };
// الإرسال التلقائي: يكتب صفقات القسمين الوهمية في مستودع خاص بمفتاح يلصقه المستخدم مرة واحدة.
// المفتاح محصور في ذلك المستودع ومحفوظ في هذا المتصفح فقط، ولا يوضع في الكود أبدًا
const REPO = 'https://api.github.com/repos/abohasan66/my-paper-trades', KEY = 'paper_desk_sync';
const KEYPAGE = 'https://github.com/settings/personal-access-tokens/new?name=my-paper-trades&description=Paper+trades+only&expires_in=366&contents=write';
let link = null, busy = false, retry = 0; try { link = JSON.parse(get(KEY)); } catch (e) { }
const keep = () => { try { link ? localStorage.setItem(KEY, JSON.stringify(link)) : localStorage.removeItem(KEY); } catch (e) { saved = false; } };
const api = async (path, key, o = {}) => { const c = new AbortController(), k = setTimeout(() => c.abort(), 15000); try { return await fetch(REPO + path, { ...o, cache: 'no-store', signal: c.signal, headers: { Authorization: 'Bearer ' + key, ...(o.body ? { 'Content-Type': 'application/json' } : {}) } }); } finally { clearTimeout(k); } };
const b64 = x => { let s = ''; for (const b of new TextEncoder().encode(x)) s += String.fromCharCode(b); return btoa(s); };
// يتغير عند أمر أو صفقة أو تعديل وقف، لا مع كل حركة سعر
const mark = () => JSON.stringify(Object.values(book).map(s => [s.start, s.created, Math.round(s.cash), s.ord, s.hist.length, Object.entries(s.pos).map(([c, p]) => [c, p.q, p.avg, p.sl, p.tp, p.hold, p.tr])])) + way + JSON.stringify(autoSet());
async function sync(force) {
  if (!link || busy || (!force && (link.bad || link.mark === mark() || Date.now() < retry))) return;
  busy = true; const m = mark(), mine = link; let fail = '';
  try {
    const g = await api('/contents/trades.json', mine.key); let sha;
    if (g.ok) sha = (await g.json()).sha; else if (g.status !== 404) throw g.status;
    const w = await api('/contents/trades.json', mine.key, { method: 'PUT', body: JSON.stringify({ message: 'صفقات ' + now(), sha, content: b64(JSON.stringify({ v: 1, at: now(), asof: px.asof, way, auto: { on: autoOn(), since: (autoSet() || {}).since || '' }, book, report: report() }, null, 1)) }) });
    if (!w.ok) throw w.status;
    mine.mark = m; mine.at = now(); mine.bad = false; retry = 0;
  } catch (e) { fail = e; retry = Date.now() + 3e5; if (e === 401 || e === 403 || e === 404) mine.bad = true; }
  busy = false; if (link === mine) { keep(); linkView(fail); } return !fail;
}
function linkView(fail) {
  $('syncsay').textContent = !link ? 'اربط المنصة مرة واحدة، فتصل صفقاتك الوهمية إلى كلود تلقائيًا كلما فتحتها.' : link.bad ? 'توقف الإرسال: المفتاح انتهى أو أُلغي. افصل ثم اربط بمفتاح جديد.' : fail ? 'لم يصل آخر إرسال. ستحاول المنصة مرة أخرى بعد دقائق.' : 'مربوطة. آخر إرسال ' + (link.at ? short(link.at) : 'لم يتم بعد') + '.';
  $('link').textContent = link ? 'افصل الإرسال التلقائي' : 'اربط الإرسال التلقائي'; $('link').className = link ? 'b' : 'b main';
}
$('link').onclick = () => {
  const a = el('form');
  if (link) {
    a.append(head('افصل الإرسال التلقائي', 'يُحذف المفتاح من هذا الجوال ويتوقف الإرسال. محفظتك لا تتغير.')); const b = el('button', 'b sell', 'افصل'); b.style.width = '100%'; a.append(b);
    a.onsubmit = e => { e.preventDefault(); link = null; keep(); linkView(); close(); }; return show(a);
  }
  a.append(head('اربط الإرسال التلقائي', 'المفتاح يفتح مكان الصفقات الوهمية فقط، ويُحفظ في هذا الجوال.'));
  const go = el('a', 'b', 'افتح صفحة المفتاح'); go.href = KEYPAGE; go.target = '_blank'; go.rel = 'noopener'; go.style.cssText = 'display:flex;align-items:center;justify-content:center;text-decoration:none;color:inherit;margin-bottom:16px';
  const l = el('label', '', 'الصق المفتاح هنا'), i = el('input', 'in'), er = el('p', 'err'), b = el('button', 'b main', 'اربط'); l.htmlFor = i.id = 'pat'; i.type = 'password'; i.dir = 'ltr'; i.autocomplete = 'off'; er.setAttribute('role', 'alert'); b.style.width = '100%'; a.append(go, l, i, er, b);
  a.onsubmit = async e => {
    e.preventDefault(); const key = i.value.trim(); er.textContent = '';
    if (!/^github_pat_\w{30,}$/.test(key)) { er.textContent = 'هذا ليس المفتاح المطلوب. يبدأ المفتاح بـ github_pat_'; return; }
    b.disabled = true; b.textContent = 'جارٍ الربط…';
    try {
      const q = await api('', key);
      if (q.status === 401) er.textContent = 'المفتاح غير صحيح. انسخه كاملًا مرة أخرى.';
      else if (q.status === 403 || q.status === 404) er.textContent = 'المفتاح لا يفتح مكان الصفقات. اختر my-paper-trades عند إنشائه.';
      else if (!q.ok) throw 0;
      else if (!(await q.json()).private) er.textContent = 'توقف الربط لأن مكان الصفقات ليس خاصًا. أخبر كلود.';
      else { link = { key, mark: '', at: null, bad: false }; if (await sync(true)) { close(); toast('تم الربط ووصلت صفقاتك.'); return; } const bad = link.bad; link = null; keep(); linkView(); er.textContent = bad ? 'المفتاح لا يسمح بالحفظ. اجعل صلاحية Contents على Read and write.' : 'تعذر الاتصال. حاول مرة أخرى.'; }
    } catch (_) { er.textContent = 'تعذر الاتصال. حاول مرة أخرى.'; }
    b.disabled = false; b.textContent = 'اربط';
  }; show(a);
};
linkView();
$('copy').onclick = async () => { try { await navigator.clipboard.writeText('desk2:' + btoa(unescape(encodeURIComponent(JSON.stringify(book))))); toast('نُسخت المحفظة. الصقها في الملاحظات لتستعيدها لاحقًا.'); } catch (e) { toast('المتصفح منع النسخ.'); } };
$('paste').onclick = () => {
  const a = el('form'); a.append(head('استعد نسخة', 'الصق النص الذي نسخته. يحل محل محفظتك في هذا الجهاز.')); const i = el('textarea', 'in'); i.rows = 4; i.setAttribute('aria-label', 'نص النسخة'); const er = el('p', 'err'), b = el('button', 'b main', 'استعد'); b.style.width = '100%'; a.append(i, er, b);
  a.onsubmit = e => { e.preventDefault(); try { const v = i.value.trim(), y = JSON.parse(decodeURIComponent(escape(atob(v.replace(/^desk[12]:/, ''))))), two = v.startsWith('desk2:') ? y : { [sec]: y }; for (const k in two) { const x = two[k]; if (!SEC[k] || x.v !== 1 || !(x.cash >= 0) || !x.pos || !Array.isArray(x.ord) || !Array.isArray(x.hist) || !Array.isArray(x.eq)) throw 0; } Object.values(two).forEach(Desk.week); Object.assign(book, two); st = book[sec]; save(); close(); go('port'); load(); } catch (_) { er.textContent = 'النص غير صالح.'; } }; show(a);
};
save(); draw(); load();
document.querySelectorAll('#exit button').forEach(b => b.onclick = () => { setWay(b.dataset.x); draw(); });
$('siggo').onclick = () => { sec = 'live'; st = book[sec]; save(); go('advice'); };
// اختصار الشاشة الرئيسية قد يُبقي صفحة قديمة مفتوحة، فنبدلها إذا نُشرت نسخة أحدث. المحفظة محفوظة ولا تتأثر
const ver = document.querySelector('meta[name=ver]').content; let seen = Date.now();
async function renew() {
  if (Date.now() - seen < 3e5 || $('dlg').open) return; seen = Date.now();
  try {
    const v = ((await (await fetch('trade.html', { cache: 'no-store' })).text()).match(/<meta name="ver" content="(\w+)"/) || [])[1];
    if (v && v !== ver && !$('dlg').open && +(sessionStorage.getItem('paper_desk_renew') || 0) < Date.now() - 6e5) { sessionStorage.setItem('paper_desk_renew', Date.now()); location.replace('trade.html?v=' + v); }
  } catch (e) { }
}
setInterval(() => { if (!document.hidden) { load(); renew(); } }, 60000);
// صفحة أخرى مفتوحة في المتصفح نفسه غيّرت المحفظة: نأخذ نسختها حتى لا نمسح أمرها
addEventListener('storage', e => { for (const k in SEC) if (e.key === SEC[k].key && e.newValue) { try { const s = JSON.parse(e.newValue); if (s.v === 1) { book[k] = s; st = book[sec]; draw(); } } catch (x) { } } });
setInterval(() => { if (!document.hidden && px.asof) sync(); }, 2000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) { load(); renew(); } });
}
