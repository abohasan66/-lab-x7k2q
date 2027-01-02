"""بيع الخميس قبل العطلة (R11): سهم هادئ هبط يوم الخميس وأغلق قرب أدنى سعره، يُشترى مع افتتاح الجلسة التالية."""
NAME = "بيع ما قبل العطلة"
WHY = "من يخاف خبرًا في عطلة اليومين يبيع بسعر أدنى. سبب البيع موعد العطلة لا قيمة السهم."
GRID = [{"stop_pct": 0.03, "target_r": None, "max_hold": 5}]
DAYS = (3,)                      # الخميس


def signal(d, p, days=DAYS):
    c = d.Close
    low = c <= d.Low + (d.High - d.Low) / 3
    entry = d.index.dayofweek.isin(days) & (c / c.shift(1) - 1 <= -0.025) & (c.shift(1) / c.shift(5) - 1 >= -0.01) & low & (d.AVGVAL >= 3e6)
    return entry, entry & False
