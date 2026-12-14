from lab import *
import test_nyheter as N
def grow(P, risk_by, t0=T0):
    eq = pk = 1.0; dd = 0
    for d in range(int(t0 // 86400), int(T1 // 86400)):
        r = sum(dl.get(d, 0) * risk_by(nm, s) for (nm, s), (tr, dl) in P["parts"].items())
        eq *= 1 + r; pk = max(pk, eq); dd = max(dd, 1 - eq / pk)
    yrs = (T1 - t0) / (365.25 * 86400); return eq ** (1 / yrs) - 1, dd
B = portfolio()
nf = lambda t, d, *a: not N.near(t, 24 * 3600, 24 * 3600)
C = portfolio(per={"GULD": dict(w={"TREND20": 0.0, "DIPP": 2.0}), "BTCUSD": dict(w={"DIPP": 2.0}), "EURUSD": dict(w={"DIPP": 2.0})},
              trend_kw=dict(filt=nf), dip_filt=nf)
sub = lambda nm, s: (nm == "BTCUSD" and s in ("TREND20", "TREND55", "DIPP")) or nm == "EURUSD"
S_ = {"tr": [t for t in B["tr"] if sub(t["m"], t["s"])], "parts": {k: v for k, v in B["parts"].items() if sub(*k)}}
S_["daily"] = {}
for (tr, dl) in S_["parts"].values():
    for d, x in dl.items(): S_["daily"][d] = S_["daily"].get(d, 0) + x
show("Med 45 €: bara BTC trend/dipp + EURUSD", S_)
show("Dagens bot, alla signaler", B)
show("Förbättrad (alla signaler)", C)
print()
r45 = lambda nm, s: (0.015 if nm == "BTCUSD" else 0.009) if sub(nm, s) else 0
c, dd = grow(B, r45); print(f"45 € (lot-gränser, BTC ~1,5 % risk):            {c*100:+5.1f} %/år, största nedgång {dd*100:4.1f} %")
for r in (0.005, 0.0075, 0.01):
    c, dd = grow(B, lambda nm, s: r); c2, dd2 = grow(C, lambda nm, s: r * (1 if True else 1))
    print(f"alla signaler {r*100:.2f} % risk:  dagens {c*100:+5.1f} %/år (ned {dd*100:4.1f} %) | förbättrad {c2*100:+5.1f} %/år (ned {dd2*100:4.1f} %)")
