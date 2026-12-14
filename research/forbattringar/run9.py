exec(open("run8.py").read().split("ROT = rotation")[0].replace('show(f"  TREND10 {nm} ensam", T10[nm])', 'pass'))
ROT = rotation(28, 1)
ALL4 = ["TREND20", "TREND55", "MOMENTUM", "DIPP"]; alts = ["ETHUSD", "SOLUSD", "XRPUSD"]
ex = {a: ("crypto", True, ALL4) for a in alts}
per2 = dict(W); per2["BTCUSD"] = dict(w={"TREND20": .5, "TREND55": .5, "MOMENTUM": .5, "DIPP": 1.0})
per2.update({a: dict(w={"TREND20": .5, "TREND55": .5, "MOMENTUM": .5, "DIPP": 1.0}) for a in alts})
P2 = portfolio(per=per2, extra=ex, trend_kw=dict(filt=nf), dip_filt=nf)
T10h = {"tr": [dict(t, R=t["R"] * .5) for t in T10["BTCUSD"]["tr"]], "daily": {d: x * .5 for d, x in T10["BTCUSD"]["daily"].items()}}
ALL = merge(P2, ROT, T10h)
show("ALLT: +3 kryptos (halv risk) + rotation + TREND10", ALL)
for r in (0.005, 0.0075, 0.01):
    c, dd = g(ALL, r); print(f"   {r*100:.2f} % risk: {c:+.1f} %/år, största nedgång {dd:.0f} %")
