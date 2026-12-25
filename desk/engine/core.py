"""قلب التنفيذ الورقي. الاختبار الرجعي والتداول الورقي الحي يستخدمان هذا الملف نفسه.

ترتيب كل جلسة: تنفيذ أوامر الأمس عند الافتتاح، ثم فحص الوقف والهدف، ثم إشارات الإغلاق للغد.
"""
import importlib
import math

import pandas as pd

from desk.risk import risk_wall

# القواعد العاملة. النسخ الأولى بوقف حسب التذبذب باقية في السجل فقط
STRATEGIES = ("trend_s3", "reversion_s3", "breakout_s3", "leaders_s3", "pullback_s3", "dip_s3")


def strategy(sid):
    return importlib.import_module(f"desk.strategies.{sid}")


def signals(frames, sid, params):
    """جدول إشارات لكل سهم مع الأعمدة التي يحتاجها التنفيذ."""
    mod, out = strategy(sid), {}
    for code, d in frames.items():
        entry, leave = mod.signal(d, params)
        s = d[["Open", "High", "Low", "Close", "ATR", "AVGVAL"]].copy()
        s["entry"], s["exit"] = entry.fillna(False).astype(bool), leave.fillna(False).astype(bool)
        out[code] = s
    return out


def exit_price(pos, o, h, l):
    """سعر الخروج داخل الجلسة وسببه. إذا لُمس الوقف والهدف معًا يُحسب الوقف."""
    if l <= pos["stop"]:
        return min(o, pos["stop"]), "وقف الخسارة"
    if pos["target"] and h >= pos["target"]:
        return max(o, pos["target"]), "الهدف"
    return None, None


def levels(open_, atr, params):
    stop = open_ * (1 - params["stop_pct"]) if "stop_pct" in params else open_ - params["stop_atr"] * atr
    target = open_ + params["target_r"] * (open_ - stop) if params["target_r"] else None
    return stop, target


def new_state(cash):
    return {"cash": cash, "equity": cash, "peak": cash, "day_change": 0.0,
            "positions": [], "orders": [], "last_date": None}


def step(state, date, rows, limits, params_of, stop_flag=None):
    """يعالج جلسة واحدة ويرجع (الصفقات المغلقة، سجل المخاطر، التنفيذات).

    rows: {(استراتيجية، رمز): صف الجلسة} للأسهم التي تداولت اليوم.
    """
    fee, slip = limits["fee_per_side"], limits["slippage_per_side"]
    closed, log, fills = [], [], []

    def close(pos, price, why):
        px = price * (1 - slip)
        gross = pos["qty"] * px
        state["cash"] += gross * (1 - fee)
        cost = pos["qty"] * pos["entry"] * (1 + fee)
        state["positions"].remove(pos)
        pnl = gross * (1 - fee) - cost
        closed.append({**pos, "exit_date": date, "exit": px, "why": why, "pnl": pnl, "ret": pnl / cost})
        fills.append({"date": date, "side": "بيع", "code": pos["code"], "strategy": pos["strategy"],
                      "price": px, "qty": pos["qty"], "fee": gross * fee, "reason": why})

    # 1) الافتتاح: خروج ثم دخول
    for pos in list(state["positions"]):
        row = rows.get((pos["strategy"], pos["code"]))
        if row is not None and pos.get("leave"):
            close(pos, row.Open, pos["leave"])
    for order in state["orders"]:
        row = rows.get((order["strategy"], order["code"]))
        who = {"date": date, "code": order["code"], "strategy": order["strategy"]}
        if row is None:
            log.append({**who, "ok": False, "reason": "السهم لم يتداول اليوم"})
            continue
        if any(p["code"] == order["code"] for p in state["positions"]):
            log.append({**who, "ok": False, "reason": "يوجد مركز مفتوح في السهم نفسه"})
            continue
        if row.Open >= order["close"] * 1.095:
            log.append({**who, "ok": False, "reason": "افتتح عند النسبة العليا ولا يمكن ضمان التنفيذ"})
            continue
        params = params_of[order["strategy"]]
        px = row.Open * (1 + slip)
        stop, target = levels(px, order["atr"], params)
        acct = risk_wall.Account(state["equity"], state["cash"], state["peak"],
                                 state["day_change"], len(state["positions"]))
        qty, reason = risk_wall.check(px, stop, order["avg_value"], acct, limits, stop_flag)
        log.append({**who, "ok": qty > 0, "reason": reason})
        if not qty:
            continue
        state["cash"] -= qty * px * (1 + fee)
        state["positions"].append({"code": order["code"], "strategy": order["strategy"], "entry_date": date,
                                   "entry": px, "qty": qty, "stop": stop, "target": target,
                                   "held": 0, "last": px, "leave": None})
        fills.append({"date": date, "side": "شراء", "code": order["code"], "strategy": order["strategy"],
                      "price": px, "qty": qty, "fee": qty * px * fee, "reason": "إشارة إغلاق الجلسة السابقة"})
    state["orders"] = []

    # 2) أثناء الجلسة ثم 3) الإغلاق
    for pos in list(state["positions"]):
        row = rows.get((pos["strategy"], pos["code"]))
        if row is None:
            continue
        price, why = exit_price(pos, row.Open, row.High, row.Low)
        if why:
            close(pos, price, why)
            continue
        pos["held"] += 1
        pos["last"] = float(row.Close)
        if row.exit:
            pos["leave"] = "إشارة خروج"
        elif pos["held"] >= params_of[pos["strategy"]]["max_hold"]:
            pos["leave"] = "انتهت المدة"

    equity = state["cash"] + sum(p["qty"] * p["last"] for p in state["positions"])
    state["day_change"] = equity / state["equity"] - 1
    state["equity"] = equity
    state["peak"] = max(state["peak"], equity)
    held = {p["code"] for p in state["positions"]}
    wanted = [(sid, code, row) for (sid, code), row in rows.items()
              if row.entry and code not in held and math.isfinite(row.ATR) and math.isfinite(row.AVGVAL)]
    # الأكثر سيولة أولًا، ولا يتكرر السهم بين الاستراتيجيات
    seen = set()
    for sid, code, row in sorted(wanted, key=lambda w: (-w[2].AVGVAL, w[1], w[0])):
        if code not in seen:
            seen.add(code)
            state["orders"].append({"strategy": sid, "code": code, "atr": float(row.ATR),
                                    "close": float(row.Close), "avg_value": float(row.AVGVAL)})
    state["last_date"] = date
    return closed, log, fills


