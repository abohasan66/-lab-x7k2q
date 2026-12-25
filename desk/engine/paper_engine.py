"""محرك التداول الورقي: يعالج كل جلسة جديدة مرة واحدة، بلا ذكاء اصطناعي وبلا اتصال بأي وسيط.

    python -m desk.engine.paper_engine

حسابان منفصلان:
  main   الحساب الرئيسي: يتداول الاستراتيجيات الناجحة في reports/winners.csv فقط.
  watch  حساب المراقبة: يجرّب القواعد التي لم تنجح بعد على جلسات جديدة، ونتيجته لا تُحسب للرئيسي.
"""
import csv
import json
import os
from statistics import median

import pandas as pd

from desk import data
from desk.backtest.backtest import REPORTS, TUNED, WINNERS
from desk.engine import core
from desk.risk.risk_wall import load_limits

STATE = os.path.join(REPORTS, "state.json")
TRADES = os.path.join(REPORTS, "paper_trades.csv")
EQUITY = os.path.join(REPORTS, "equity.csv")
RISK_LOG = os.path.join(REPORTS, "risk.log")
ENGINE_LOG = os.path.join(REPORTS, "engine.log")


def append_csv(path, rows, fields, account, since):
    """يضيف الصفوف الجديدة. لو انقطع تشغيل سابق قبل حفظ الحالة تُستبدل صفوفه ولا تتكرر."""
    old = []
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as f:
            old = [r for r in csv.DictReader(f) if not (r["account"] == account and r["date"] > since)]
    with open(path + ".tmp", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(old + rows)
    os.replace(path + ".tmp", path)


def log(path, text):
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"{pd.Timestamp.now(tz='Asia/Riyadh'):%Y-%m-%d %H:%M} | {text}\n")


def winners():
    if not os.path.exists(WINNERS):
        return []
    with open(WINNERS, encoding="utf-8") as f:
        return [r["strategy"] for r in csv.DictReader(f)]


def rescale(state, frames):
    """الأسعار المحفوظة معدّلة، فيتغير تاريخ السهم كله بعد التوزيعات أو المنح.

    نقارن آخر خمسة إغلاقات محفوظة: إذا تغيرت كلها بالنسبة نفسها فهو توزيع ونعدّل المركز.
    أما تصحيح سعر يوم واحد فلا يغيّر الكمية ولا الوقف.
    """
    def factor(code):
        d, refs = frames.get(code), state.get("refs", {}).get(code, {})
        if d is None:
            return 1.0
        ratios = [float(d.Close[pd.Timestamp(day)]) / px for day, px in refs.items() if pd.Timestamp(day) in d.index]
        k = median(ratios) if ratios else 1.0
        return k if abs(k - 1) > 1e-4 else 1.0

    for pos in state["positions"]:
        k = factor(pos["code"])
        if k == 1:
            continue
        for key in ("entry", "stop", "target", "last"):
            pos[key] = pos[key] * k if pos[key] else pos[key]
        pos["qty"] /= k
    for order in state["orders"]:
        k = factor(order["code"])
        order["close"] *= k
        order["atr"] *= k


def save_refs(state, frames):
    codes = {x["code"] for x in state["positions"] + state["orders"]}
    state["refs"] = {c: {str(d.date()): float(v) for d, v in frames[c].Close[:state["last_date"]].tail(5).items()}
                     for c in sorted(codes)}


def check_late_candles(state, frames, name):
    """شمعة وصلت بعد معالجة يومها: إذا لمست الوقف نخرج عند افتتاح الجلسة التالية."""
    for pos in state["positions"]:
        d = frames.get(pos["code"])
        if d is None:
            continue
        late = d[(d.index > pd.Timestamp(pos["last_day"])) & (d.index <= pd.Timestamp(state["last_date"]))]
        if len(late):
            pos["last"], pos["last_day"] = float(late.Close.iloc[-1]), str(late.index[-1].date())
            if late.Low.min() <= pos["stop"]:
                pos["leave"] = "وقف الخسارة (شمعة متأخرة)"
            log(ENGINE_LOG, f"تنبيه | {name}: وصلت شمعة متأخرة لسهم {pos['code']}")


def drop_suspect(state, rows, day, name):
    """حد التذبذب اليومي 10%. قفزة أكبر من 12% تعني غالبًا إجراء شركة لم تُعدّل أسعاره، فلا ننفذ عليها."""
    for item, ref in [(p, p["last"]) for p in state["positions"]] + [(o, o["close"]) for o in state["orders"]]:
        row = rows.get((item["strategy"], item["code"]))
        if row is not None and abs(row.Open / ref - 1) > 0.12:
            rows = {k: v for k, v in rows.items() if k[1] != item["code"]}
            log(ENGINE_LOG, f"تنبيه | {name}: قفزة سعر غير معتادة في {item['code']} يوم {day.date()}، والمركز مجمّد حتى المراجعة")
    return rows


