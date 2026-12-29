"""منصة التداول الوهمي في موقع الأسهم: desk/reports/trade.html

    python -m desk.engine.trade_page          بعد python -m desk.engine.advice

الموقع عام: الصفحة تحمل الأسعار والنصائح فقط، ومحفظة المستخدم وأوامره تبقى في متصفحه.
أسعار الجلسة تأتي من site/px التي يكتبها live.py.
"""
import hashlib
import json
import os
import re

import pandas as pd

import intraday
from desk import data
from desk.engine.dashboard import read_text
from desk.engine.paper_engine import REPORTS
from desk.engine.summary_page import facts
from desk.risk.risk_wall import load_limits

OUT = os.path.join(REPORTS, "trade.html")
WEB = os.path.join(data.ROOT, "desk", "web")


def trend(s):
    if s["s50"] is None or s["s200"] is None:
        return "بيانات قصيرة"
    above = (s["px"] > s["s50"]) + (s["px"] > s["s200"])
    return ("هابط", "مختلط", "صاعد")[above]


def tasi():
    d = pd.read_csv(os.path.join(data.DATA, "tasi_sahmk.csv"), index_col=0)
    return [[str(k), float(v)] for k, v in d.Close.sort_index().tail(60).items()]


def build():
    advice = json.loads(read_text(os.path.join(REPORTS, "advice.json")))
    study = json.loads(read_text(os.path.join(REPORTS, "day_trade.json")))
    limits = load_limits()
    signals = advice.pop("signals")
    stocks = {}
    for code, s in facts().items():
        close = pd.read_csv(os.path.join(data.DATA, f"{code}.csv"), index_col=0).Close.dropna()
        stocks[code] = {"n": s["n"], "pure": s["pure"], "view": s["view"], "px": s["px"], "pc": round(float(close.iloc[-2]), 2),
                        "day": s["day"], "val": s["val"] or 0, "tr": trend(s), "v": signals.get(code, []),
                        "c": [round(float(x), 2) for x in close.tail(63)]}
    groups = study["groups"]
    methods = {k: {"n": v["name"].split(" (")[0], "win": v["win"]} for k, v in groups["daily"]["signals"].items() if v["n"] > 1}
    methods.update({k: {"n": intraday.ISTRAT[k]["name"].split(" (")[0], "win": v["win"]}
                    for k, v in groups["delayed"]["signals"].items() if k in intraday.ISTRAT and v["n"] > 1})
    good = sum(r["pass"] for g in groups.values() for r in g["signals"].values())
    best = max(r["win"] for g in groups.values() for r in g["signals"].values() if r["n"] >= 100)
    need = round(study["breakeven"] * 100)
    proof = f"""<h2>كم مرة نجح؟</h2><div class="card"><p>جرّبنا قاعدتك (بيع عند ربح 3% أو خسارة 3%، وصبر يومين) على إشارات الموقع والفريق في {study["tries"]} اختبارًا على أسعار سابقة. <b>{"لم تربح أي منها بعد العمولة." if not good else f"ربحت {good} منها."}</b></p>
<p>لتتعادل تحتاج أن تربح {need} صفقة من كل 100. أفضل إشارة ربحت {round(best * 100)}. لذلك نجرّب هنا بمال وهمي فقط.</p></div>"""
    payload = json.dumps({"stocks": stocks, "methods": methods, "advice": advice, "tasi": tasi(),
                          "minval": limits["min_avg_value"] / 1e6}, ensure_ascii=False).replace("<", "\\u003c")
    head = re.search(r"<head>.*?</head>", read_text(os.path.join(data.ROOT, "template.html")), re.S).group(0)
    head = re.sub(r"<title>.*?</title>", "<title>التداول الوهمي | مختبر الأسهم</title>", head)
    head = head.replace("</head>", f"<style>{read_text(os.path.join(WEB, 'trade.css'))}</style></head>")
    parts = {"HEAD": head, "PROOF": proof, "FEE": f"<bdi>{limits['fee_per_side']:.3%}</bdi>", "DATA": payload,
             "ACASH": f"{advice['cash']:,}", "ASIZE": f"{advice['size']:,}",
             "ENGINE": read_text(os.path.join(WEB, "engine.js")), "APP": read_text(os.path.join(WEB, "trade.js"))}
    page = re.sub(r"\{\{([A-Z]+)\}\}", lambda m: parts[m[1]], read_text(os.path.join(WEB, "trade.html")))
    page = page.replace("</head>", f'<meta name="ver" content="{hashlib.md5(page.encode()).hexdigest()[:10]}"></head>', 1)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(page)
    return OUT


if __name__ == "__main__":
    print(build())
