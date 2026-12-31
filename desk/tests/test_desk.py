import json
import os

import numpy as np
import pandas as pd
import pytest

from desk import data
from desk.engine import core
from desk.risk import risk_wall
from desk.risk.risk_wall import Account, check

LIMITS = risk_wall.load_limits()
PARAMS = {"stop_atr": 2, "target_r": 3, "max_hold": 5}


@pytest.fixture(scope="module")
def frames():
    full, _ = data.load()
    return {c: full[c] for c in ("2290", "2200", "2222")}


def acct(**kw):
    base = dict(equity=100000, cash=100000, peak=100000, day_change=0.0, open_positions=0)
    return Account(**{**base, **kw})


def ok(entry=50, stop=48, avg=1e8, stop_flag=False, **kw):
    return check(entry, stop, avg, acct(**kw), LIMITS, stop_flag)


def test_size_from_stop_distance():
    qty, _ = ok()
    assert qty == 250 and qty * 2 <= 500
    assert ok(stop=46)[0] == 125


@pytest.mark.parametrize("kw", [
    dict(stop=None), dict(stop=float("nan")), dict(stop=50), dict(stop=51), dict(stop=0), dict(entry=-1),
    dict(open_positions=3), dict(day_change=-0.02), dict(equity=90000), dict(avg=2_999_999),
    dict(cash=10), dict(cash=float("nan")), dict(stop_flag=True),
])
def test_wall_blocks(kw):
    assert ok(**kw)[0] == 0


def test_position_value_cap():
    qty, _ = ok(stop=49.99)
    assert qty * 50 <= 33000


def test_live_mode_refused(tmp_path, monkeypatch):
    (tmp_path / "limits.json").write_text(json.dumps({**LIMITS, "mode": "live"}))
    monkeypatch.setattr(risk_wall, "HERE", str(tmp_path))
    with pytest.raises(RuntimeError):
        risk_wall.load_limits()


def test_no_future_data(frames):
    """حذف المستقبل يجب ألا يغير أي إشارة ماضية."""
    raw = frames["2200"][["Open", "High", "Low", "Close", "Volume"]]
    extra = frames["2200"][["MKT_OK", "RSRANK"]]
    for cut in (500, 800, 1000):
        full, part = data.indicators(raw).join(extra), data.indicators(raw.iloc[:cut]).join(extra)
        for sid in core.STRATEGIES:
            for p in core.strategy(sid).GRID:
                for a, b in zip(core.strategy(sid).signal(full, p), core.strategy(sid).signal(part, p)):
                    pd.testing.assert_series_equal(a.iloc[:cut], b, check_names=False)


def test_market_has_no_future_data(tmp_path, monkeypatch):
    full, market = data.load()
    cut = market.index[-30]
    for c in list(full)[:12]:
        full[c][["Open", "High", "Low", "Close", "Volume"]].loc[:cut].to_csv(tmp_path / f"{c}.csv")
    a = data.load(str(tmp_path))[1]
    for c in list(full)[:12]:
        full[c][["Open", "High", "Low", "Close", "Volume"]].to_csv(tmp_path / f"{c}.csv")
    b = data.load(str(tmp_path))[1]
    pd.testing.assert_frame_equal(a, b.loc[:cut], check_freq=False)


class Row:
    def __init__(self, o, h, l, c, entry=False, exit=False):
        self.Open, self.High, self.Low, self.Close = o, h, l, c
        self.entry, self.exit, self.ATR, self.AVGVAL = entry, exit, 1.0, 1e8


def run(rows):
    state, out = core.new_state(100000), []
    for i, r in enumerate(rows):
        out.append(core.step(state, f"d{i}", {("s", "1"): r}, LIMITS, {"s": PARAMS}, stop_flag=False))
    return state, out


def test_entry_waits_for_next_open():
    state, out = run([Row(50, 50, 50, 50, entry=True), Row(51, 52, 50.5, 51)])
    assert not out[0][2]
    assert out[1][2][0]["price"] == pytest.approx(51 * 1.001)


def test_gap_below_stop_fills_at_open():
    _, out = run([Row(50, 50, 50, 50, entry=True), Row(50, 51, 49.5, 50), Row(45, 46, 44, 45)])
    assert out[2][0][0]["exit"] == pytest.approx(45 * 0.999)


def test_stop_wins_over_target():
    _, out = run([Row(50, 50, 50, 50, entry=True), Row(50, 60, 40, 50)])
    assert out[1][0][0]["why"] == "وقف الخسارة"


