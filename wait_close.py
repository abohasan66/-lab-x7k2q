# -*- coding: utf-8 -*-
"""ينتظر الإغلاق النهائي بعد مزاد الإغلاق، قبل تشغيل المختبر مبكرًا.

شموع 5 دقائق تنتهي قبل المزاد، أما السعر اليومي فيشمله. لذلك إذا اختلف السعران في نصف الأسهم الأكثر سيولة
فقد وصل المزاد. في 59 جلسة سابقة كانت النسبة 57% أو أكثر كل يوم. يكتب ready=true أو false في GITHUB_OUTPUT.
"""
import datetime as dt
import os
import time

STOCKS = ["2222", "4144", "7010", "7203", "4250", "4030", "2020", "7020", "4190", "4013", "2280", "8010", "2320", "2200",
          "2223", "4200", "6017", "7202", "8210", "1111", "1831", "4142", "2050", "2230", "2080"]
SHARE, UNTIL, EVERY = 0.5, (16, 20), 120


def confirmed(daily, five):
    """نسبة الأسهم التي يختلف سعرها اليومي عن آخر شمعة. أقل من 15 سهمًا لا يكفي للحكم."""
    both = [c for c in daily if c in five]
    return len(both) >= 15 and sum(abs(daily[c] - five[c]) > 0.004 for c in both) / len(both) >= SHARE


def prices(interval, today):
    import yfinance as yf
    d = yf.download([c + ".SR" for c in STOCKS], period="5d", interval=interval, auto_adjust=False, progress=False, group_by="column")["Close"]
    ix = d.index.tz_convert("Asia/Riyadh") if d.index.tz is not None else d.index
    d = d[[x.date() == today for x in ix]].ffill()
    return {} if d.empty else {c[:-3]: float(v) for c, v in d.iloc[-1].items() if v == v}


def main():
    ready = False
    while True:
        now = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=3)
        try:
            daily, five = prices("1d", now.date()), prices("5m", now.date())
            ready = confirmed(daily, five)
            print(f"{now:%H:%M} يومي {len(daily)} وشموع {len(five)}: {'وصل الإغلاق النهائي' if ready else 'لم يصل بعد'}")
        except Exception as e:
            print(f"{now:%H:%M} تعذر الفحص: {str(e)[:100]}")
        if ready or (now.hour, now.minute) >= UNTIL:
            break
        time.sleep(EVERY)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"ready={'true' if ready else 'false'}\n")


if __name__ == "__main__":
    main()
