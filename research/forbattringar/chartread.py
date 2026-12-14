"""Kan man 'läsa grafen' bättre? 1) candlestick-mönster  2) AI-modell (gradient boosting), walk-forward."""
from lab import *
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
MK = [("GULD", "gold"), ("BTCUSD", "crypto"), ("EURUSD", "fx"), ("ETHUSD", "crypto")]

def fwd_stats(lab, idx, bars, atr, H, cost_pct, d=1):
    r = [d * (bars[i + H]["c"] - bars[i + 1]["o"]) / atr[i] for i in idx if i + H < len(bars) and atr[i]]
    c = [cost_pct * bars[i]["c"] / atr[i] for i in idx if i + H < len(bars) and atr[i]]
    if not r: return
    net = [a - b for a, b in zip(r, c)]
    print(f"    {lab:34s} n={len(r):6d} snitt={np.mean(r):+.3f} ATR  efter kostnad={np.mean(net):+.3f}  träff%={100*np.mean([x>0 for x in net]):4.1f}")

print("=== 1) CANDLESTICK-MÖNSTER (köp i upptrend / sälj i nedtrend), framåtrörelse i ATR")
for nm, kind in MK:
    if nm not in DATA: load(nm, kind)
    h1, d1 = DATA[nm]; K = COSTS[kind]
    for tf, bars, H in (("dag", d1, 5), ("timme", h1, 8)):
        atr = q.wilder_atr(bars); c = [b["c"] for b in bars]
        st = [i for i in range(200, len(bars) - H) if bars[i]["t"] >= T0 and atr[i]]
        up = lambda i: c[i] > c[i - 120 if tf == "dag" else i - 120 * 24 // 1] if (i >= 120) else False
        up = (lambda i: c[i] > c[i - 120]) if tf == "dag" else (lambda i: c[i] > c[max(0, i - 2880)])
        body = lambda i: bars[i]["c"] - bars[i]["o"]
        rng = lambda i: bars[i]["h"] - bars[i]["l"] or 1e-12
        pats = {
            "bullish engulfing": lambda i: body(i - 1) < 0 and body(i) > 0 and bars[i]["c"] > bars[i - 1]["o"] and bars[i]["o"] < bars[i - 1]["c"],
            "hammare": lambda i: (min(bars[i]["o"], bars[i]["c"]) - bars[i]["l"]) > 2 * abs(body(i)) and (bars[i]["h"] - max(bars[i]["o"], bars[i]["c"])) < 0.3 * rng(i) and rng(i) > 0.8 * atr[i],
            "morgonstjärna": lambda i: body(i - 2) < -0.6 * atr[i] and abs(body(i - 1)) < 0.2 * atr[i] and body(i) > 0.6 * atr[i],
            "3 röda i rad": lambda i: body(i) < 0 and body(i - 1) < 0 and body(i - 2) < 0,
        }
        print(f"\n  {nm} {tf} (håll {H} {tf if tf=='dag' else 'timmar'})")
        base = [i for i in st if up(i)]
        fwd_stats("ALLA candles i upptrend (jämförelse)", base, bars, atr, H, K["cost_pct"])
        for pn, f in pats.items():
            fwd_stats(pn, [i for i in base if f(i)], bars, atr, H, K["cost_pct"])

print("\n=== 2) AI-MODELL (tränas bara på åren FÖRE teståret), förutser nästa 8 timmar")
def feats(h1, d1):
    c = np.array([b["c"] for b in h1]); hatr = np.array([x or np.nan for x in q.wilder_atr(h1)], float)
    ctx = q.dip_context(h1, d1); n = len(h1); X = []
    rs = {}
    for L in (1, 2, 4, 8, 24, 72, 168, 720):
        r = np.full(n, np.nan); r[L:] = (c[L:] - c[:-L]) / hatr[L:]; rs[L] = r
    hh = np.array([b["h"] for b in h1]); ll = np.array([b["l"] for b in h1])
    for i in range(n):
        x = ctx[i]; t = datetime.fromtimestamp(h1[i]["t"], timezone.utc)
        if x is None or not hatr[i] == hatr[i] or i < 720: X.append(None); continue
        hi24, lo24 = hh[i - 23:i + 1].max(), ll[i - 23:i + 1].min()
        X.append([rs[L][i] for L in rs] + [x["trend"], (c[i] - x["top"]) / x["atr"], (c[i] - x["bot"]) / x["atr"],
                  hatr[i] / x["atr"], (c[i] - lo24) / max(hi24 - lo24, 1e-12), t.hour, t.weekday()])
    return X, hatr
H = 8
for nm, kind in MK:
    h1, d1 = DATA[nm]; K = COSTS[kind]; X, hatr = feats(h1, d1); n = len(h1)
    y = [None if i + H >= n or X[i] is None else (h1[i + H]["c"] - h1[i + 1]["o"]) / hatr[i] for i in range(n)]
    years = [datetime.fromtimestamp(b["t"], timezone.utc).year for b in h1]
    tot = []; acc = []
    for Y in range(2021, 2027):
        tr = [i for i in range(n) if X[i] is not None and y[i] is not None and years[i] < Y and h1[i]["t"] < datetime(Y, 1, 1, tzinfo=timezone.utc).timestamp() - H * 3600]
        te = [i for i in range(n) if X[i] is not None and y[i] is not None and years[i] == Y]
        if len(tr) < 5000 or not te: continue
        m = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=200)
        m.fit(np.array([X[i] for i in tr]), np.array([y[i] > 0 for i in tr]))
        p = m.predict_proba(np.array([X[i] for i in te]))[:, 1]
        acc.append(np.mean((p > .5) == np.array([y[i] > 0 for i in te])))
        j = 0
        while j < len(te):
            i = te[j]
            if p[j] > 0.56 or p[j] < 0.44:
                d = 1 if p[j] > .5 else -1
                tot.append(d * y[i] - K["cost_pct"] * h1[i]["c"] / hatr[i]); j += H
            else: j += 1
    tot = np.array(tot)
    print(f"  {nm:7s} träffsäkerhet riktning {100*np.mean(acc):4.1f} %  | affärer {len(tot):5d}  snitt efter kostnad {tot.mean():+.3f} ATR  vinnare {100*np.mean(tot>0):4.1f} %  summa {tot.sum():+7.1f} ATR")
