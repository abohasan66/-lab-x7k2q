"""الاختبار الرجعي: ضبط على أول 70% من التاريخ، ثم فتح آخر 30% مرة واحدة لكل استراتيجية.

    python -m desk.backtest.backtest tune          يضبط ولا يلمس فترة الاختبار
    python -m desk.backtest.backtest open <id>     يفتح فترة الاختبار مرة واحدة ويسجل الحكم
    python -m desk.backtest.backtest recheck <id>  يعيد حساب حكم سابق دون فتح محاولة جديدة
"""
import csv
import json
import os
import sys
from statistics import NormalDist

import pandas as pd

from desk import data
from desk.engine import core
from desk.risk.risk_wall import load_limits

REPORTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports")
TRIALS = os.path.join(REPORTS, "trials.csv")
WINNERS = os.path.join(REPORTS, "winners.csv")
TUNED = os.path.join(REPORTS, "tuned.json")
SPLIT = 0.70
MIN_TRADES = 100


def split_dates(market):
    """حدود الفترتين ثابتة بعد أول ضبط، حتى لا تنزاح بيانات الاختبار إلى فترة الضبط."""
    if os.path.exists(TUNED):
        with open(TUNED, encoding="utf-8") as f:
            w = json.load(f)["window"]
        return tuple(pd.Timestamp(w[k]) for k in ("start", "train_end", "test_start", "test_end"))
    days = market.index
    cut = int(len(days) * SPLIT)
    return days[0], days[cut - 1], days[cut], days[-1]


def stats(t, market):
    """الأرقام بعد التكاليف، ومقارنة كل صفقة بالسوق في الأيام نفسها."""
    if len(t) < 2:
        return {"trades": len(t), "mean": 0.0, "excess": 0.0, "win": 0.0, "pf": 0.0, "t": 0.0}
    close = market.Close
    # نقطة المقارنة: إغلاق السوق السابق ليوم الدخول حتى إغلاق يوم الخروج
    before = close.shift(1).reindex(t.entry_date).values
    excess = t.ret.values - (close.reindex(t.exit_date).values / before - 1)
    # صفقات الشهر الواحد مترابطة، فتُحسب كل مجموعة شهرية كملاحظة واحدة
    sums = t.ret.groupby(t.entry_date.dt.to_period("M").values).sum()
    se = float((sums ** 2).sum()) ** 0.5
    gains, losses = t.ret[t.ret > 0].sum(), -t.ret[t.ret < 0].sum()
    return {"trades": len(t), "mean": float(t.ret.mean()), "excess": float(pd.Series(excess).mean()),
            "win": float((t.ret > 0).mean()), "pf": float(gains / losses) if losses else 99.0,
            "t": float(t.ret.sum() / se) if se else 0.0}


def log_trial(row):
    fields = ["date", "strategy", "stage", "params", "trades", "mean", "excess", "win", "pf", "t", "verdict", "reason"]
    fresh = not os.path.exists(TRIALS)
    with open(TRIALS, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fields)
        if fresh:
            w.writeheader()
        w.writerow({k: (f"{v:.5f}" if isinstance(v, float) else v) for k, v in row.items()})


def trials():
    return pd.read_csv(TRIALS) if os.path.exists(TRIALS) else pd.DataFrame(columns=["strategy", "stage"])


def tune(ids):
    frames, market = data.load()
    start, train_end, test_start, test_end = split_dates(market)
    limits = load_limits()
    saved = {"window": {"start": str(start.date()), "train_end": str(train_end.date()),
                        "test_start": str(test_start.date()), "test_end": str(test_end.date())}, "chosen": {}}
    if os.path.exists(TUNED):
        with open(TUNED, encoding="utf-8") as f:
            saved = json.load(f)
    past = {c: d.loc[:train_end] for c, d in frames.items()}
    for sid in ids:
        if ((trials().strategy == sid) & (trials().stage == "test")).any():
            print(f"{sid}: فُتحت فترة اختباره من قبل ولا يُعاد ضبطه. اكتب فكرة جديدة باسم جديد.")
            continue
        best = None
        for params in core.strategy(sid).GRID:
            s = stats(core.all_trades(past, sid, params, start, train_end, limits), market)
            log_trial({"date": str(market.index[-1].date()), "strategy": sid, "stage": "tune",
                       "params": json.dumps(params), **s, "verdict": "", "reason": ""})
            if s["trades"] >= MIN_TRADES and (best is None or s["t"] > best[1]["t"]):
                best = (params, s)
        if best is None:
            print(f"{sid}: أقل من {MIN_TRADES} صفقة في فترة الضبط")
            continue
        saved["chosen"][sid] = {"params": best[0], "train": best[1]}
        print(sid, best[0], {k: round(v, 4) for k, v in best[1].items()})
    with open(TUNED, "w", encoding="utf-8") as f:
        json.dump(saved, f, ensure_ascii=False, indent=1)


