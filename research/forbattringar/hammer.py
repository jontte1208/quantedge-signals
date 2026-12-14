from lab import *
import numpy as np
for nm, kind in [("GULD", "gold"), ("BTCUSD", "crypto"), ("ETHUSD", "crypto"), ("SOLUSD", "crypto"), ("XRPUSD", "crypto"), ("EURUSD", "fx")]:
    if nm not in DATA: load(nm, kind)
    h1, d1 = DATA[nm]; K = COSTS[kind]; bars = d1; atr = q.wilder_atr(bars); c = [b["c"] for b in bars]
    body = lambda i: bars[i]["c"] - bars[i]["o"]; rng = lambda i: bars[i]["h"] - bars[i]["l"] or 1e-12
    ham = lambda i: (min(bars[i]["o"], bars[i]["c"]) - bars[i]["l"]) > 2 * abs(body(i)) and (bars[i]["h"] - max(bars[i]["o"], bars[i]["c"])) < 0.3 * rng(i) and rng(i) > 0.8 * atr[i]
    res = {"1:a": [], "2:a": [], "bas1": [], "bas2": []}
    for i in range(200, len(bars) - 6):
        if bars[i]["t"] < T0 or not atr[i] or c[i] <= c[i - 120]: continue
        # affär: köp nästa öppning, stop 1 ATR under hammarens botten, sälj efter 5 dagar
        ep = bars[i + 1]["o"]; stop = bars[i]["l"] - 0.5 * atr[i]; dist = ep - stop
        if dist <= 0: continue
        px = None
        for j in range(i + 1, i + 6):
            if bars[j]["l"] <= stop: px = min(bars[j]["o"], stop); break
        px = px if px is not None else bars[i + 5]["c"]
        R = (px - ep) / dist - K["cost_pct"] * ep / dist
        half = "1:a" if bars[i]["t"] < MID else "2:a"
        res["bas" + half[0]].append(R)
        if ham(i): res[half].append(R)
    f = lambda x: f"n={len(x):3d} snittR={np.mean(x):+.2f}" if x else "n=0"
    print(f"{nm:7s} hammare 2020-23: {f(res['1:a'])} | 2023-26: {f(res['2:a'])}   (alla dagar i upptrend: {np.mean(res['bas1']):+.2f} / {np.mean(res['bas2']):+.2f})")
