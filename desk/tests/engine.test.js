const t = require('node:test'), a = require('node:assert'), D = require('../web/engine.js');
const near = (x, y, e = 1e-6) => a.ok(Math.abs(x - y) < e, x + ' ≠ ' + y);
const day = (d, bars, final = true) => ({ day: d, final, s: { X: bars } });
const buy = (o = {}) => ({ code: 'X', side: 'buy', q: 100, ref: 10, sl: .03, tp: .03, hold: 2, ...o });
const at = (s, o, now) => a.equal(D.place(s, o, now), null);

t('أمر السوق ينفذ على أول شمعة تبدأ بعد الأمر، لا على السعر المعروض', () => {
  const s = D.fresh(5000, ''); at(s, buy(), '2026-12-27T10:32:05');
  D.run(s, [day('2026-12-27', [[6, 9, 9, 9, 9], [7, 10.1, 10.1, 10.1, 10.1], [8, 10.1, 10.1, 10.1, 10.1]], false)]);
  near(s.pos.X.avg, 10.1); near(s.cash, 5000 - 1010 * (1 + D.FEE)); a.equal(s.ord.length, 0);
});
t('آخر شمعة أثناء الجلسة لا تُحسب حتى تكتمل، ولا تُحسب شمعة مرتين', () => {
  const s = D.fresh(5000, ''); at(s, buy(), '2026-12-27T09:00:00');
  D.run(s, [day('2026-12-27', [[0, 10, 10, 10, 10]], false)]); a.equal(s.ord.length, 1);
  const d = day('2026-12-27', [[0, 10, 10, 10, 10], [1, 10, 10, 10, 10], [2, 9, 9, 9, 9]], false);
  D.run(s, [d]); D.run(s, [d]); a.equal(s.pos.X.q, 100); a.equal(s.hist.length, 0);
  d.final = true; D.run(s, [d]); D.run(s, [d]); a.equal(s.hist.length, 1); a.equal(s.eq.length, 1);
});
t('الوقف والهدف، والفجوة تُنفذ بسعر الافتتاح', () => {
  for (const [b, px, why] of [[[1, 10, 10.1, 9.6, 9.8], 9.7, 'وقف الخسارة'], [[1, 10, 10.4, 9.9, 10], 10.3, 'جني الربح'],
    [[1, 9.5, 9.6, 9.4, 9.5], 9.5, 'وقف الخسارة'], [[1, 10, 10.5, 9.5, 10], 9.7, 'وقف الخسارة']]) {
    const s = D.fresh(5000, ''); at(s, buy(), '2026-12-27T09:00:00');
    D.run(s, [day('2026-12-27', [[0, 10, 10, 10, 10], b])]);
    near(s.hist[0].sell, px); a.equal(s.hist[0].why, why); near(s.cash, 5000 + s.hist[0].pnl);
  }
});
t('البيع عند إغلاق ثاني يوم بعد الشراء', () => {
  const s = D.fresh(5000, ''); at(s, buy(), '2026-12-27T09:00:00');
  const f = [[0, 10, 10, 10, 10], [62, 10.1, 10.1, 10.1, 10.1]];
  D.run(s, [day('2026-12-27', f), day('2026-12-28', f)]); a.equal(s.pos.X.held, 1);
  D.run(s, [day('2026-12-29', f)]); a.equal(s.hist[0].why, 'انتهت المدة'); near(s.hist[0].sell, 10.1); a.equal(s.hist[0].held, 2);
});
t('الشراء المحدد لا ينفذ فوق سعره، وينتهي بنهاية الجلسة', () => {
  const s = D.fresh(5000, ''); at(s, buy({ limit: 9.8 }), '2026-12-27T09:00:00');
  D.run(s, [day('2026-12-27', [[0, 10, 10, 9.9, 10]])]); a.equal(s.ord.length, 0); a.deepEqual(s.pos, {});
  at(s, buy({ limit: 9.8 }), '2026-12-27T16:00:00'); D.run(s, [day('2026-12-28', [[0, 10, 10, 9.75, 9.9]])]); near(s.pos.X.avg, 9.8);
});
t('لا شراء فوق الرصيد ولا بيع أكثر من المملوك، والحجز يحسب الأوامر المعلقة', () => {
  const s = D.fresh(5000, ''); at(s, buy({ q: 400 }), '2026-12-27T09:00:00');
  a.ok(D.place(s, buy(), 'x')); a.ok(D.place(s, buy({ side: 'sell' }), 'x')); a.ok(D.place(s, buy({ q: 1.5 }), 'x'));
  D.run(s, [day('2026-12-27', [[0, 13, 13, 13, 13]])]); a.ok(s.cash >= 0); a.equal(s.pos.X.q, Math.floor(5000 / (13 * (1 + D.FEE))));
});
t('توصية الإغلاق تُلغى خارج نطاق السعر وتنفذ داخله، والبيع في اليوم نفسه', () => {
  for (const [px, n] of [[10.05, 1], [10.2, 0], [9.6, 0]]) {
    const s = D.fresh(5000, ''); at(s, buy({ min: 9.7, max: 10.1, hold: 0 }), '2026-12-27T15:15:00');
    D.run(s, [day('2026-12-27', [[0, 10, 10, 10, 10], [62, 10, 10, 10, 10]])]); a.equal(s.ord.length, 1);
    D.run(s, [day('2026-12-28', [[0, px, px, px, px]])]);
    a.equal(s.hist.length, n); a.equal(s.ord.length, 0); if (n) a.equal(s.hist[0].why, 'انتهت المدة'); else { a.equal(s.cash, 5000); a.equal(s.note.length, 1); }
  }
});
t('الوقف المتحرك: يبدأ -3%، ثم يرتفع 1% مع كل 1% بعد ربح 3%، ولا ينزل', () => {
  const run = bars => { const s = D.fresh(5000, ''); at(s, buy({ tp: null, tr: true }), '2026-12-27T09:00:00'); D.run(s, [day('2026-12-27', bars)]); return s; };
  // وصل 5% ثم رجع إلى 4%
  let s = run([[0, 10, 10.1, 10, 10.1], [1, 10.1, 10.3, 10.1, 10.3], [2, 10.3, 10.5, 10.3, 10.45], [3, 10.45, 10.46, 10.35, 10.36]]);
  a.equal(s.hist[0].sell, 10.4); a.equal(s.hist[0].why, 'الوقف المتحرك'); a.equal(s.hist[0].tr, true);
  // لا يبيع عند 3% ولا ينزل الوقف
  s = run([[0, 10, 10.32, 10, 10.3], [1, 10.3, 10.31, 10.25, 10.26]]); a.equal(s.hist.length, 0); a.equal(D.levels(s.pos['X']).stop, 10.2); a.equal(D.locked(s.pos['X']), 2); a.equal(D.levels(s.pos['X']).target, null);
  s = run([[0, 10, 10.1, 9.6, 9.65]]); a.equal(s.hist[0].sell, 9.7); a.equal(s.hist[0].why, 'وقف الخسارة');
  s = run([[0, 10, 10.35, 10, 10.33], [1, 10.1, 10.1, 10, 10]]); a.equal(s.hist[0].sell, 10.1);      // فجوة تحت الوقف: سعر الافتتاح
  s = run([[0, 10, 10.6, 10, 10.1]]); a.equal(s.hist[0].sell, 10.5);                                  // أغلقت الشمعة تحت الوقف الجديد
});
t('بيع يدوي جزئي ثم كامل', () => {
  const s = D.fresh(5000, ''); at(s, buy({ hold: null }), '2026-12-27T09:00:00');
  D.run(s, [day('2026-12-27', [[0, 10, 10, 10, 10]])]);
  at(s, { code: 'X', side: 'sell', q: 40, ref: 10 }, '2026-12-27T20:00:00'); a.ok(D.place(s, { code: 'X', side: 'sell', q: 70, ref: 10 }, 'x'));
  D.run(s, [day('2026-12-28', [[0, 10.1, 10.1, 10.1, 10.1]])]); a.equal(s.pos.X.q, 60);
  at(s, { code: 'X', side: 'sell', q: 60, limit: 10.2, ref: 10 }, '2026-12-28T20:00:00');
  D.run(s, [day('2026-12-29', [[0, 10.1, 10.25, 10.1, 10.1]])]); a.deepEqual(s.pos, {}); near(s.cash - 5000, D.score(s.hist).pnl); a.equal(s.hist.length, 2);
});
t('منحة سهم مقابل سهم لا تُحسب خسارة', () => {
  const s = D.fresh(5000, ''); at(s, buy({ hold: null }), '2026-12-27T09:00:00');
  D.run(s, [day('2026-12-27', [[0, 10, 10, 10, 10]]), day('2026-12-28', [[0, 5, 5, 5, 5]])]);
  a.equal(s.pos.X.q, 200); a.equal(s.hist.length, 0); near(D.equity(s), 5000 - 1000 * D.FEE);
});

