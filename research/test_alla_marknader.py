"""Testar botens exakta signaler (qe_signals) på alla marknader med MT5-liknande kostnader."""
import json, math, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
import qe_signals as q
from engine import run, daily
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
COSTS = {"gold": dict(cost_pct=0.0002, swap=(0.06, 0.02)),
         "fx": dict(cost_pct=0.00015, swap=(0.02, 0.02)),
         "crypto": dict(cost_pct=0.0015, swap=(0.15, 0.15))}
MARKETS = [("GULD", "raw/PAXGUSD_all.json", "gold"), ("BTCUSD", "raw/BTCUSD_all.json", "crypto"),
           ("ETHUSD", "raw/ETHUSD_all.json", "crypto"), ("EURUSD", "raw/EURUSD_BN_all.json", "fx"),
           ("GBPUSD", "raw/GBPUSD_BN_all.json", "fx"), ("AUDUSD(bn)", "raw/AUDUSD_BN_all.json", "fx"),
           ("USDJPY", "raw/USDJPY_all.json", "fx"), ("AUDUSD", "raw/AUDUSD_all.json", "fx"),
           ("USDCHF", "raw/USDCHF_all.json", "fx"), ("USDCAD", "raw/USDCAD_all.json", "fx")]


def wd(t): return datetime.fromtimestamp(t, timezone.utc).weekday()


def bars_for(path, kind):
    rows = json.load(open(os.path.join(HERE, path)))
    h1 = [{"t": r[0], "o": r[1], "h": r[2], "l": r[3], "c": r[4]} for r in sorted(rows)]
    if kind != "crypto": h1 = [b for b in h1 if wd(b["t"]) < 5]
    d1, cur = [], None
    for b in h1:
        day = b["t"] - b["t"] % 86400
        if cur and cur["t"] == day:
            cur["h"] = max(cur["h"], b["h"]); cur["l"] = min(cur["l"], b["l"]); cur["c"] = b["c"]
        else:
            cur = dict(b, t=day); d1.append(cur)
    return h1, d1


def legs(h1, d1, kind, long_only):
    K = COSTS[kind]; f = (lambda i, d: d == 1) if long_only else None
    bd = 1.0 if kind == "crypto" else 1.4
    datr = q.wilder_atr(d1); out = {}
    for k_, p, st, nm in q.DAILY_SLEEVES:
        out[nm] = (d1, run(d1, *q.daily_signals(d1, k_, p), datr, k=st, filt=f, bar_days=bd, **K))
    ctx = q.dip_context(h1, d1); hatr = [x["atr"] if x else None for x in ctx]
    out["DIPP"] = (h1, run(h1, *q.dip_signals(h1, ctx), hatr, k=q.DIP_STOP, filt=f, bar_days=bd / 24, **K))
    return out


def summ(L, names, t0=None, t1=None):
    D = [daily(*[L[n][0], L[n][1][1]]) for n in names]
    days = sorted(set().union(*D))
    days = [d for d in days if (t0 is None or d * 86400 >= t0) and (t1 is None or d * 86400 < t1)]
    if len(days) < 30: return None
    v = [sum(x.get(d, 0) for x in D) for d in days]
    yrs = (days[-1] - days[0]) / 365.25
    m = sum(v) / len(v); sd = (sum((x - m) ** 2 for x in v) / len(v)) ** .5
    eq = pk = dd = 0
    for x in v: eq += x; pk = max(pk, eq); dd = max(dd, pk - eq)
    tr = [t for n in names for t in L[n][1][0]
          if (t0 is None or L[n][0][t["j"]]["t"] >= t0) and (t1 is None or L[n][0][t["i"]]["t"] < t1)]
    gp = sum(t["R"] for t in tr if t["R"] > 0); gl = -sum(t["R"] for t in tr if t["R"] < 0)
    return {"n/yr": len(tr) / yrs, "win": sum(t["R"] > 0 for t in tr) / max(1, len(tr)), "PF": gp / gl if gl else 99,
            "R/yr": sum(v) / yrs, "DD": dd, "Sh": m / sd * math.sqrt(365) if sd else 0}


def yearly(L, names):
    ys = {}
    for n in names:
        b, (tr, m) = L[n]
        for bar, x in zip(b, m):
            y = datetime.fromtimestamp(bar["t"], timezone.utc).year; ys[y] = ys.get(y, 0) + x
    return " ".join(f"{str(y)[2:]}:{v:+.0f}" for y, v in sorted(ys.items()))


def fmt(s): return "-" if s is None else f"PF={s['PF']:4.2f} R/år={s['R/yr']:+5.1f} DD={s['DD']:4.1f} Sh={s['Sh']:+.2f} n/år={s['n/yr']:4.1f}"


if __name__ == "__main__":
    only = sys.argv[1:]
    for name, path, kind in MARKETS:
        if only and name not in only: continue
        if not os.path.exists(os.path.join(HERE, path)): print(name, "– ingen data än"); continue
        h1, d1 = bars_for(path, kind)
        mid = d1[len(d1) // 2]["t"]
        print(f"\n=== {name} ({kind}) {datetime.fromtimestamp(d1[0]['t'], timezone.utc):%Y-%m}–{datetime.fromtimestamp(d1[-1]['t'], timezone.utc):%Y-%m}, {len(h1)} timmar")
        for lo in (True, False):
            L = legs(h1, d1, kind, lo); tag = "bara köp " if lo else "båda riktn"
            for nm in list(L) + ["ALLA"]:
                names = list(L) if nm == "ALLA" else [nm]
                a, i, o = summ(L, names), summ(L, names, None, mid), summ(L, names, mid, None)
                print(f"  {tag} {nm:9s} {fmt(a)} | 1:a halvan PF={i['PF'] if i else 0:.2f} 2:a PF={o['PF'] if o else 0:.2f} | {yearly(L, names) if nm == 'ALLA' else ''}")