def by_day(tables):
    """يحوّل {استراتيجية: {رمز: جدول}} إلى {تاريخ: {(استراتيجية، رمز): صف}}."""
    days = {}
    for sid, frames in tables.items():
        for code, s in frames.items():
            for row in s.itertuples():
                days.setdefault(row.Index, {})[(sid, code)] = row
    return dict(sorted(days.items()))


def portfolio(frames, sid, params, start, end, limits):
    """محاكاة المحفظة كاملة. حد التراجع يُقاس هنا ولا يوقف المحاكاة."""
    limits = {**limits, "max_drawdown": 1.0}
    tables = {sid: {c: s.loc[start:end] for c, s in signals(frames, sid, params).items()}}
    state, curve, trades = new_state(limits["start_cash"]), {}, []
    for date, rows in by_day(tables).items():
        closed, _, _ = step(state, date, rows, limits, {sid: params}, stop_flag=False)
        trades += closed
        curve[date] = state["equity"]
    return pd.Series(curve), trades


def all_trades(frames, sid, params, start, end, limits, cost_mult=1.0):
    """كل صفقة ممكنة لكل سهم على حدة، لقياس القاعدة نفسها بعينة كبيرة."""
    fee = limits["fee_per_side"] * cost_mult
    slip = limits["slippage_per_side"] * cost_mult
    out = []
    for code, s in signals(frames, sid, params).items():
        s = s.loc[start:end]
        pos, order = None, None
        for r in s.itertuples():
            if pos and pos["leave"]:
                out.append({**pos, "exit_date": r.Index, "exit": r.Open, "why": pos["leave"]})
                pos = None
            if order and not pos and r.Open < order.Close * 1.095:
                px = r.Open * (1 + slip)
                stop, target = levels(px, order.ATR, params)
                if stop > 0:
                    pos = {"code": code, "entry_date": r.Index, "entry": px, "stop": stop,
                           "target": target, "held": 0, "leave": None}
            order = None
            if pos:
                price, why = exit_price(pos, r.Open, r.High, r.Low)
                if why:
                    out.append({**pos, "exit_date": r.Index, "exit": price, "why": why})
                    pos = None
                else:
                    pos["held"] += 1
                    if r.exit:
                        pos["leave"] = "إشارة خروج"
                    elif pos["held"] >= params["max_hold"]:
                        pos["leave"] = "انتهت المدة"
            if not pos and r.entry and math.isfinite(r.ATR) and r.AVGVAL >= limits["min_avg_value"]:
                order = r
        if pos:
            out.append({**pos, "exit_date": s.index[-1], "exit": s.Close.iloc[-1], "why": "نهاية الفترة"})
    t = pd.DataFrame(out)
    if len(t):
        t["ret"] = t["exit"] * (1 - slip) * (1 - fee) / (t["entry"] * (1 + fee)) - 1
    return t