t('فحص السعر: أسيج 29 ديسمبر، والقمة قبل الإشارة لا تُحسب', () => {
  const g = { ref: 6.47, before: 6.61, after: 0, low: Infinity }, ok = (...x) => D.check(...x).ok;
  a.equal(ok(g, 6.44, 6.65), false);                    // وصل 6.65 بعد الإشارة ثم رجع
  a.equal(ok(g, 6.47, 6.61), true);                     // أعلى سعر اليوم سبق الإشارة
  a.equal(ok(g, 6.53, 6.61), true); a.equal(ok(g, 6.55, 6.61), false); a.equal(ok(g, 6.40, 6.61), false);
  a.equal(ok({ ...g, low: 6.27 }, 6.47, 6.61), false);  // لمس حد الخسارة ثم عاد
  for (const x of [[6.5, 6.4], [6.47, 6.5], [64.7, 65], [NaN, 6.6], [6.4, 0]]) a.equal(ok(g, ...x), null);
});

t('أوامر المحادثة: مرة واحدة، وبعد وقتها، ولا تمس الصفقات الأخرى', () => {
  const s = D.fresh(100000, '2026-12-27T08:00:00'), X = () => true, o = { id: 'a1', sec: 'live', side: 'buy', code: 'X', pct: .1, ref: 10, at: '2026-12-27T10:12:00' };
  s.pos.Y = { q: 5, avg: 20, sl: .03, tp: .03, hold: 2, held: 0, day: '2026-12-27', last: 20 }; const y = JSON.stringify(s.pos.Y);
  a.equal(D.inbox(s, 'close', [o], 'fixed', X), 0);
  a.equal(D.inbox(s, 'live', [o], 'trail', X), 1); a.equal(D.inbox(s, 'live', [o], 'trail', X), 0);
  a.equal(s.ord.length, 1); a.equal(s.ord[0].tr, true); a.equal(s.ord[0].q, Math.floor(10010 / (10 * (1 + D.FEE))));
  D.run(s, [day('2026-12-27', [[2, 9, 9, 9, 9], [3, 10.1, 10.1, 10.1, 10.1], [4, 10.1, 10.1, 10.1, 10.1]], false)]);
  near(s.pos.X.avg, 10.1); a.equal(s.pos.X.src, 'chat'); a.equal(JSON.stringify(s.pos.Y), y);
  const z = D.fresh(100000, '2026-12-28T08:00:00'); a.equal(D.inbox(z, 'live', [o], 'fixed', X), 0);   // محفظة بدأت من جديد
});
t('أوامر المحادثة: شراء ثم بيع والمنصة مغلقة', () => {
  const s = D.fresh(100000, '2026-12-27T08:00:00'), b = { sec: 'live', code: 'X', ref: 10 };
  D.inbox(s, 'live', [{ ...b, id: '2', side: 'sell', at: '2026-12-27T10:21:00' }, { ...b, id: '1', side: 'buy', pct: .1, at: '2026-12-27T10:01:00' }], 'fixed', () => true);
  D.run(s, [day('2026-12-27', [[0, 10, 10, 10, 10], [1, 10, 10, 10, 10], [4, 10, 10, 10, 10], [5, 10.2, 10.2, 10.2, 10.2], [6, 10, 10, 10, 10]])]);
  a.equal(s.hist.length, 1); near(s.hist[0].sell, 10.2); a.equal(s.ord.length, 0);
  D.inbox(s, 'live', [{ ...b, id: '3', side: 'sell', at: '2026-12-27T14:00:00' }, { ...b, id: '4', code: 'Q', side: 'buy', at: '2026-12-27T14:00:00' }], 'fixed', c => c === 'X'); a.equal(s.ord.length, 0); a.equal(s.note.length, 2);
});

