"""Nya idéer: 1) olja/naturgas (nytt tillgångsslag)  2) krypto-rotation (starkaste kryptot)  3) fler trendlängder."""
from lab import *
import csv, numpy as np
import test_nyheter as N
from engine import run
nf = lambda t, d, *a: not N.near(t, 24 * 3600, 24 * 3600)
W = {"GULD": dict(w={"TREND20": 0.0, "DIPP": 2.0}), "BTCUSD": dict(w={"DIPP": 2.0}), "EURUSD": dict(w={"DIPP": 2.0})}
C = portfolio(per=W, trend_kw=dict(filt=nf), dip_filt=nf); show("FÖRBÄTTRAD (nu)", C)

def merge(*Ps):
    Q = {"tr": [], "daily": {}}
    for P in Ps:
        Q["tr"] += P["tr"]
        for d, x in P["daily"].items(): Q["daily"][d] = Q["daily"].get(d, 0) + x
    return Q

print("\n-- 1) Olja och naturgas (dagsstängning, trend + momentum)")
def closes(fn):
    rows = [r for r in csv.DictReader(open(fn)) if r["Price"]]
    out = []; prev = None
    for r in rows:
        t = datetime.fromisoformat(r["Date"]).replace(tzinfo=timezone.utc).timestamp(); c = float(r["Price"])
        if c <= 0: continue
        o = prev if prev else c
        out.append({"t": t, "o": o, "h": max(o, c), "l": min(o, c), "c": c}); prev = c
    return out
COM = {}
for nm, fn in [("WTI", "ext/wti-daily.csv"), ("BRENT", "ext/brent-daily.csv"), ("NATGAS", "ext/natgas-daily.csv")]:
    d1 = [b for b in closes(fn) if b["t"] >= datetime(2010, 1, 1, tzinfo=timezone.utc).timestamp()]
    atr = q.wilder_atr(d1); K = dict(cost_pct=0.0006, swap=(0.05, 0.05))
    for lo in (True, False):
        Ps = []
        for k_, p, st, sn in q.DAILY_SLEEVES:
            f = (lambda i, d: d == 1) if lo else None
            tr, mt = run(d1, *q.daily_signals(d1, k_, p), atr, k=st, filt=f, bar_days=1.4, **K)
            Ps.append({"tr": [{"t": d1[t["i"]]["t"], "te": d1[t["j"]]["t"], "R": t["R"]} for t in tr], "daily": to_daily(d1, mt)})
        P = merge(*Ps); COM[(nm, lo)] = P
        show(f"  {nm} {'bara köp' if lo else 'båda riktn'} ensam", P)
show("  + WTI båda riktningar", merge(C, COM[("WTI", False)]))
show("  + WTI + NATGAS båda riktningar", merge(C, COM[("WTI", False)], COM[("NATGAS", False)]))
show("  + WTI + BRENT + NATGAS båda", merge(C, COM[("WTI", False)], COM[("BRENT", False)], COM[("NATGAS", False)]))

print("\n-- 2) Krypto-rotation: varje söndag köp det starkaste av BTC/ETH/SOL/XRP (28 d) om det är i upptrend")
for nm in ("ETHUSD", "SOLUSD", "XRPUSD"):
    if nm not in DATA: load(nm, "crypto")
D = {nm: {int(b["t"] // 86400): b for b in DATA[nm][1]} for nm in ("BTCUSD", "ETHUSD", "SOLUSD", "XRPUSD")}
ATR = {nm: dict(zip([int(b["t"] // 86400) for b in DATA[nm][1]], q.wilder_atr(DATA[nm][1]))) for nm in D}
def rotation(look=28, top=1, trend=120):
    daily = {}; tr = []; hold = {}
    days = range(int(T0 // 86400) - 10, int(T1 // 86400))
    for d in days:
        for nm, (unit, ep, e0) in list(hold.items()):
            if d in D[nm] and d - 1 in D[nm]:
                daily[d] = daily.get(d, 0) + (D[nm][d]["c"] - D[nm][d - 1]["c"]) * unit
        if datetime.fromtimestamp(d * 86400, timezone.utc).weekday() == 6:
            sc = []
            for nm in D:
                if d in D[nm] and d - look in D[nm] and d - trend in D[nm] and ATR[nm].get(d):
                    c = D[nm][d]["c"]
                    if c > D[nm][d - trend]["c"]:
                        sc.append((c / D[nm][d - look]["c"] - 1, nm))
            want = {nm for _, nm in sorted(sc, reverse=True)[:top]}
            for nm in list(hold):
                if nm not in want:
                    unit, ep, e0 = hold.pop(nm); c = D[nm][d]["c"]
                    cost = 0.0015 * c * unit; daily[d] = daily.get(d, 0) - cost
                    tr.append({"t": e0 * 86400, "te": d * 86400, "R": (c - ep) * unit - 2 * cost})
            for nm in want:
                if nm not in hold:
                    c = D[nm][d]["c"]; unit = 1 / (2 * ATR[nm][d]); hold[nm] = (unit, c, d)
                    daily[d] = daily.get(d, 0) - 0.0015 * c * unit
    return {"tr": tr, "daily": daily}
for look in (14, 28, 56):
    for top in (1, 2):
        R_ = rotation(look, top); show(f"  rotation {look} d, topp {top} ensam", R_)
show("  + rotation 28 d topp 1", merge(C, rotation(28, 1)))

print("\n-- 3) Fler trendlängder på BTC och guld (10 och 100 dagar)")
for p in (10, 100):
    Ps = []
    for nm in ("GULD", "BTCUSD"):
        h1, d1 = DATA[nm]; K = COSTS[CFG[nm][0]]; bd = 1.0 if nm == "BTCUSD" else 1.4
        ctx = map_hours(h1, d1, day_levels(d1, "DON", p)); tr, dl = trend_run(h1, ctx, 2.0, True, K, bd, filt=nf)
        Ps.append({"tr": tr, "daily": dl})
    X = merge(*Ps); show(f"  TREND{p} ensam (guld+BTC)", X); show(f"  + TREND{p}", merge(C, X))
