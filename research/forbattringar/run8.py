import sys
sys.argv = ["x"]
exec(open("run7.py").read().split('print("\\n-- 1)')[0])
exec("def merge(*Ps):\n    Q = {'tr': [], 'daily': {}}\n    for P in Ps:\n        Q['tr'] += P['tr']\n        for d, x in P['daily'].items(): Q['daily'][d] = Q['daily'].get(d, 0) + x\n    return Q")
src = open("run7.py").read(); exec(src[src.index("for nm in (\"ETHUSD\""):src.index("for look in (14")])
from run5 import grow
T10 = {}
for nm in ("GULD", "BTCUSD"):
    h1, d1 = DATA[nm]; K = COSTS[CFG[nm][0]]; bd = 1.0 if nm == "BTCUSD" else 1.4
    tr, dl = trend_run(h1, day_levels and map_hours(h1, d1, day_levels(d1, "DON", 10)), 2.0, True, K, bd, filt=nf)
    T10[nm] = {"tr": tr, "daily": dl}; show(f"  TREND10 {nm} ensam", T10[nm])
ROT = rotation(28, 1)
show("NU (förbättrad)", C)
show("+ TREND10 BTC", merge(C, T10["BTCUSD"]))
show("+ rotation", merge(C, ROT))
show("+ rotation + TREND10 BTC", merge(C, ROT, T10["BTCUSD"]))
show("+ rotation + TREND10 BTC+guld", merge(C, ROT, T10["BTCUSD"], T10["GULD"]))
def g(P, r):
    eq = pk = 1.0; dd = 0
    for d in range(int(T0 // 86400), int(T1 // 86400)):
        eq *= 1 + P["daily"].get(d, 0) * r; pk = max(pk, eq); dd = max(dd, 1 - eq / pk)
    y = (T1 - T0) / (365.25 * 86400); return (eq ** (1 / y) - 1) * 100, dd * 100
for lab, P in (("nu", C), ("+ rotation + TREND10 BTC", merge(C, ROT, T10["BTCUSD"]))):
    for r in (0.005, 0.0075, 0.01):
        c, dd = g(P, r); print(f"  {lab:26s} {r*100:.2f} % risk: {c:+.1f} %/år, största nedgång {dd:.0f} %")
