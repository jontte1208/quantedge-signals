"""Dagtrading-strategier på timdata, MT5-liknande kostnader. Signal vid timstängning, affär nästa timmes öppning."""
from lab import *
from engine import run
def hour(t): return datetime.fromtimestamp(t, timezone.utc).hour
def rsi(c, n=2):
    out = [None] * len(c); up = dn = 0
    for i in range(1, len(c)):
        ch = c[i] - c[i - 1]; u, d = max(ch, 0), max(-ch, 0)
        up = (up * (n - 1) + u) / n; dn = (dn * (n - 1) + d) / n
        if i > n: out[i] = 100 if dn == 0 else 100 - 100 / (1 + up / dn)
    return out
def strategies(h1, d1, lo):
    n = len(h1); c = [b["c"] for b in h1]; ctx = q.dip_context(h1, d1); hatr = q.wilder_atr(h1)
    tr = [x["trend"] if x else 0 for x in ctx]; R = rsi(c, 2); out = {}
    # 1 RSI(2) i trendens riktning (Connors-stil)
    e = [0] * n; xl = [False] * n; xs = [False] * n
    for i in range(n):
        if R[i] is None: continue
        if tr[i] == 1 and R[i] < 10: e[i] = 1
        if tr[i] == -1 and R[i] > 90: e[i] = -1
        xl[i] = R[i] > 70; xs[i] = R[i] < 30
    out["RSI2 i trend"] = (e, xl, xs, dict(k=2.0, max_bars=24))
    # 2 24h-utbrott i trendens riktning
    e = [0] * n; xl = [False] * n; xs = [False] * n
    for i in range(24, n):
        hi = max(b["h"] for b in h1[i - 24:i]); lo_ = min(b["l"] for b in h1[i - 24:i])
        if tr[i] == 1 and c[i] > hi: e[i] = 1
        if tr[i] == -1 and c[i] < lo_: e[i] = -1
        xl[i] = c[i] < min(b["l"] for b in h1[i - 12:i]); xs[i] = c[i] > max(b["h"] for b in h1[i - 12:i])
    out["24h-utbrott i trend"] = (e, xl, xs, dict(k=2.0))
    # 3 London-öppning: utbrott ur 07-08 UTC-intervallet i trendens riktning, ut kl 20
    e = [0] * n; xl = [False] * n; xs = [False] * n; rng = None
    for i in range(n):
        hr = hour(h1[i]["t"])
        if hr == 7: rng = (h1[i]["h"], h1[i]["l"])
        if rng and 8 <= hr < 16:
            if tr[i] == 1 and c[i] > rng[0]: e[i] = 1; rng = None
            elif tr[i] == -1 and c[i] < rng[1]: e[i] = -1; rng = None
        xl[i] = xs[i] = hr >= 20
    out["London-utbrott"] = (e, xl, xs, dict(k=1.5))
    # 4 NY-öppning (13-14 UTC) utbrott i trend, ut kl 20
    e = [0] * n; xl = [False] * n; xs = [False] * n; rng = None
    for i in range(n):
        hr = hour(h1[i]["t"])
        if hr == 13: rng = (h1[i]["h"], h1[i]["l"])
        if rng and 14 <= hr < 18:
            if tr[i] == 1 and c[i] > rng[0]: e[i] = 1; rng = None
            elif tr[i] == -1 and c[i] < rng[1]: e[i] = -1; rng = None
        xl[i] = xs[i] = hr >= 20
    out["NY-utbrott"] = (e, xl, xs, dict(k=1.5))
    # 5 Intradagsmomentum: dagens rörelse 00-12 UTC > 1 tim-ATR*3 i trendens riktning -> följ till 22
    e = [0] * n; xl = [False] * n; xs = [False] * n; op = None
    for i in range(n):
        hr = hour(h1[i]["t"])
        if hr == 0: op = h1[i]["o"]
        if hr == 12 and op and hatr[i]:
            mv = c[i] - op
            if tr[i] == 1 and mv > 3 * hatr[i]: e[i] = 1
            if tr[i] == -1 and mv < -3 * hatr[i]: e[i] = -1
        xl[i] = xs[i] = hr >= 22
    out["Intradagsmomentum"] = (e, xl, xs, dict(k=2.0))
    return out, hatr
MK = [("GULD", "gold", True), ("BTCUSD", "crypto", True), ("EURUSD", "fx", False), ("ETHUSD", "crypto", True),
      ("SOLUSD", "crypto", True), ("XRPUSD", "crypto", True)]
tot = {}
for nm, kind, lo in MK:
    if nm not in DATA: load(nm, kind)
    h1, d1 = DATA[nm]; K = COSTS[kind]; bd = (1.0 if kind == "crypto" else 1.4) / 24
    S_, hatr = strategies(h1, d1, lo)
    print(f"\n=== {nm}")
    for sn, (e, xl, xs, kw) in S_.items():
        for both in ((False, True) if not lo else (False,)):
            f = (lambda i, d: d == 1) if (lo and not both) else None
            trs, mt = run(h1, e, xl, xs, hatr, filt=f, bar_days=bd, **kw, **K)
            P = {"tr": [{"t": h1[t["i"]]["t"], "te": h1[t["j"]]["t"], "R": t["R"]} for t in trs], "daily": to_daily(h1, mt)}
            if not [t for t in P["tr"] if t["t"] >= T0]: continue
            a = show(f"  {sn}", P)
            tot.setdefault(sn, []).append(P)
print("\n=== ALLA MARKNADER TILLSAMMANS")
for sn, Ps in tot.items():
    P = {"tr": sum((p["tr"] for p in Ps), []), "daily": {}}
    for p in Ps:
        for d, x in p["daily"].items(): P["daily"][d] = P["daily"].get(d, 0) + x
    show(f"  {sn}", P)
