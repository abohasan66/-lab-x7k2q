"""جدار المخاطر: كود ثابت بلا ذكاء اصطناعي. كل أمر شراء يمر من هنا، ورفضه نهائي.

الحدود في limits.json، ولا يغيّرها إلا صاحب المشروع.
"""
import json
import math
import os
from dataclasses import dataclass

HERE = os.path.dirname(os.path.abspath(__file__))
STOP_FLAG = os.path.join(os.path.dirname(HERE), "STOP.flag")


def load_limits():
    with open(os.path.join(HERE, "limits.json"), encoding="utf-8") as f:
        limits = json.load(f)
    if limits["mode"] != "paper":
        raise RuntimeError("هذا المكتب ورقي فقط: لا يوجد فيه أي اتصال بوسيط")
    return limits


@dataclass
class Account:
    equity: float          # قيمة المحفظة الآن
    cash: float
    peak: float            # أعلى قيمة وصلتها المحفظة
    day_change: float      # تغيّر المحفظة في آخر جلسة مكتملة
    open_positions: int


def check(entry, stop, avg_value, acct, limits, stop_flag=None):
    """يرجع (عدد الأسهم، السبب). صفر يعني أن الأمر مرفوض."""
    flagged = os.path.exists(STOP_FLAG) if stop_flag is None else stop_flag
    if flagged:
        return 0, "ملف الإيقاف STOP.flag موجود"
    numbers = (entry, stop, avg_value, acct.equity, acct.cash, acct.peak, acct.day_change)
    if any(x is None or not math.isfinite(x) for x in numbers):
        return 0, "أمر بلا وقف خسارة أو بأرقام ناقصة"
    if entry <= 0 or stop <= 0 or stop >= entry:
        return 0, "وقف الخسارة غير صالح"
    if acct.equity <= acct.peak * (1 - limits["max_drawdown"]):
        return 0, "بلغ التراجع الكلي حده الأقصى"
    if acct.day_change <= -limits["daily_loss_stop"]:
        return 0, "بلغت خسارة اليوم حدها الأقصى"
    if acct.open_positions >= limits["max_positions"]:
        return 0, "بلغ عدد المراكز المفتوحة حده الأقصى"
    if avg_value < limits["min_avg_value"]:
        return 0, "سيولة السهم أقل من الحد"
    unit_cost = entry * (1 + limits["fee_per_side"])
    qty = min(
        acct.equity * limits["risk_per_trade"] / (entry - stop),
        acct.equity * limits["max_position_value"] / entry,
        avg_value * limits["max_share_of_avg_value"] / entry,
        acct.cash / unit_cost,
    )
    qty = math.floor(qty)
    if qty < 1:
        return 0, "الحجم المسموح أقل من سهم واحد"
    return qty, "مقبول"
