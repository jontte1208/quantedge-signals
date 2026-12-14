import sys
from strats import *

SPLIT = ts(2018)
SYMS = sys.argv[1:] or ["XAUUSD", "EURUSD"]


def fmt(s):
    if s.get("n", 0) == 0: return "  (inga trades)"
    return (f"n={s['n']:4d} ({s['trades/yr']:5.1f}/år) win={s['win']*100:4.0f}% avgR={s['avgR']:+.2f} PF={s['PF']:.2f} "
            f"R/år={s['R/yr']:+6.1f} maxDD={s['maxDD_R']:5.1f}R Sharpe={s['sharpe']:+.2f} MAR={s['MAR']:+.2f}")


def portfolio(bars, legs):
    """Summera flera ben (trades, mtm) till en gemensam serie; risk delas lika (1/len per ben)."""
    w = 1 / len(legs); m = [0.0] * len(bars); tr = []
    for t, x in legs:
        for i, v in enumerate(x): m[i] += v * w
        tr += [dict(r, R=r["R"] * w) for r in t]
    return tr, m


def report(name, bars, res):
    tr, m = res
    print(f"{name:42s} IS  {fmt(stats(bars, tr, m, None, SPLIT))}")
    print(f"{'':42s} OOS {fmt(stats(bars, tr, m, SPLIT, None))}")


if __name__ != "__main__": SYMS = []
for sym in SYMS:
    h4 = load(sym, 4); d1 = load(sym, 24); cost = COST[sym]; cp = COST_PCT.get(sym, 0.0)
    SPLIT = ts(2023) if sym == "PAXGUSD" else ts(2018)
    print(f"\n===== {sym}: {len(h4)} H4-bars, {len(d1)} D1-bars, kostnad {cost} =====")
    a4, a1 = atr(h4), atr(d1)
    tf = daily_trend_map(h4, d1, 200)
    filt200 = lambda i, d: tf[i] == d
    longonly = lambda i, d: d == 1
    sleeves = [("DON20", don_sig(h4, 20)), ("DON55", don_sig(h4, 55)), ("DON100", don_sig(h4, 100)), ("EMA20/100", ema_sig(h4, 20, 100))]

    def combo(**kw):
        return portfolio(h4, [run(h4, *s, a4, cost=cost, cost_pct=cp, **kw) for _, s in sleeves])

    print("--- Nuvarande system (H4) ---")
    for nm, s in sleeves: report(nm, h4, run(h4, *s, a4, cost=cost, cost_pct=cp))
    report("KOMBO (nuvarande)", h4, combo())
    print("--- Varianter av kombon ---")
    for k in (1.5, 3.0): report(f"KOMBO stop {k}xATR", h4, combo(k=k))
    for tr_ in (3.0, 4.0): report(f"KOMBO + trailing stop {tr_}xATR", h4, combo(trail=tr_))
    report("KOMBO + D1 SMA200-filter (PTJ)", h4, combo(filt=filt200))
    report("KOMBO + SMA200 + trail 4ATR", h4, combo(filt=filt200, trail=4.0))
    report("KOMBO endast long", h4, combo(filt=longonly))
    print("--- Andra kända metoder ---")
    report("Holy Grail H4 (Raschke) tp 2R", h4, run(h4, *holy_grail(h4), a4, k=1.5, cost=cost, cost_pct=cp, target=2.0))
    report("Holy Grail H4 trail 3ATR", h4, run(h4, *holy_grail(h4), a4, k=1.5, cost=cost, cost_pct=cp, trail=3.0))
    report("RSI(2) D1 (Connors) stop 3ATR", d1, run(d1, *rsi2(d1), a1, k=3.0, cost=cost, cost_pct=cp))
    report("Bollinger-rekyl H4 stop 2ATR", h4, run(h4, *bb_revert(h4), a4, k=2.0, cost=cost, cost_pct=cp))
    for lb in (60, 120, 250):
        report(f"TSMOM D1 {lb}d (AQR) size 5ATR", d1, run(d1, *tsmom(d1, lb), a1, k=5.0, cost=cost, cost_pct=cp))
    report("Turtle D1 DON20+DON55", d1, portfolio(d1, [run(d1, *don_sig(d1, p), a1, cost=cost, cost_pct=cp) for p in (20, 55)]))
    print("--- Långsiktigt (D1) ---")
    report("Köp och behåll (jämförelse)", d1, run(d1, *buyhold(d1), a1, k=50, cost=cost, cost_pct=cp))
    report("Faber: lång över SMA200 D1", d1, run(d1, *sma_trend(d1, 200), a1, k=50, cost=cost, cost_pct=cp))
    report("Lång över SMA100 D1", d1, run(d1, *sma_trend(d1, 100), a1, k=50, cost=cost, cost_pct=cp))
    report("Lång/kort SMA200 D1", d1, run(d1, *sma_trend(d1, 200, False), a1, k=50, cost=cost, cost_pct=cp))
    report("Turtle D1 endast long", d1, portfolio(d1, [run(d1, *don_sig(d1, p), a1, cost=cost, cost_pct=cp, filt=longonly) for p in (20, 55)]))
    report("Turtle D1 + SMA200-filter", d1, portfolio(d1, [run(d1, *don_sig(d1, p), a1, cost=cost, cost_pct=cp, filt=lambda i, d: d == (1 if d1[i]["c"] > (sum(x["c"] for x in d1[max(0,i-199):i+1]) / min(200, i+1)) else -1)) for p in (20, 55)]))
    report("Turtle D1 DON55 trail 3ATR", d1, run(d1, *don_sig(d1, 55), a1, cost=cost, cost_pct=cp, trail=3.0))
