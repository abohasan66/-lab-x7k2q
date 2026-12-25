"""قاعدة reversion بوقف خسارة 3% من سعر الدخول."""
from desk.strategies import reversion
from desk.strategies._stop3 import variant

NAME, WHY, GRID, signal = variant(reversion)
