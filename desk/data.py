"""قراءة أسعار السوق السعودي التي يحفظها موقع الأسهم يوميًا في مجلد data."""
import glob
import os

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get("DESK_DATA", os.path.join(ROOT, "data"))


def names():
    u = pd.read_csv(os.path.join(ROOT, "universe.csv"), dtype={"code": str}, encoding="utf-8-sig")
    return dict(zip(u["code"].str.strip(), u["name"].str.strip()))


def wilder(s, n):
    return s.ewm(alpha=1 / n, adjust=False).mean()


def indicators(df):
    """كل عمود يستخدم شمعة اليوم وما قبلها فقط."""
    d = df.copy()
    c, h, l, v = d.Close, d.High, d.Low, d.Volume
    for n in (20, 50, 200):
        d[f"SMA{n}"] = c.rolling(n).mean()
        d[f"EMA{n}"] = c.ewm(span=n, adjust=False, min_periods=n).mean()
    delta = c.diff()
    for n in (2, 14):
        up, down = wilder(delta.clip(lower=0), n), wilder((-delta).clip(lower=0), n)
        d[f"RSI{n}"] = 100 * up / (up + down)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    d["ATR"] = tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    d["VOLR"] = v / v.rolling(20).mean().shift(1)
    d["HH20"] = h.rolling(20).max().shift(1)
    d["LL10"] = l.rolling(10).min().shift(1)
    d["RET63"] = c.pct_change(63, fill_method=None)
    d["NEAR52"] = c / h.rolling(252).max()
    d["AVGVAL"] = (c * v).rolling(20).mean()
    return d


def load(data_dir=None):
    """يرجع (قاموس الأسهم، مؤشر السوق المتساوي الأوزان).

    الأسهم من قائمة universe.csv في السوق الرئيسية (رموز 9xxx من نمو مستبعدة).
    """
    data_dir = data_dir or DATA
    allowed = names()
    raw = {}
    for path in sorted(glob.glob(os.path.join(data_dir, "[0-9][0-9][0-9][0-9].csv"))):
        code = os.path.basename(path)[:4]
        if code in allowed and not code.startswith("9"):
            df = pd.read_csv(path, index_col=0, parse_dates=True).sort_index()
            df = df[~df.index.duplicated(keep="last")].dropna()
            if len(df) >= 260:
                raw[code] = df
    if not raw:
        raise RuntimeError(f"لا توجد بيانات في {data_dir}")
    rets = pd.DataFrame({c: d.Close.pct_change(fill_method=None) for c, d in raw.items()})
    # يوم التداول الحقيقي هو اليوم الذي تداول فيه 40% من الأسهم على الأقل
    rets = rets[rets.notna().sum(axis=1) >= rets.shape[1] * 0.4]
    market = (1 + rets.clip(-0.1, 0.1).mean(axis=1)).cumprod().to_frame("Close")
    market["OK"] = market.Close > market.Close.rolling(50).mean()
    market["LABEL"] = label(market.Close)
    market["DOWN"] = (rets < 0).sum(axis=1) / rets.notna().sum(axis=1)      # نسبة الأسهم الهابطة اليوم
    market["MEDCHG"] = rets.median(axis=1)
    frames = {}
    rank = pd.DataFrame({c: d.Close.pct_change(63, fill_method=None) for c, d in raw.items()}).rank(axis=1, pct=True)
    for code, df in raw.items():
        d = indicators(df[df.index.isin(market.index)])
        d["MKT_OK"] = market.OK.reindex(d.index)
        d["DOWN"], d["MEDCHG"] = market.DOWN.reindex(d.index), market.MEDCHG.reindex(d.index)
        d["RSRANK"] = rank[code].reindex(d.index)
        frames[code] = d
    return frames, market


def label(close):
    """صاعد أو هابط أو عرضي: ميل متوسط 50 يومًا وكفاءة الحركة في 20 يومًا."""
    sma = close.rolling(50).mean()
    slope = sma / sma.shift(10) - 1
    eff = (close - close.shift(20)).abs() / close.diff().abs().rolling(20).sum()
    out = np.where(eff < 0.15, "متذبذب", np.where((close > sma) & (slope > 0), "صاعد",
                   np.where((close < sma) & (slope < 0), "هابط", "عرضي")))
    return pd.Series(out, index=close.index)
