"""أوامر وهمية من المحادثة إلى محفظة صاحب المشروع، عبر المستودع الخاص my-paper-trades (orders.json).

    python -m desk.engine.chat_order check 8150 6.44 6.65        فحص صورة: السعر الآن وأعلى سعر اليوم
    python -m desk.engine.chat_order buy   8150 6.44 [--pct 10] [--sec live|close] [--min 6.3 --max 6.5]
    python -m desk.engine.chat_order sell  8150 6.44 [--sec live|close]
    python -m desk.engine.chat_order cancel 6060 --sec close [--stop auto-next-2026-12-31]      إلغاء شراء منتظر

وهمي فقط. وقت الأمر هو وقت كتابته، والمنصة تنفذه بسعر السوق بعده حين تُفتح، مرة واحدة.
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import urllib.request

import pandas as pd

from desk import data

BOX = os.path.join(os.path.dirname(data.ROOT), "my-paper-trades")
SITE = "https://abohasan66.github.io/-lab-x7k2q/px/"


def riyadh():
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%S")


def fetch(name):
    req = urllib.request.Request(f"{SITE}{name}?{riyadh()}", headers={"User-Agent": "Mozilla/5.0"})
    return json.load(urllib.request.urlopen(req, timeout=30))


def signal(code, index, day):
    """إشارة اليوم إذا اتفقت ثلاث طرق لحظية: وقت اكتمالها وأسعار ما قبلها وبعدها، كما في trade.js."""
    times = sorted(t for k, t in ((index.get("live") or {}).get("sig", {}).get(code) or {}).items() if k != "ihm")
    if len(times) < 3:
        return None
    done = int(times[2][:2]) * 60 + int(times[2][3:]) + 15
    bars = [b for b in day["s"].get(code, [])]
    x0, x1 = ([b for b in bars if (b[0] < (done - 600) / 5) == w] for w in (True, False))
    return {"at": f"{done // 60}:{done % 60:02d}", "minutes": done, "ref": x0[-1][4], "before": max(b[2] for b in x0),
            "after": max([b[2] for b in x1] or [0]), "low": min([b[3] for b in x1] or [1e9])}


def check(code, now, high):
    index = fetch("index.json")
    today = riyadh()[:10]
    if (index.get("live") or {}).get("day") != today:
        return {"ok": None, "m": "لا توجد أسعار جلسة اليوم بعد."}
    g = signal(code, index, fetch(today + ".json"))
    if g is None:
        return {"ok": None, "m": "لا توجد إشارة لحظية مكتملة على هذا السهم اليوم."}
    clock = riyadh()
    if int(clock[11:13]) * 60 + int(clock[14:16]) > g["minutes"] + 75:
        return {"ok": False, "m": "مضى على الإشارة أكثر من ساعة وربع.", "signal": g}
    code_js = "const D=require('./desk/web/engine.js');console.log(JSON.stringify(D.check(...JSON.parse(process.argv[1]))))"
    out = subprocess.run(["node", "-e", code_js, json.dumps([g, now, high])], cwd=data.ROOT, capture_output=True, text=True, check=True)
    return {**json.loads(out.stdout), "signal": g}


def git(*args):
    r = subprocess.run(["git", "-C", BOX, *args], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("لم يُسجل الأمر: " + r.stderr[-300:])
    return r.stdout


def send(order, box="orders"):
    if not os.path.isdir(os.path.join(BOX, ".git")):
        raise SystemExit(f"انسخ المستودع الخاص أولًا: git clone https://github.com/abohasan66/my-paper-trades {BOX}")
    # المنصة تكتب trades.json في المستودع نفسه، فنبدأ دائمًا من آخر نسخة
    git("fetch", "-q", "origin", "main")
    git("reset", "-q", "--hard", "origin/main")
    path = os.path.join(BOX, "orders.json")
    with open(path, encoding="utf-8") as f:
        book = json.load(f)
    book[box] = book.get(box, [])[-150:] + [order]      # الإلغاءات في قائمة منفصلة، لأن نسخة قديمة من المنصة تقرؤها شراءً
    with open(path, "w", encoding="utf-8") as f:
        json.dump(book, f, ensure_ascii=False, indent=1)
    git("commit", "-qam", f"أمر وهمي {order['id']}")
    git("push", "-q", "origin", "HEAD:main")
    return order


def make(side, code, price, sec="live", pct=10, low=None, high=None, at=None):
    if not (0 < pct <= 100 and price > 0):
        raise SystemExit("الحجم أو السعر غير صحيح.")
    back, at = at is not None, at or riyadh()
    order = {"id": f"{at}-{side}-{code}", "sec": ("back-" if back else "") + sec, "side": side, "code": code, "ref": price, "at": at}
    if side == "buy":
        order["pct"] = pct / 100
        if low and high:
            order.update(min=low, max=high)
    return order


def main():
    p = argparse.ArgumentParser()
    p.add_argument("do", choices=["check", "buy", "sell", "cancel"])
    p.add_argument("code")
    p.add_argument("price", type=float, nargs="?", default=0)
    p.add_argument("day_high", type=float, nargs="?")
    p.add_argument("--sec", choices=["live", "close"], default="live")
    p.add_argument("--pct", type=float, default=10)
    p.add_argument("--min", type=float)
    p.add_argument("--max", type=float)
    p.add_argument("--stop", help="رقم توصية المستشار، حتى لا تُرسل إن لم تصل إلى جواله بعد")
    p.add_argument("--at", help="وقت أمر ضاع، مثل 2026-12-30T09:55:00: يُنفذ بسعر ذلك الوقت. للأوامر التي ضاعت بخلل منا فقط")
    a = p.parse_args()
    names = pd.read_csv(data.ROOT + "/universe.csv", dtype={"code": str}, encoding="utf-8-sig").set_index("code")["name"]
    print(a.code, names.get(a.code, "ليس في القائمة النقية"))
    if a.do == "check":
        out = check(a.code, a.price, a.day_high or 0)
    elif a.do == "cancel":
        now = riyadh()
        out = send({"id": f"{now}-cancel-{a.code}", "sec": a.sec, "code": a.code, "at": now, **({"stop": a.stop} if a.stop else {})}, "cancels")
    else:
        out = send(make(a.do, a.code, a.price, a.sec, a.pct, a.min, a.max, a.at))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