def judge(sid, tries):
    """يحسب البوابات كلها. tries = عدد الاستراتيجيات التي فتحت فترة الاختبار."""
    frames, market = data.load()
    limits = load_limits()
    _, _, start, end = split_dates(market)
    with open(TUNED, encoding="utf-8") as f:
        params = json.load(f)["chosen"][sid]["params"]
    t = core.all_trades(frames, sid, params, start, end, limits)
    s = stats(t, market)
    twice = stats(core.all_trades(frames, sid, params, start, end, limits, cost_mult=2), market)
    codes = sorted(frames)
    halves = [stats(t[t.code.isin(codes[i::2])].reset_index(drop=True), market) for i in (0, 1)] if len(t) else []
    curve, ptrades = core.portfolio(frames, sid, params, start, end, limits)
    dd = float((curve / curve.cummax() - 1).min())
    need_t = NormalDist().inv_cdf(1 - 0.05 / max(tries, 1))
    gates = {
        "عدد الصفقات 100 أو أكثر": s["trades"] >= MIN_TRADES,
        "ربح بعد التكاليف": s["mean"] > 0,
        "أفضل من السوق في الأيام نفسها": s["excess"] > 0,
        "يبقى رابحًا مع مضاعفة التكاليف": twice["mean"] > 0,
        "يربح في نصفي السوق": bool(halves) and all(h["mean"] > 0 for h in halves),
        "المحفظة رابحة وتراجعها ضمن الحد": curve.iloc[-1] > limits["start_cash"] and dd > -limits["max_drawdown"],
        "أقوى من الحظ بعد عدّ المحاولات": s["t"] >= need_t,
    }
    gates = {k: bool(v) for k, v in gates.items()}
    return {"strategy": sid, "params": params, **s, "mean_double_cost": twice["mean"],
            "portfolio_return": float(curve.iloc[-1] / limits["start_cash"] - 1), "portfolio_dd": dd,
            "portfolio_trades": len(ptrades), "market_return": float(market.Close[end] / market.Close[:start].iloc[-2] - 1),
            "need_t": need_t, "gates": gates, "pass": all(gates.values())}


def open_test(sid):
    done = trials()
    opened = set(done[done.stage == "test"].strategy)
    if sid in opened:
        raise SystemExit(f"{sid}: فُتحت فترة الاختبار من قبل. استخدم recheck.")
    r = judge(sid, len(opened) + 1)
    failed = [g for g, ok in r["gates"].items() if not ok]
    log_trial({"date": str(pd.Timestamp.now(tz="Asia/Riyadh").date()), "strategy": sid, "stage": "test",
               "params": json.dumps(r["params"]), **{k: r[k] for k in ("trades", "mean", "excess", "win", "pf", "t")},
               "verdict": "PASS" if r["pass"] else "FAIL", "reason": " | ".join(failed)})
    # النجاح هنا لا يكفي للتداول: يُضاف إلى winners.csv بعد إعادة المدقّق وموافقة صاحب المشروع
    path = os.path.join(REPORTS, "verdicts.json")
    book = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            book = json.load(f)
    book[sid] = r
    with open(path, "w", encoding="utf-8") as f:
        json.dump(book, f, ensure_ascii=False, indent=1)
    return r


def main():
    cmd, ids = sys.argv[1], sys.argv[2:]
    if cmd == "tune":
        tune(ids or core.STRATEGIES)
    elif cmd == "open":
        for sid in ids:
            print(json.dumps(open_test(sid), ensure_ascii=False, indent=1))
    elif cmd == "recheck":
        done = trials()
        n = done[done.stage == "test"].strategy.nunique()
        for sid in ids:
            print(json.dumps(judge(sid, n), ensure_ascii=False, indent=1))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
