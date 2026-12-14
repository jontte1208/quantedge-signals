"""Testbänk: dagens bot (baslinje) mot förbättringsförslag. Alla affärer i R, MT5-liknande kostnader."""
import sys; sys.argv = ["x"]
from test_direkt_signaler import *
from engine import run
from datetime import datetime, timezone
import math, statistics as S

T0 = datetime(2020, 1, 1, tzinfo=timezone.utc).timestamp()
MID = datetime(2023, 4, 1, tzinfo=timezone.utc).timestamp()
T1 = datetime(2026, 12, 14, tzinfo=timezone.utc).timestamp()
CFG = {"GULD": ("gold", True, ["TREND20", "TREND55", "MOMENTUM", "DIPP"]),
       "BTCUSD": ("crypto", True, ["TREND20", "TREND55", "MOMENTUM", "DIPP"]),
       "EURUSD": ("fx", False, ["DIPP"])}
PATH = {n: p for n, p, k in MARKETS}
DATA = {}
for nm in CFG:
    h1, d1 = bars_for(PATH[nm], CFG[nm][0])
    if nm == "EURUSD": h1, d1 = q.despike(h1), q.despike(d1)
    DATA[nm] = (h1, d1)


def trend_run(h1, ctx, k, long_only, K, bd, exit_mode="don", ch=3.0, pyr=0, step=1.0, filt=None, risk_w=1.0):
    """Direktmodell för trend med valbar utgång och pyramidering. Returnerar (affärer, daglig R-förändring)."""
    trades = []; d = 0; units = []; stop = 0; dist = 0; ext = 0; atr0 = 0; daily = {}
    sw = lambda: (K["swap"][0] if d == 1 else K["swap"][1]) * bd / 24 / 365
    def add(t, v): day = int(t // 86400); daily[day] = daily.get(day, 0) + v * risk_w
    def close_all(i, px, why):
        nonlocal d
        for u in units:
            add(h1[i]["t"], d * (px - u["m"]) / dist - u["c"] / 2 / dist)
            R = (px - u["ep"]) * d / dist - u["c"] / dist - u["sw"]
            trades.append({"t": h1[u["i"]]["t"], "te": h1[i]["t"], "R": R * risk_w, "why": why, "d": d})
        units.clear(); d = 0
    def open_unit(i, fill):
        c0 = K["cost_pct"] * fill; units.append({"ep": fill, "c": c0, "i": i, "m": fill, "sw": 0.0}); add(h1[i]["t"], -c0 / 2 / dist)
    for i in range(1, len(h1)):
        b, x = h1[i], ctx[i]
        if x is None: continue
        if d:
            if (d == 1 and b["l"] <= stop) or (d == -1 and b["h"] >= stop):
                close_all(i, min(b["o"], stop) if d == 1 else max(b["o"], stop), "stop"); continue
            if exit_mode in ("don", "both") and ((d == 1 and b["l"] <= x["xlo"]) or (d == -1 and b["h"] >= x["xhi"])):
                close_all(i, min(b["o"], x["xlo"]) if d == 1 else max(b["o"], x["xhi"]), "exit"); continue
            if pyr and len(units) <= pyr:
                lvl = units[-1]["ep"] + d * step * atr0
                if (d == 1 and b["h"] >= lvl) or (d == -1 and b["l"] <= lvl):
                    fill = max(b["o"], lvl) if d == 1 else min(b["o"], lvl)
                    open_unit(i, fill)
                    ns = fill - d * k * atr0
                    stop = max(stop, ns) if d == 1 else min(stop, ns)
            ext = max(ext, b["h"]) if d == 1 else min(ext, b["l"])
            if exit_mode in ("chand", "both"):
                cs = ext - d * ch * x["atr"]; stop = max(stop, cs) if d == 1 else min(stop, cs)
            for u in units:
                s_ = sw() * b["c"] / dist
                add(b["t"], d * (b["c"] - u["m"]) / dist - s_); u["m"] = b["c"]; u["sw"] += s_
            continue
        nd = 1 if b["h"] >= x["hi"] else (-1 if b["l"] <= x["lo"] and not long_only else 0)
        if nd and (filt is None or filt(b["t"], nd)):
            fill = max(b["o"], x["hi"]) if nd == 1 else min(b["o"], x["lo"])
            d, atr0 = nd, x["atr"]; dist = k * atr0; stop = fill - d * dist; ext = fill
            open_unit(i, fill)
            if (d == 1 and b["l"] <= stop) or (d == -1 and b["h"] >= stop):
                close_all(i, stop, "stop"); continue
            for u in units:
                add(b["t"], d * (b["c"] - u["m"]) / dist); u["m"] = b["c"]
    return trades, daily


def to_daily(bars, mtm):
    out = {}
    for b, v in zip(bars, mtm):
        if v: day = int(b["t"] // 86400); out[day] = out.get(day, 0) + v
    return out


def sleeves(nm, cfg=CFG, w=None, trend_kw=None, dip_k=None, dip_look=None, dip_stop=None, dip_filt=None, mom_kw=None, short=None, sl=None):
    kind, lo, ss = cfg[nm]; h1, d1 = DATA[nm]; K = COSTS[kind]; bd = 1.0 if kind == "crypto" else 1.4
    lo_ = lo if short is None else not short
    out = {}
    for s in (sl or ss):
        if s in ("TREND20", "TREND55"):
            p = 20 if s == "TREND20" else 55
            ctx = map_hours(h1, d1, day_levels(d1, "DON", p))
            tk = dict(trend_kw or {}); kk = tk.pop("k", 2.0)
            out[s] = trend_run(h1, ctx, kk, lo_, K, bd, **tk)
        elif s == "MOMENTUM":
            f = (lambda i, d: d == 1) if lo_ else None
            mk = mom_kw or {}
            tr, mt = run(d1, *q.daily_signals(d1, "MOM", mk.get("p", 120)), q.wilder_atr(d1), k=mk.get("k", 5.0), filt=f,
                        bar_days=bd, trail=mk.get("trail"), **K)
            out[s] = ([{"t": d1[t["i"]]["t"], "te": d1[t["j"]]["t"], "R": t["R"]} for t in tr], to_daily(d1, mt))
        elif s == "DIPP":
            old = (q.DIP_K, q.DIP_LOOK, q.DIP_STOP)
            q.DIP_K = dip_k or old[0]; q.DIP_LOOK = dip_look or old[1]; q.DIP_STOP = dip_stop or old[2]
            ctx = q.dip_context(h1, d1); hatr = [x["atr"] if x else None for x in ctx]
            lo_d = cfg[nm][1]
            f0 = (lambda i, d: d == 1) if lo_d else (lambda i, d: True)
            f = f0 if dip_filt is None else (lambda i, d: f0(i, d) and dip_filt(h1[i]["t"], d, h1, i))
            tr, mt = run(h1, *q.dip_signals(h1, ctx), hatr, k=q.DIP_STOP, filt=f, bar_days=bd / 24, **K)
            q.DIP_K, q.DIP_LOOK, q.DIP_STOP = old
            out[s] = ([{"t": h1[t["i"]]["t"], "te": h1[t["j"]]["t"], "R": t["R"]} for t in tr], to_daily(h1, mt))
    return out


def stats(P, t0=T0, t1=T1):
    tr = [t for t in P["tr"] if t0 <= t["t"] < t1]
    d0, d1_ = int(t0 // 86400), int(t1 // 86400)
    v = [P["daily"].get(d, 0) for d in range(d0, d1_)]
    yrs = (t1 - t0) / (365.25 * 86400)
    R = [t["R"] for t in tr]; gp = sum(r for r in R if r > 0); gl = -sum(r for r in R if r < 0)
    eq = pk = dd = 0
    for x in v: eq += x; pk = max(pk, eq); dd = max(dd, pk - eq)
    sh = S.mean(v) / S.pstdev(v) * math.sqrt(365) if S.pstdev(v) else 0
    return dict(n=len(R) / yrs, PF=gp / gl if gl else 99, Ryr=sum(v) / yrs, DD=dd, Sh=sh, MAR=(sum(v) / yrs) / dd if dd else 99)


def show(lab, tr, base=None):
    a, i, o = stats(tr), stats(tr, T0, MID), stats(tr, MID, T1)
    print(f"{lab:44s} PF={a['PF']:4.2f} R/år={a['Ryr']:+6.1f} DD={a['DD']:5.1f} R/DD={a['MAR']:4.2f} Sh={a['Sh']:4.2f} n/år={a['n']:5.1f} | halvor Sh {i['Sh']:4.2f}/{o['Sh']:4.2f} R/år {i['Ryr']:+5.1f}/{o['Ryr']:+5.1f}")
    return a


def portfolio(**kw):
    P = {"tr": [], "daily": {}, "parts": {}}
    per = kw.pop("per", {}); only = kw.pop("only", None); extra = kw.pop("extra", {})
    cfg = dict(CFG); cfg.update(extra)
    for nm in cfg:
        if only and nm not in only: continue
        if nm not in DATA: load(nm, cfg[nm][0])
        k2 = dict(kw); k2.update(per.get(nm, {}))
        for s, (tr, dl) in sleeves(nm, cfg=cfg, **k2).items():
            w = k2.get("w", {}).get(s, 1.0) if "w" in k2 else 1.0
            for t in tr: t["m"] = nm; t["s"] = s; t["R"] *= w
            P["tr"] += tr; P["parts"][(nm, s)] = (tr, {d: x * w for d, x in dl.items()})
            for d, x in dl.items(): P["daily"][d] = P["daily"].get(d, 0) + x * w
    return P


def part(P, nm, s):
    tr, dl = P["parts"][(nm, s)]; return {"tr": tr, "daily": dl}


def load(nm, kind):
    h1, d1 = bars_for(PATH.get(nm, f"raw/{nm}_all.json"), kind); DATA[nm] = (h1, d1)
