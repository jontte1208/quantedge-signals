from lab import *
import statistics as S2, news as N
def trailing_factor(P, look=60, lo=0.5, hi=2.0, scale=0.6):
    days = sorted(P["daily"]); d0, d1_ = days[0], days[-1]; v = [P["daily"].get(d, 0) for d in range(d0, d1_ + 1)]
    tgt = S2.pstdev([x for x in v if x]); F = {}
    for i in range(d0, d1_ + 2):
        k = i - d0; w = v[max(0, k - look):k]
        sd = S2.pstdev(w) if len(w) > 10 and S2.pstdev(w) > 0 else tgt
        F[i] = min(hi, max(lo, tgt / sd * scale))
    return F
def entry_scaled(P, F):
    """Varje affär får lot-faktorn som gällde dagen den öppnades (ingen ändring av öppna affärer)."""
    Q = {"tr": [], "daily": {}, "parts": {}}
    for key, (tr, dl) in P["parts"].items():
        tr = sorted(tr, key=lambda t: t["t"]); j = 0
        for d, x in sorted(dl.items()):
            ts = d * 86400
            while j < len(tr) - 1 and tr[j]["te"] < ts: j += 1
            f = F.get(int(tr[j]["t"] // 86400), 1.0) if tr else 1.0
            Q["daily"][d] = Q["daily"].get(d, 0) + x * f
        for t in tr:
            t2 = dict(t); t2["R"] = t["R"] * F.get(int(t["t"] // 86400), 1.0); Q["tr"].append(t2)
    return Q
B = portfolio(); show("BASLINJE", B)
for look in (30, 60, 120):
    show(f"  voltarget vid ENTRY {look} d", entry_scaled(B, trailing_factor(B, look)))
# enklare live-variant: faktor från antal öppna affärer
def open_count_factor(P):
    F = {}
    tr = P["tr"]
    for d in range(int(T0 // 86400) - 400, int(T1 // 86400) + 2):
        ts = d * 86400; n = sum(1 for t in tr if t["t"] < ts <= t["te"])
        F[d] = min(1.5, 1.5 / math.sqrt(1 + n))
    return F
show("  lot ~ 1/sqrt(1+öppna affärer)", entry_scaled(B, open_count_factor(B)))
print("\n-- kombination")
nf = lambda t, d, *a: not N.near(t, 24 * 3600, 24 * 3600)
C = portfolio(per={"GULD": dict(w={"TREND20": 0.0, "DIPP": 2.0}), "BTCUSD": dict(w={"DIPP": 2.0}), "EURUSD": dict(w={"DIPP": 2.0})},
              trend_kw=dict(filt=nf), dip_filt=nf)
show("  utan guld T20 + DIPP x2 + nyhetsfilter", C)
show("   + voltarget vid entry 60 d", entry_scaled(C, trailing_factor(C, 60)))