def test_limit_up_open_is_not_filled():
    _, out = run([Row(50, 50, 50, 50, entry=True), Row(55, 55, 55, 55)])
    assert not out[1][2] and not out[1][1][0]["ok"]


def test_cash_balances():
    state, out = run([Row(50, 50, 50, 50, entry=True), Row(50, 51, 49.5, 50, exit=True), Row(52, 53, 51, 52)])
    assert state["cash"] == pytest.approx(100000 + out[2][0][0]["pnl"])
    assert state["equity"] == pytest.approx(state["cash"])


@pytest.fixture
def engine(tmp_path, monkeypatch):
    from desk.engine import paper_engine as pe
    for key in ("STATE", "TRADES", "EQUITY", "RISK_LOG", "ENGINE_LOG"):
        monkeypatch.setattr(pe, key, str(tmp_path / key))
    monkeypatch.setattr(risk_wall, "STOP_FLAG", str(tmp_path / "none"))
    full, market = data.load()
    monkeypatch.setattr(pe, "closed_days", lambda: {str(d.date()) for d in market.index})

    def upto(n):
        day = market.index[-n - 1]      # آخر جلسة في الملفات قد تنقصها شموع بعض الأسهم
        monkeypatch.setattr(pe.data, "load", lambda: ({c: d.loc[:day] for c, d in full.items()}, market.loc[:day]))
        return pe.run()[0]
    return pe, upto, tmp_path


def test_engine_runs_each_session_once(engine):
    pe, upto, tmp = engine
    upto(40)
    start = (tmp / "STATE").read_text()
    upto(20)
    upto(1)
    two, trades = (tmp / "STATE").read_text(), (tmp / "TRADES").read_text()
    assert upto(1)["watch"]["new_days"] == 0
    assert (tmp / "STATE").read_text() == two and (tmp / "TRADES").read_text() == trades
    t = pd.read_csv(tmp / "TRADES")
    assert len(t) and not t.duplicated(["account", "date", "side", "code"]).any()
    # انقطاع قبل حفظ الحالة: إعادة التشغيل لا تكرر السجلات
    (tmp / "STATE").write_text(start)
    upto(1)
    a, b = json.loads(two)["watch"], json.loads((tmp / "STATE").read_text())["watch"]
    assert a["equity"] == pytest.approx(b["equity"])
    e = pd.read_csv(tmp / "EQUITY")
    assert len(e) == 80 and not e.duplicated(["account", "date"]).any()
    assert len(pd.read_csv(tmp / "TRADES")) == len(t)


def test_dividend_adjusts_but_correction_does_not(frames):
    from desk.engine import paper_engine as pe
    closes = frames["2222"].Close.tail(5)
    refs = {str(d.date()): float(v) for d, v in closes.items()}

    def state(r):
        return {"orders": [], "refs": {"2222": r}, "positions": [
            {"code": "2222", "last": 50.0, "entry": 50.0, "stop": 45.0, "target": None, "qty": 100}]}
    split = state({d: v * 2 for d, v in refs.items()})
    pe.rescale(split, frames)
    assert split["positions"][0]["qty"] == pytest.approx(200) and split["positions"][0]["stop"] == pytest.approx(22.5)
    last = max(refs)
    fix = state({**refs, last: refs[last] * 1.01})
    pe.rescale(fix, frames)
    assert fix["positions"][0]["qty"] == 100


def test_unconfirmed_session_is_skipped():
    from desk.engine.paper_engine import complete_days
    full, market = data.load()
    market = market.iloc[:-1]
    full = {c: d.loc[:market.index[-1]] for c, d in full.items()}
    day = market.index[-1]
    assert complete_days(market, full, set())[-1] < day
    assert complete_days(market, full, {str(day.date())})[-1] == day
    thin = {c: (d if i % 2 else d.loc[:market.index[-2]]) for i, (c, d) in enumerate(full.items())}
    assert complete_days(market, thin, {str(day.date())})[-1] < day


def test_unadjusted_jump_is_frozen(tmp_path, monkeypatch):
    from desk.engine import paper_engine as pe
    monkeypatch.setattr(pe, "ENGINE_LOG", str(tmp_path / "log"))
    state = {"positions": [{"strategy": "s", "code": "1", "last": 50.0}], "orders": []}
    day = pd.Timestamp("2026-01-01")
    assert pe.drop_suspect(state, {("s", "1"): Row(30, 31, 29, 30)}, day, "watch") == {}
    assert pe.drop_suspect(state, {("s", "1"): Row(46, 47, 45, 46)}, day, "watch")