t('أمر ضاع قبل وصوله: يُحسب من وقته كأنه وصل، سواء كانت الصفقة مفتوحة أو انتهت', () => {
  const X = () => true, x = { id: 'b', sec: 'back-close', side: 'buy', code: 'X', pct: .1, ref: 10, at: '2026-12-27T09:55:00', min: 9.7, max: 10.1 };
  const all = [[0, 10.05, 10.1, 10, 10], [1, 10, 10.1, 9.9, 9.9], [2, 9.9, 9.9, 9.7, 9.7], [3, 9.8, 9.8, 9.8, 9.8], [4, 9.8, 9.8, 9.8, 9.8]], strip = s => JSON.stringify([s.pos, s.hist, s.ord, Math.round(s.cash * 100)]);
  for (const n of [2, 3, 5]) {
    const now = day('2026-12-27', all.slice(0, n), false), end = day('2026-12-27', all), s = D.fresh(100000, '2026-12-26T08:00:00'), w = D.fresh(100000, '2026-12-26T08:00:00');
    D.run(s, [now]); a.equal(D.inbox(s, 'close', [x], 'fixed', X, [now]), 1); a.equal(D.inbox(s, 'close', [x], 'fixed', X, [now]), 0); D.run(s, [end]);
    D.inbox(w, 'close', [{ ...x, sec: 'close' }], 'fixed', X); D.run(w, [end]); a.equal(strip(s), strip(w)); a.equal(s.hist.length, 1);
  }
  const s = D.fresh(100000, '2026-12-26T08:00:00'); a.equal(D.inbox(s, 'live', [x], 'fixed', X), 0);
});

