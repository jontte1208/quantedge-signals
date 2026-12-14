"""Påverkar stora USA-nyheter (Fed-räntebesked, jobbsiffror) våra affärer? Jämför affärer öppnade nära nyheter vs övriga."""
import sys; sys.argv=["x"]
from test_direkt_signaler import *
from datetime import datetime, timezone, timedelta
F = """2020-01-29 2020-03-03 2020-03-15 2020-04-29 2020-06-10 2020-07-29 2020-09-16 2020-11-05 2020-12-16
2021-01-27 2021-03-17 2021-04-28 2021-06-16 2021-07-28 2021-09-22 2021-11-03 2021-12-15
2022-01-26 2022-03-16 2022-05-04 2022-06-15 2022-07-27 2022-09-21 2022-11-02 2022-12-14
2023-02-01 2023-03-22 2023-05-03 2023-06-14 2023-07-26 2023-09-20 2023-11-01 2023-12-13
2024-01-31 2024-03-20 2024-05-01 2024-06-12 2024-07-31 2024-09-18 2024-11-07 2024-12-18
2025-01-29 2025-03-19 2025-05-07 2025-06-18 2025-07-30 2025-09-17 2025-10-29 2025-12-10
2026-01-28 2026-03-18 2026-04-29 2026-06-17 2026-07-29 2026-09-16 2026-10-28 2026-12-09""".split()
ev = [datetime.fromisoformat(d).replace(hour=19, tzinfo=timezone.utc).timestamp() for d in F]
for y in range(2020, 2027):           # jobbsiffror: första fredagen i månaden 13:30 UTC
    for m in range(1, 13):
        d = datetime(y, m, 1, 13, 30, tzinfo=timezone.utc)
        while d.weekday() != 4: d += timedelta(days=1)
        ev.append(d.timestamp())
ev.sort()
T0 = datetime(2020, 1, 1, tzinfo=timezone.utc).timestamp()
def near(t, before, after):
    return any(e - before <= t <= e + after for e in ev)
cfg = {"GULD": (True, ["DIPP", "TREND20", "TREND55"]), "BTCUSD": (True, ["DIPP", "TREND20", "TREND55"]), "EURUSD": (False, ["DIPP"])}
allT = []
for name, path, kind in MARKETS:
    if name not in cfg: continue
    lo, ss = cfg[name]
    h1, d1 = bars_for(path, kind)
    if name == "EURUSD": h1, d1 = q.despike(h1), q.despike(d1)
    L = legs_touch(h1, d1, kind, lo)
    for s in ss:
        bars, (tr, _) = L[s]
        for x in tr:
            t = bars[x["i"]]["t"]
            if t >= T0: allT.append((name, s, t, x["R"], bars[x["j"]]["t"]))
def st(xs, lab):
    if not xs: print(f"{lab:48s} n=0"); return
    R = [x[3] for x in xs]; g = sum(r for r in R if r > 0); l = -sum(r for r in R if r < 0)
    print(f"{lab:48s} n={len(R):4d} snittR={sum(R)/len(R):+.2f} vinst%={100*sum(r>0 for r in R)/len(R):3.0f} PF={g/max(l,1e-9):.2f} summaR={sum(R):+.1f}")
st(allT, "ALLA affärer 2020-26")
for b, a, lab in [(24*3600, 0, "öppnad 24 h FÖRE nyhet"), (6*3600, 0, "öppnad 6 h FÖRE nyhet"), (0, 6*3600, "öppnad 0-6 h EFTER nyhet"), (0, 24*3600, "öppnad 0-24 h EFTER nyhet")]:
    inn = [x for x in allT if near(x[2], b, a)]; out = [x for x in allT if not near(x[2], b, a)]
    st(inn, "  " + lab); st(out, "  övriga")
# öppen position som passerar en nyhet
thru = [x for x in allT if any(x[2] < e < x[4] for e in ev)]; no = [x for x in allT if not any(x[2] < e < x[4] for e in ev)]
st(thru, "  position öppen ÖVER minst en nyhet"); st(no, "  position utan nyhet under tiden")
for nm in ("GULD", "BTCUSD", "EURUSD"):
    xs = [x for x in allT if x[0] == nm]
    st([x for x in xs if near(x[2], 24*3600, 0)], f"  {nm} öppnad 24 h före"); st([x for x in xs if not near(x[2], 24*3600, 0)], f"  {nm} övriga")