def test_late_candle_hits_stop(frames, tmp_path, monkeypatch):
    from desk.engine import paper_engine as pe
    monkeypatch.setattr(pe, "ENGINE_LOG", str(tmp_path / "log"))
    d = frames["2222"]
    pos = {"code": "2222", "last_day": str(d.index[-3].date()), "last": 1.0, "stop": 1e9, "leave": None}
    pe.check_late_candles({"positions": [pos], "last_date": str(d.index[-1].date())}, frames, "watch")
    assert pos["leave"]


def test_new_stock_needs_pure_liquid_and_winning_rule():
    from desk.engine.summary_page import candidates
    stocks = {"1": {"pure": True, "val": 10}, "2": {"pure": False, "val": 10}, "3": {"pure": True, "val": 1}}
    sig = {c: ["good"] for c in stocks}
    assert candidates(sig, ["good"], stocks, LIMITS) == ["1"]
    assert candidates(sig, [], stocks, LIMITS) == []
    assert candidates({"1": ["failed"]}, ["good"], stocks, LIMITS) == []


def test_paper_platform_engine():
    """محرك المنصة مكتوب بلغة المتصفح، واختباراته في engine.test.js."""
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("node غير مثبت")
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "engine.test.js")
    r = subprocess.run(["node", "--test", path], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


def test_advice_exit_rule():
    from desk.engine import advice
    days = pd.date_range("2026-01-04", periods=6)

    def bars(rows):
        return pd.DataFrame(rows, columns=["Open", "High", "Low", "Close"], index=days[:len(rows)])
    flat = (10, 10.1, 9.9, 10)
    assert advice.finish(10, bars([flat] * 5), 0)["status"] == "open"
    done = advice.finish(10, bars([flat] * 5 + [(10, 10.1, 9.9, 10.05)]), 0.005)      # خمس جلسات بعد يوم الشراء
    assert (done["why"], done["exit_day"]) == ("time", "2026-01-09") and done["ret"] == pytest.approx(0.0)
    assert advice.finish(10, bars([flat, (10, 10.4, 9.6, 10)]), 0)["exit"] == pytest.approx(9.7)      # الحدان معًا: الوقف
    assert advice.finish(10, bars([flat, (10.6, 10.7, 10.5, 10.6)]), 0)["exit"] == pytest.approx(10.6)


def test_close_advice_cancelled_outside_band():
    from desk.engine import advice
    for opened, status in ((10.05, "open"), (9.75, "open"), (10.2, "skipped"), (9.6, "skipped")):
        d = pd.DataFrame([(10, 10, 10, 10), (opened,) * 4], columns=["Open", "High", "Low", "Close"],
                         index=pd.to_datetime(["2026-12-24", "2026-12-27"]))
        assert advice.result_next(d, "2026-12-24", 0)["status"] == status
    assert advice.result_next(d.iloc[:1], "2026-12-24", 0)["status"] == "pending"


def test_trailing_stop():
    from desk.backtest import trail
    o, h, l, c = ([10, 10.1, 10.3, 10.45], [10.1, 10.3, 10.5, 10.46], [10, 10.1, 10.3, 10.35], [10.1, 10.3, 10.45, 10.36])
    px, why, k = trail.walk(10, o, h, l, c)                      # وصل 5% ثم رجع إلى 4%
    assert (round(px, 4), why, k) == (10.4, "trail", 3)
    assert trail.walk(10, [10], [10.1], [9.6], [9.65])[:2] == (pytest.approx(9.7), "stop")
    assert trail.walk(10, [10, 10.1], [10.35, 10.1], [10, 10], [10.33, 10])[0] == 10.1      # فجوة تحت الوقف
    assert trail.level(10, 10.29) == pytest.approx(9.7) and trail.level(10, 10.3) == pytest.approx(10.2)


def test_chat_order():
    from desk.engine import chat_order as co
    o = co.make("buy", "2222", 26.1, pct=10)
    assert (o["sec"], o["pct"], o["side"]) == ("live", 0.1, "buy") and "min" not in o
    assert "pct" not in co.make("sell", "2222", 26.1)
    with pytest.raises(SystemExit):
        co.make("buy", "2222", 26.1, pct=0)
    index = {"live": {"sig": {"1": {"orb": "10:15", "lwvb": "10:15", "volbreak": "10:30", "ihm": "10:00"}}}}
    day = {"s": {"1": [[8, 6.4, 6.5, 6.4, 6.47], [9, 6.47, 6.6, 6.4, 6.5]]}}
    g = co.signal("1", index, day)
    assert (g["at"], g["ref"], g["before"], g["after"], g["low"]) == ("10:45", 6.47, 6.5, 6.6, 6.4)
