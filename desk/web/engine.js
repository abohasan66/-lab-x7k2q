// محرك التداول الوهمي. يعمل في متصفح المستخدم، ويعيد تشغيل شموع 5 دقائق منذ آخر زيارة بالترتيب.
// الأمر ينفذ على أول شمعة تبدأ بعد لحظة إرساله، فلا يستفيد من تأخر الأسعار المعروضة.
(function (root) {
  const FEE = 0.00178, OPEN = 600, CLOSE_BAR = 62, WEEK = 5, r2 = x => Math.round(x * 100) / 100;

  const fresh = (cash, now) => ({ v: 1, start: cash, cash, created: now, cursor: null, seq: 1, pos: {}, ord: [], hist: [], eq: [], note: [], wk: 1 });

  // الوقف المتحرك (p.tr): عند ربح 3% يصير البيع عند ربح 2%، وعند 4% يصير 3%، وهكذا. لا ينزل أبدًا ولا هدف ثابت معه
  const TRAIL_FROM = 3, TRAIL_GAP = 1;
  const locked = p => { const g = p.tr ? Math.floor(((p.hi || p.avg) / p.avg - 1) * 100 + 1e-6) : 0; return g >= TRAIL_FROM ? g - TRAIL_GAP : null; };
  const levels = p => {
    const k = locked(p);
    return { stop: k != null ? r2(p.avg * (1 + k / 100)) : p.sl == null ? null : r2(p.avg * (1 - p.sl)), target: p.tr || p.tp == null ? null : r2(p.avg * (1 + p.tp)) };
  };

  // now: "2026-12-27T10:32:05" بتوقيت الرياض
  const stamp = (day, idx) => { const m = OPEN + idx * 5; return day + 'T' + String(m / 60 | 0).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0') + ':00'; };

  const reserved = s => s.ord.filter(o => o.side === 'buy').reduce((a, o) => a + o.q * (o.limit || o.ref) * (1 + FEE), 0);
  const free = s => Math.max(0, s.cash - reserved(s));
  const selling = (s, c) => s.ord.filter(o => o.side === 'sell' && o.code === c).reduce((a, o) => a + o.q, 0);

  // يرجع نص الخطأ، أو null إذا قُبل الأمر
  function place(s, o, now) {
    if (!(Number.isInteger(o.q) && o.q > 0)) return 'اكتب عدد أسهم صحيحًا.';
    if (o.limit != null && !(o.limit > 0)) return 'اكتب سعرًا صحيحًا.';
    if (o.side === 'buy') {
      if (o.q * (o.limit || o.ref) * (1 + FEE) > free(s) + 0.005) return 'الرصيد المتاح لا يكفي.';
    } else {
      const p = s.pos[o.code];
      if (!p || o.q > p.q - selling(s, o.code)) return 'لا تملك هذا العدد من الأسهم.';
    }
    s.ord.push({ ...o, id: s.seq++, at: now });
    return null;
  }
  const cancel = (s, id) => { s.ord = s.ord.filter(o => o.id !== id); };

  function buy(s, o, px, day, idx) {
    // توصية الإغلاق تُلغى إذا افتتح السهم خارج نطاقها
    if ((o.min && px < o.min) || (o.max && px > o.max)) { s.note.push({ t: stamp(day, idx), code: o.code, m: 'أُلغي الشراء: افتتح عند ' + px.toFixed(2) + '، خارج نطاق التوصية.' }); return; }
    let q = o.q;
    if (q * px * (1 + FEE) > s.cash) q = Math.floor(s.cash / (px * (1 + FEE)));
    if (q < 1) { s.note.push({ t: stamp(day, idx), code: o.code, m: 'لم ينفذ الشراء: السعر أعلى من رصيدك.' }); return; }
    if (q < o.q) s.note.push({ t: stamp(day, idx), code: o.code, m: 'نُفذ ' + q + ' من ' + o.q + ' سهم لأن السعر ارتفع عن رصيدك.' });
    s.cash -= q * px * (1 + FEE);
    const p = s.pos[o.code];
    if (p) { p.avg = (p.avg * p.q + px * q) / (p.q + q); p.q += q; p.sl = o.sl; p.tp = o.tp; p.hold = o.hold; p.tr = o.tr; p.hi = px; p.src = p.src || o.src; }
    else s.pos[o.code] = { q, avg: px, sl: o.sl, tp: o.tp, hold: o.hold, held: 0, day, t: stamp(day, idx), last: px, src: o.src, tr: o.tr, hi: px };
  }

  function sell(s, code, q, px, why, day, idx) {
    const p = s.pos[code]; q = Math.min(q, p.q);
    s.cash += q * px * (1 - FEE);
    const cost = q * p.avg * (1 + FEE), pnl = q * px * (1 - FEE) - cost;
    s.hist.push({ code, q, buy: p.avg, sell: px, from: p.t, to: stamp(day, idx), held: p.held, why, pnl, ret: pnl / cost, src: p.src, tr: !!p.tr });
    p.q -= q;
    if (p.q <= 0) { delete s.pos[code]; s.ord = s.ord.filter(o => !(o.side === 'sell' && o.code === code)); }
  }

  // الوقف أولًا ثم الهدف. القمة ترفع الوقف المتحرك بعد انتهاء شمعتها، إلا إذا أغلقت الشمعة تحته فقد مرّ السعر به
  function exits(s, code, b, day) {
    const p = s.pos[code], [idx, o, h, l, c] = b, v = levels(p), why = () => locked(p) != null ? 'الوقف المتحرك' : 'وقف الخسارة';
    if (v.stop != null && l <= v.stop) return sell(s, code, p.q, Math.min(o, v.stop), why(), day, idx);
    if (v.target != null && h >= v.target) return sell(s, code, p.q, Math.max(o, v.target), 'جني الربح', day, idx);
    if (!p.tr) return;
    p.hi = Math.max(p.hi || p.avg, h);
    const n = levels(p).stop;
    if (locked(p) != null && c <= n) sell(s, code, p.q, n, why(), day, idx);
  }

  function bar(s, code, b, day) {
    const [idx, o, h, l, c] = b, at = stamp(day, idx);
    let p = s.pos[code];
    // حد التذبذب اليومي 10%: قفزة أكبر تعني منحة أو تجزئة، فنعدّل العدد والسعر معًا
    if (p && Math.abs(o / p.last - 1) > 0.15) { const k = o / p.last; p.avg *= k; if (p.hi) p.hi *= k; p.q = Math.round(p.q / k); p.last = o; s.note.push({ t: at, code, m: 'عُدّل عدد الأسهم والسعر بسبب إجراء من الشركة.' }); }
    const mine = s.ord.filter(x => x.code === code && x.at <= at), done = [], full = x => { done.push(x.id); s.ord = s.ord.filter(y => y.id !== x.id); };
    for (const x of mine) if (x.side === 'sell' && x.limit == null && s.pos[code]) { full(x); sell(s, code, x.q, o, 'بيع يدوي', day, idx); }
    if (s.pos[code]) exits(s, code, b, day);
    for (const x of mine) if (x.side === 'sell' && x.limit != null && s.pos[code] && !done.includes(x.id) && h >= x.limit) { full(x); sell(s, code, x.q, Math.max(o, x.limit), 'بيع بسعر محدد', day, idx); }
    for (const x of mine) if (x.side === 'buy') {
      if (x.limit == null) {
        full(x); buy(s, x, o, day, idx);
        // الشراء عند بداية الشمعة، فقد يلمس السعر الوقف أو الهدف داخلها
        if (s.pos[code]) exits(s, code, b, day);
      } else if (l <= x.limit) { full(x); buy(s, x, Math.min(o, x.limit), day, idx); }
    }
    if (s.pos[code]) s.pos[code].last = c;
  }

  // فحص السعر المباشر قبل دخول إشارة لحظية (اختباره في desk/backtest/price_check.py).
  // g: ref سعر الإشارة، before أعلى سعر قبلها، after وlow أعلى وأدنى سعر بعدها في أسعارنا المتأخرة
  function check(g, now, high) {
    const p = x => x.toFixed(2), known = Math.max(g.before, g.after), bad = m => ({ ok: null, m }), no = m => ({ ok: false, m });
    if (!(now > 0 && high > 0)) return bad('اكتب السعر الآن وأعلى سعر اليوم.');
    if (Math.abs(now / g.ref - 1) > .1) return bad('السعر بعيد جدًا عن سعر الإشارة ' + p(g.ref) + '. تأكد من الرقم ومن اسم السهم.');
    if (high < now) return bad('أعلى سعر اليوم لا يكون أقل من السعر الآن.');
    if (high < known * .999) return bad('أعلى سعر وصلنا اليوم هو ' + p(known) + '، فراجع رقم أعلى سعر.');
    const peak = Math.max(g.after, high > g.before * 1.0005 ? high : 0);     // القمة التي سبقت الإشارة لا تُحسب
    if (peak >= g.ref * 1.02) return no('وصل السهم إلى ' + p(peak) + ' بعد الإشارة، فأخذ أغلب حركته قبلك.');
    if (now <= g.ref * .97 || g.low <= g.ref * .97) return no('نزل السهم 3% عن سعر الإشارة، أي وصل حد الخسارة.');
    if (now > g.ref * 1.01 + 1e-9) return no('ارتفع السعر أكثر من 1% فوق سعر الإشارة ' + p(g.ref) + '.');
    if (now < g.ref * .99 - 1e-9) return no('نزل السعر أكثر من 1% تحت سعر الإشارة ' + p(g.ref) + '، فضعفت الإشارة.');
    return { ok: true, m: 'السعر قريب من سعر الإشارة ' + p(g.ref) + '، ولم يأخذ السهم حركته بعد.' };
  }

  const equity = s => s.cash + Object.values(s.pos).reduce((a, p) => a + p.q * p.last, 0);

  // days: [{day, final, s:{code:[[idx,o,h,l,c,v],...]}}] من الأقدم إلى الأحدث
  function run(s, days) {
    for (const d of days) {
      const from = s.cursor && s.cursor.day === d.day ? s.cursor.idx + 1 : 0;
      if (s.cursor && (d.day < s.cursor.day || (d.day === s.cursor.day && s.cursor.closed))) continue;
      const by = {};
      let end = -1;
      for (const c in d.s) for (const b of d.s[c]) if (b[0] > end) end = b[0];
      if (!d.final) end -= 1;                       // آخر شمعة أثناء الجلسة قد لا تكون مكتملة
      const watch = new Set([...Object.keys(s.pos), ...s.ord.map(o => o.code)]);
      for (const c of watch) for (const b of d.s[c] || []) if (b[0] >= from && b[0] <= end) (by[b[0]] = by[b[0]] || []).push([c, b]);
      for (const i of Object.keys(by).map(Number).sort((a, b) => a - b)) for (const [c, b] of by[i]) bar(s, c, b, d.day);
      if (end >= from || d.final) s.cursor = { day: d.day, idx: Math.max(end, from - 1), closed: !!d.final };
      if (d.final) {
        for (const c of Object.keys(s.pos)) {
          const p = s.pos[c];
          if (p.day < d.day) p.held++;
          if (p.hold != null && p.held >= p.hold && d.s[c]) sell(s, c, p.q, p.last, 'انتهت المدة', d.day, CLOSE_BAR);
        }
        // الأمر المحدد صالح لجلسة واحدة
        s.ord = s.ord.filter(o => { const old = o.limit != null && o.at < stamp(d.day, CLOSE_BAR); if (old) s.note.push({ t: stamp(d.day, CLOSE_BAR), code: o.code, m: 'انتهى الأمر المحدد دون تنفيذ.' }); return !old; });
        s.eq.push([d.day, r2(equity(s))]);
      }
    }
    s.note = s.note.slice(-30);
    return s;
  }

  // أوامر وصلت من المحادثة. كل أمر يُنفذ مرة واحدة (s.box)، وبعد وقت كتابته، ولا يغيّر أي صفقة أخرى.
  // way: طريقة البيع المختارة في المنصة. known: هل السهم موجود في المنصة
  // قسم «back-close» أو «back-live»: أمر ضاع قبل أن يصل إلى المحفظة، فنحسبه من وقته الأصلي حتى آخر شمعة حسبتها المحفظة
  function late(s, o, days) {
    const c = s.cursor, t = fresh(s.cash, o.at); t.ord = [o];
    run(t, !c ? [] : days.filter(d => d.day >= o.at.slice(0, 10) && d.day <= c.day).map(d => d.day < c.day || c.closed ? d
      : { day: d.day, final: false, s: { [o.code]: (d.s[o.code] || []).filter(b => b[0] <= c.idx), '': [[c.idx + 1]] } }));
    s.cash += t.cash - t.start; Object.assign(s.pos, t.pos); s.hist.push(...t.hist); s.ord.push(...t.ord); s.note.push(...t.note);
  }
  function inbox(s, sec, list, way, known, days = []) {
    s.box = s.box || []; let n = 0;
    for (const x of [...list].sort((a, b) => a.at < b.at ? -1 : 1)) {
      if ((x.sec !== sec && x.sec !== 'back-' + sec) || s.box.includes(x.id) || !(x.at >= s.created)) continue;
      s.box.push(x.id); n++;
      const say = m => s.note.push({ t: x.at, code: x.code, m });
      if (!known(x.code)) { say('لم يُسجل أمر المحادثة: السهم غير موجود في المنصة.'); continue; }
      const from = x.src === 'auto' ? 'المستشار' : 'المحادثة', base = { code: x.code, side: x.side, ref: x.ref, limit: null, src: x.src || 'chat', sent: x.at };
      if (x.side === 'sell') {
        const wait = s.ord.some(o => o.side === 'buy' && o.code === x.code), p = s.pos[x.code];
        if (!p && !wait) { say('لم يُسجل أمر البيع من المحادثة: لا تملك السهم.'); continue; }
        // قد يصل الشراء والبيع معًا إذا بقيت المنصة مغلقة، فيُباع ما اشتراه الأمر السابق
        s.ord.push({ ...base, q: x.q || (wait ? 1e9 : Math.max(1, p.q - selling(s, x.code))), id: s.seq++, at: x.at }); continue;
      }
      if (s.pos[x.code] || s.ord.some(y => y.code === x.code)) { say('لم يُسجل شراء ' + from + ': لديك هذا السهم أو أمر عليه.'); continue; }   // لا نغيّر وقف صفقة قائمة
      const q = x.q || Math.floor(Math.min(free(s), (s.cash + Object.values(s.pos).reduce((a, p) => a + p.q * p.last, 0)) * (x.pct || .1)) / (x.ref * (1 + FEE)));
      const e = place(s, { ...base, q, sl: .03, tp: way === 'trail' ? null : .03, hold: WEEK, ...(way === 'trail' ? { tr: true } : {}), ...(x.min ? { min: x.min, max: x.max } : {}) }, x.at);
      if (e) say('لم يُسجل أمر ' + from + ': ' + e);
      else if (x.sec !== sec) late(s, s.ord.pop(), days);
    }
    s.box = s.box.slice(-200);
    return n;
  }
  // إلغاء طلبه صاحب المشروع في المحادثة: يزيل شراءً منتظرًا لم يُنفذ قبل وقت الإلغاء
  function revoke(s, sec, list, days = []) {
    s.box = s.box || []; let n = 0;
    for (const x of list) {
      if (x.sec !== sec || s.box.includes(x.id) || !(x.at >= s.created)) continue;
      const filled = o => !o.limit && days.some(d => (d.s[o.code] || []).some(b => stamp(d.day, b[0]) >= o.at && stamp(d.day, b[0]) < x.at));
      const hit = s.ord.filter(o => o.side === 'buy' && o.code === x.code && o.at <= x.at && !filled(o));
      if (x.stop && !s.box.includes(x.stop) && !hit.length) s.box.push(x.stop);      // توصية لم تصل بعد إلى هذا الجهاز
      s.box.push(x.id); n++; s.ord = s.ord.filter(o => !hit.includes(o));
      if (hit.length) s.note.push({ t: x.at, code: x.code, m: 'أُلغي أمر الشراء بطلبك في المحادثة.' });
    }
    return n;
  }
  // بطلب صاحب المشروع (2027-01-01) صارت المدة أسبوع تداول بدل يومين. مرة واحدة لكل محفظة، فلا نغيّر مدة يختارها بعدها
  function week(s) { if (s.wk) return; s.wk = 1; for (const x of [...s.ord, ...Object.values(s.pos)]) if (x.hold === 2) x.hold = WEEK; }
  // توصيات المستشار تُنفذ من رصيد صاحب المشروع نفسه، 10% لكل صفقة. book: { close, live }
  const total = book => book.close.start + Object.values(book).reduce((a, s) => a + equity(s) - s.start, 0);
  const spare = (book, s) => Math.max(0, Math.min(free(s), book.close.start + Object.values(book).reduce((a, x) => a + free(x) - x.start, 0)));
  const AUTO_CLOSE = '2026-12-31', AUTO_LIVE = '2027-01-03';     // أول توصية من كل نوع. ما قبلها لا يُضاف بأثر رجعي
  // rows: سجل التوصيات. now: الإشارة اللحظية التي ظهرت أثناء الجلسة، قبل أن يسجلها تقرير المساء بالرقم نفسه
  function autoOrders(rows, now, low, high) {
    const L = rows.filter(r => r.ref > 0 && r.day >= (r.kind === 'next' ? AUTO_CLOSE : AUTO_LIVE)).map(r => r.kind === 'next'
      ? { id: 'auto-next-' + r.day, sec: 'back-close', code: r.code, at: r.day + 'T20:30:00', ref: r.ref, min: r2(r.ref * (1 + low)), max: r2(r.ref * (1 + high)) }
      : { id: 'auto-live-' + r.day, sec: 'back-live', code: r.code, at: r.day + 'T' + r.time + ':00', ref: r.ref });
    if (now && now.day >= AUTO_LIVE && !L.some(x => x.id === 'auto-live-' + now.day)) L.push({ id: 'auto-live-' + now.day, sec: 'back-live', code: now.code, at: now.day + 'T' + now.time + ':00', ref: now.ref });
    return L.map(x => ({ ...x, side: 'buy', src: 'auto' })).sort((a, b) => a.at < b.at ? -1 : 1);
  }
  const waiting = (book, list) => list.filter(x => { const s = book[x.sec.slice(5)]; return !(s.box || []).includes(x.id) && x.at >= s.created; });
  function auto(book, list, way, known, days) {
    let n = 0;
    for (const x of waiting(book, list)) { const k = x.sec.slice(5), s = book[k]; n += inbox(s, k, [{ ...x, q: Math.max(1, Math.floor(Math.min(total(book) * .1, spare(book, s)) / (x.ref * (1 + FEE)))) }], way, known, days); }
    return n;
  }

  // سبب الربح أو الخسارة مما تقوله الأسعار فقط. tasi: [[اليوم، الإغلاق]]
  function reason(x, tasi) {
    const a = x.from.slice(0, 10), b = x.to.slice(0, 10), m = (Date.parse(x.to) - Date.parse(x.from)) / 6e4, move = (x.sell / x.buy - 1) * 100, p = v => (Math.round(Math.abs(v) * 10) / 10) + '%';
    const t = a !== b ? 'بعد يوم الشراء' : m < 10 ? 'خلال دقائق' : m < 60 ? 'خلال ' + Math.round(m) + ' دقيقة' : m < 90 ? 'خلال نحو ساعة' : m < 150 ? 'خلال نحو ساعتين' : 'خلال نحو ' + Math.round(m / 60) + (m < 630 ? ' ساعات' : ' ساعة');
    const i = tasi.findIndex(d => d[0] === b), g = i > 0 ? (tasi[i][1] / tasi[i - 1][1] - 1) * 100 : null, up = move > 0;
    let s = x.why === 'جني الربح' ? 'صعد السهم ' + p(move) + ' ' + t + '، فوصل إلى هدف الربح.'
      : x.why === 'وقف الخسارة' ? (move < -3.4 ? 'هبط السهم فجأة ' + p(move) + ' وتجاوز الوقف ' + t + '.' : 'نزل السهم ' + p(move) + ' ' + t + '، فباع الوقف لمنع خسارة أكبر.')
      : x.why === 'الوقف المتحرك' ? 'صعد السهم ثم رجع إلى مستوى البيع، فخرجنا ' + (up ? 'بربح ' : 'بخسارة ') + p(move) + '.'
      : x.why === 'انتهت المدة' ? 'لم يصل السهم إلى الهدف ولا الوقف في المدة، فبيع بعد ' + (up ? 'صعود ' : 'نزول ') + p(move) + '.'
      : 'بيع بأمر منك بعد ' + (up ? 'صعود ' : 'نزول ') + p(move) + '.';
    if (up && x.pnl <= 0) s += ' أكلت العمولة هذا الربح الصغير.';
    if (g != null) s += ' السوق ذلك اليوم ' + (Math.abs(g) < .1 ? 'شبه ثابت' : g > 0 ? 'ارتفع ' + p(g) : 'نزل ' + p(g)) + (x.pnl <= 0 && g > -.3 ? '، فالنزول من السهم نفسه.' : x.pnl > 0 && g < .3 ? '، فالصعود من السهم نفسه.' : '.');
    return s;
  }
  // أمر بيع لم يعد له سهم ولا شراء منتظر
  const tidy = s => { s.ord = s.ord.filter(o => o.side !== 'sell' || s.pos[o.code] || s.ord.some(b => b.side === 'buy' && b.code === o.code)); };

  const score = h => ({ n: h.length, win: h.filter(x => x.pnl > 0).length, pnl: h.reduce((a, x) => a + x.pnl, 0), mean: h.length ? h.reduce((a, x) => a + x.ret, 0) / h.length : null });

  const api = { FEE, WEEK, week, fresh, place, cancel, run, equity, levels, locked, free, selling, score, stamp, check, inbox, tidy, total, spare, autoOrders, waiting, auto, reason, revoke };
  if (typeof module !== 'undefined') module.exports = api; else root.Desk = api;
})(this);