def closed_days():
    """أيام سجّل فيها موقع الأسهم إغلاق تاسي، ولا يسجّله إلا بعد 15:20."""
    path = os.path.join(data.DATA, "tasi_sahmk.csv")
    return set(pd.read_csv(path, index_col=0).index.astype(str)) if os.path.exists(path) else set()


def complete_days(market, frames, closed):
    """آخر جلسة لا تُعالج إلا بعد تأكد إغلاقها ووصول شموع 90% من الأسهم المعتادة."""
    days = market.index
    last, prev = days[-1], days[-2]
    have = sum(last in d.index for d in frames.values())
    usual = sum(prev in d.index for d in frames.values())
    if str(last.date()) not in closed or have < 0.9 * usual:
        days = days[:-1]
    return days


def run():
    frames, market = data.load()
    limits = load_limits()
    with open(TUNED, encoding="utf-8") as f:
        params_of = {k: v["params"] for k, v in json.load(f)["chosen"].items()}
    win = [s for s in winners() if s in params_of]
    groups = {"main": win, "watch": [s for s in core.STRATEGIES if s in params_of and s not in win]}
    days = complete_days(market, frames, closed_days())
    if os.path.exists(STATE):
        with open(STATE, encoding="utf-8") as f:
            book = json.load(f)
    else:
        # البداية من آخر جلسة مكتملة: نقرأ إشاراتها فقط، ولا نحسب أي صفقة بأثر رجعي
        book = {k: core.new_state(limits["start_cash"]) for k in groups}
        for st in book.values():
            st["last_date"] = str(days[-2].date())
    summary = {}
    for name, sids in groups.items():
        state = book[name]
        rescale(state, frames)
        check_late_candles(state, frames, name)
        began = state["last_date"]
        trades, equity, risks = [], [], []
        live = set(sids) | {p["strategy"] for p in state["positions"]} | {o["strategy"] for o in state["orders"]}
        since = pd.Timestamp(state["last_date"])
        tables = {}
        for sid in live:
            t = {c: s[s.index > since] for c, s in core.signals(frames, sid, params_of[sid]).items()}
            if sid not in sids:                      # استراتيجية أُوقفت: ندير مراكزها ولا نفتح غيرها
                for s in t.values():
                    s["entry"] = False
            tables[sid] = t
        rows_by_day = core.by_day(tables)
        new = [d for d in days if d > since]
        for day in new:
            rows = drop_suspect(state, rows_by_day.get(day, {}), day, name)
            for p in state["positions"]:
                if (p["strategy"], p["code"]) not in rows:
                    log(ENGINE_LOG, f"{name}: لا توجد شمعة لسهم {p['code']} يوم {day.date()}")
            closed, risk, fills = core.step(state, str(day.date()), rows, limits, params_of)
            for p in state["positions"]:
                if (p["strategy"], p["code"]) in rows:
                    p["last_day"] = str(day.date())
            pnl = {c["code"]: round(c["pnl"], 2) for c in closed}
            trades += [{"account": name, **f, "price": round(f["price"], 4), "qty": round(f["qty"], 2),
                        "fee": round(f["fee"], 2), "pnl": pnl.get(f["code"], "") if f["side"] == "بيع" else ""}
                       for f in fills]
            equity.append({"account": name, "date": str(day.date()), "equity": round(state["equity"], 2),
                           "market": round(float(market.Close[day]), 6)})
            risks += risk
        append_csv(TRADES, trades, ["account", "date", "side", "code", "strategy", "price", "qty", "fee", "pnl", "reason"],
                   name, began)
        append_csv(EQUITY, equity, ["account", "date", "equity", "market"], name, began)
        for r in risks:
            log(RISK_LOG, f"{name} | {r['date']} | {r['strategy']} | {r['code']} | "
                          f"{'مقبول' if r['ok'] else 'مرفوض: ' + r['reason']}")
        save_refs(state, frames)
        summary[name] = {"new_days": len(new), "equity": round(state["equity"], 2),
                         "positions": len(state["positions"]), "orders": len(state["orders"])}
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(book, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)
    log(ENGINE_LOG, f"تم. آخر جلسة {days[-1].date()} | {json.dumps(summary, ensure_ascii=False)}")
    return summary, str(days[-1].date())


if __name__ == "__main__":
    try:
        print(run())
    except Exception as e:
        log(ENGINE_LOG, f"خطأ: {type(e).__name__}: {e}")
        raise
