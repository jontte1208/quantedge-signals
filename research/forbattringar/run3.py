from lab import *
B = portfolio(); show("BASLINJE", B)
print("\n-- Fler marknader (samma regler)")
ALL4 = ["TREND20", "TREND55", "MOMENTUM", "DIPP"]; TR3 = ["TREND20", "TREND55", "MOMENTUM"]
for nm in ["ETHUSD", "SOLUSD", "XRPUSD", "LTCUSD"]:
    if not os.path.exists(f"raw/{nm}_all.json"): print("  ", nm, "ingen data"); continue
    show(f"  {nm} ensam (trend+mom)", portfolio(only=[nm], extra={nm: ("crypto", True, TR3)}))
    show(f"  + {nm} (trend+mom)", portfolio(extra={nm: ("crypto", True, TR3)}))
print("\n-- Riskfördelning")
show("  utan guld TREND20", portfolio(per={"GULD": dict(w={"TREND20": 0.0})}))
show("  utan alla DIPP", portfolio(w={"DIPP": 0.0}))
show("  DIPP dubbel vikt", portfolio(w={"DIPP": 2.0}))
show("  BTC halv vikt", portfolio(per={"BTCUSD": dict(w={s: 0.5 for s in ALL4})}))
show("  guld dubbel vikt", portfolio(per={"GULD": dict(w={s: 2.0 for s in ALL4})}))
print("\n-- Volatilitetsstyrd risk (mindre risk när portföljen svänger mycket)")
import statistics as S2
def voltarget(P, look=60, lo=0.5, hi=2.0):
    days = sorted(P["daily"]); d0, d1_ = days[0], days[-1]; v = [P["daily"].get(d, 0) for d in range(d0, d1_ + 1)]
    tgt = S2.pstdev([x for x in v if x]) ; out = {}
    for i in range(d0, d1_ + 1):
        k = i - d0; w = v[max(0, k - look):k]
        sd = S2.pstdev(w) if len(w) > 10 and S2.pstdev(w) > 0 else tgt
        out[i] = v[k] * min(hi, max(lo, tgt / sd * 0.6))
    Q = dict(P); Q["daily"] = out; return Q
for look in (30, 60, 120):
    show(f"  voltarget {look} dagar", voltarget(B, look))
