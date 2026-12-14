from lab import *
import test_nyheter as N
from run5 import grow
nf = lambda t, d, *a: not N.near(t, 24 * 3600, 24 * 3600)
W = {"GULD": dict(w={"TREND20": 0.0, "DIPP": 2.0}), "BTCUSD": dict(w={"DIPP": 2.0}), "EURUSD": dict(w={"DIPP": 2.0})}
ALL4 = ["TREND20", "TREND55", "MOMENTUM", "DIPP"]
C = portfolio(per=W, trend_kw=dict(filt=nf), dip_filt=nf); show("FÖRBÄTTRAD (nu)", C)
for alts in (["ETHUSD"], ["SOLUSD"], ["XRPUSD"], ["ETHUSD", "SOLUSD", "XRPUSD"]):
    ex = {a: ("crypto", True, ALL4) for a in alts}; per = dict(W); per.update({a: dict(w={"DIPP": 2.0}) for a in alts})
    P = portfolio(per=per, extra=ex, trend_kw=dict(filt=nf), dip_filt=nf); show("  + " + "+".join(alts), P)
    if len(alts) == 3:
        # alla kryptos delar på risken: varje krypto halv vikt
        per2 = dict(W); per2["BTCUSD"] = dict(w={"TREND20": .5, "TREND55": .5, "MOMENTUM": .5, "DIPP": 1.0})
        per2.update({a: dict(w={"TREND20": .5, "TREND55": .5, "MOMENTUM": .5, "DIPP": 1.0}) for a in alts})
        P2 = portfolio(per=per2, extra=ex, trend_kw=dict(filt=nf), dip_filt=nf); show("  + alla tre, krypto halv risk", P2)
        for r in (0.0075, 0.01):
            c, dd = grow(C, lambda nm, s: r * (2 if s == "DIPP" else 1) * (0 if nm == "GULD" and s == "TREND20" else 1))
            c2, dd2 = grow(P2, lambda nm, s: r * ({"DIPP": 2}.get(s, 1)) * (0.5 if nm != "GULD" and nm != "EURUSD" else 1) * (0 if nm == "GULD" and s == "TREND20" else 1))
            print(f"    {r*100:.2f} %: nu {c*100:+.1f} %/år ned {dd*100:.0f} % | med 3 kryptos (halv risk) {c2*100:+.1f} %/år ned {dd2*100:.0f} %")