t('توصيات المستشار من الرصيد: مرة واحدة، 10% من المجموع، والإلغاء يبقى إلغاءً، والفتح المتأخر يعطي النتيجة نفسها', () => {
  const X = () => true, rows = [{ kind: 'next', day: '2026-12-30', code: 'O', ref: 10 }, { kind: 'next', day: '2026-12-31', code: 'X', ref: 10 }, { kind: 'live', day: '2027-01-03', code: 'Y', time: '11:15', ref: 20 }];
  const L = D.autoOrders(rows, { day: '2027-01-03', code: 'Z', time: '11:20', ref: 5 }, -.03, .01); a.deepEqual(L.map(x => x.code), ['X', 'Y']);
  const fr = day('2026-12-31', [[0, 10, 10, 10, 10]]), su = { day: '2027-01-03', final: true, s: { X: [[0, 10, 10, 10, 10], [5, 10, 10.4, 10, 10.4]], Y: [[15, 20, 20, 20, 20], [16, 19, 19, 19, 19]] } };
  const mk = () => ({ close: D.fresh(100000, '2026-12-25T00:00:00'), live: { ...D.fresh(100000, '2026-12-25T00:00:00'), cash: 90000 } }), go = (b, l, ds) => { const n = D.auto(b, l, 'fixed', X, ds); for (const s of Object.values(b)) D.run(s, ds); return n; };
  const b = mk(); a.equal(go(b, L.slice(0, 1), [fr]), 1); a.equal(b.close.ord[0].q, Math.floor(9000 / (10 * (1 + D.FEE)))); a.equal(b.close.ord[0].src, 'auto'); a.equal(b.close.ord[0].max, 10.1);
  const c = JSON.parse(JSON.stringify(b)); go(b, L, [fr, su]); a.equal(go(b, L, [fr, su]), 0); a.equal(b.close.hist[0].why, 'جني الربح'); a.equal(b.live.hist[0].why, 'وقف الخسارة');
  D.cancel(c.close, c.close.ord[0].id); go(c, L.slice(0, 1), [fr, su]); a.equal(c.close.hist.length, 0); a.deepEqual(c.close.pos, {});
  const d = mk(); for (const s of Object.values(d)) D.run(s, [fr, su]); go(d, L, [fr, su]);          // فتح المنصة بعد إغلاق الأحد
  a.deepEqual(d.close.hist.map(x => [x.code, x.buy, x.sell]), b.close.hist.map(x => [x.code, x.buy, x.sell])); a.equal(d.live.hist.length, 1);
  a.match(D.reason(b.close.hist[0], [['2026-12-31', 100], ['2027-01-03', 99]]), /هدف الربح.*نزل 1%، فالصعود من السهم نفسه/);
  a.match(D.reason(b.live.hist[0], []), /تجاوز الوقف/);
});

t('المدة أسبوع: اليومان القديمان يصيران خمس جلسات مرة واحدة', () => {
  const s = D.fresh(5000, ''); delete s.wk;
  s.ord = [{ code: 'X', side: 'buy', hold: 2 }, { code: 'Z', side: 'buy', hold: 0 }, { code: 'W', side: 'sell' }]; s.pos.Y = { hold: 2, held: 1 }; s.pos.V = { hold: null };
  D.week(s); a.deepEqual([s.ord[0].hold, s.ord[1].hold, s.ord[2].hold, s.pos.Y.hold, s.pos.V.hold], [5, 0, undefined, 5, null]);
  s.ord[0].hold = 2; D.week(s); a.equal(s.ord[0].hold, 2);
});

t('إلغاء من المحادثة: لا شراء ولو فُتحت المنصة بعد الافتتاح، ولا يمس ما نُفذ قبله', () => {
  const X = () => true, x = { id: 'c1', sec: 'close', code: 'X', at: '2027-01-01T12:50:00', stop: 'auto-next-2026-12-31' };
  const L = D.autoOrders([{ kind: 'next', day: '2026-12-31', code: 'X', ref: 10 }], null, -.03, .01), su = [day('2027-01-03', [[0, 10, 10, 10, 10], [1, 10, 10, 10, 10]])];
  for (const first of [true, false]) {                       // الأمر وصل إلى جواله قبل الإلغاء، أو لم يصل
    const b = { close: D.fresh(1e5, '2026-12-25T00:00:00'), live: D.fresh(1e5, '2026-12-25T00:00:00') };
    if (first) { D.auto(b, L, 'fixed', X, []); a.equal(b.close.ord.length, 1); }
    a.equal(D.revoke(b.live, 'live', [x], su), 0); a.equal(D.revoke(b.close, 'close', [x], su), 1); a.equal(D.revoke(b.close, 'close', [x], su), 0);
    D.auto(b, L, 'fixed', X, su); for (const s of Object.values(b)) D.run(s, su);
    a.deepEqual([b.close.pos, b.close.ord, b.close.cash], [{}, [], 1e5]);
  }
  const s = D.fresh(1e5, '2026-12-25T00:00:00'); D.place(s, buy({ hold: null }), '2026-12-31T20:30:00'); D.revoke(s, 'close', [{ ...x, at: '2027-01-03T11:00:00' }], su); a.equal(s.ord.length, 1);
});
