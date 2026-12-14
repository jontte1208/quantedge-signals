"""Backtest-motor för H4/D1. Beslut vid stängning av candle i, exekvering på öppning i+1."""
import glob, json, math, os
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
COST = {"XAUUSD": 0.40, "EURUSD": 0.00015, "PAXGUSD": 0.0}
COST_PCT = {"PAXGUSD": 0.005}  # Kraken: ca 0,25 % per sida (maker/taker-mix)  # rundtur spread+slippage i pris


def load(sym, tf_hours=4):
    rows = []
    for fn in sorted(glob.glob(f"{HERE}/raw/{sym}_*.json")):
        rows += json.load(open(fn))
    rows.sort()
    out, cur = [], None
    for t, o, h, l, c in rows:
        if tf_hours == 24:
            b = t - t % 86400
        else:
            b = t - t % (tf_hours * 3600)
        if cur and cur["t"] == b:
            cur["h"] = max(cur["h"], h); cur["l"] = min(cur["l"], l); cur["c"] = c
        else:
            cur = {"t": b, "o": o, "h": h, "l": l, "c": c}
            out.append(cur)
    if tf_hours == 24:  # släng söndagsstumpar (få timmar)
        out = [b for b in out if datetime.fromtimestamp(b["t"], timezone.utc).weekday() != 6]
    return out


def atr(bars, n=20):
    out, a = [], None
    for i, b in enumerate(bars):
        tr = b["h"] - b["l"] if i == 0 else max(b["h"], bars[i-1]["c"]) - min(b["l"], bars[i-1]["c"])
        a = tr if a is None else a + (tr - a) / n
        out.append(a if i >= n - 1 else None)
    return out


def ema(v, n):
    al, e, out = 2 / (n + 1), None, []
    for i, x in enumerate(v):
        e = x if e is None else e + al * (x - e)
        out.append(e if i >= n - 1 else None)
    return out


def sma(v, n):
    out, s = [], 0.0
    for i, x in enumerate(v):
        s += x
        if i >= n: s -= v[i-n]
        out.append(s / n if i >= n - 1 else None)
    return out


def rsi(v, n):
    out, ag, al_ = [None], None, None
    for i in range(1, len(v)):
        ch = v[i] - v[i-1]; g, l = max(ch, 0), max(-ch, 0)
        if ag is None: ag, al_ = g, l
        else: ag += (g - ag) / n; al_ += (l - al_) / n
        out.append(100 - 100 / (1 + ag / al_) if al_ and i >= n else (100 if i >= n else None))
    return out


def adx(bars, n=14):
    out = [None]; tr_s = pdm = ndm = None; ad = None
    for i in range(1, len(bars)):
        b, p = bars[i], bars[i-1]
        up, dn = b["h"] - p["h"], p["l"] - b["l"]
        pd = up if up > dn and up > 0 else 0; nd = dn if dn > up and dn > 0 else 0
        tr = max(b["h"], p["c"]) - min(b["l"], p["c"])
        if tr_s is None: tr_s, pdm, ndm = tr, pd, nd
        else: tr_s += (tr - tr_s) / n; pdm += (pd - pdm) / n; ndm += (nd - ndm) / n
        pdi, ndi = 100 * pdm / tr_s if tr_s else 0, 100 * ndm / tr_s if tr_s else 0
        dx = 100 * abs(pdi - ndi) / (pdi + ndi) if pdi + ndi else 0
        ad = dx if ad is None else ad + (dx - ad) / n
        out.append(ad if i >= 2 * n else None)
    return out


def donchian(bars, n):
    """hi[i]/lo[i] = högsta/lägsta av de n bars FÖRE i."""
    from collections import deque
    hi, lo = [None] * len(bars), [None] * len(bars)
    dh, dl = deque(), deque()
    for i in range(len(bars)):
        if i >= n:
            hi[i] = bars[dh[0]]["h"]; lo[i] = bars[dl[0]]["l"]
        while dh and bars[dh[-1]]["h"] <= bars[i]["h"]: dh.pop()
        dh.append(i)
        while dl and bars[dl[-1]]["l"] >= bars[i]["l"]: dl.pop()
        dl.append(i)
        while dh[0] <= i - n: dh.popleft()
        while dl[0] <= i - n: dl.popleft()
    return hi, lo


def run(bars, entry, exit_long, exit_short, a, k=2.0, trail=None, filt=None, cost=0.0,
        max_bars=None, target=None, cost_pct=0.0, swap=(0.0, 0.0), bar_days=1/6):
    """entry[i] in {-1,0,1} vid stängning i. exit_*[i] bool vid stängning i.
    trail: multipel ATR för chandelier-trail (från högsta stängning), None = fast stop.
    filt(i, d) -> bool tillåt entry. target: R-multipel för take profit.
    Returnerar trades (lista av dict) och mtm (lista av (t, R-förändring))."""
    n = len(bars); d = 0; trades = []; mtm = [0.0] * n
    ep = stop = dist = 0.0; ei = 0; ext = 0.0; base_cost = cost; swacc = 0.0
    for i in range(1, n):
        b, pc = bars[i], bars[i-1]["c"]
        # mark-to-market från förra stängning till öppning görs implicit i close-to-close nedan
        closed_px = None
        if d:
            want_exit = (d == 1 and (exit_long[i-1] or entry[i-1] == -1)) or (d == -1 and (exit_short[i-1] or entry[i-1] == 1))
            if max_bars and i - ei >= max_bars: want_exit = True
            if want_exit:
                closed_px = b["o"]
        if closed_px is not None:
            mtm[i] += d * (closed_px - pc) / dist - cost / 2 / dist
            trades.append({"i": ei, "j": i, "d": d, "R": (closed_px - ep) * d / dist - cost / dist - swacc, "why": "exit"})
            d = 0
        new = False
        if d == 0 and entry[i-1] and a[i-1] and (filt is None or filt(i-1, entry[i-1])):
            d = entry[i-1]; ep = b["o"]; cost = base_cost + cost_pct * ep; swacc = 0.0; dist = k * a[i-1]; stop = ep - d * dist; ei = i; ext = ep; new = True
            mtm[i] -= cost / 2 / dist
        if d:
            ref = ep if new else pc
            hit = (d == 1 and b["l"] <= stop) or (d == -1 and b["h"] >= stop)
            tp = target and ((d == 1 and b["h"] >= ep + target * dist) or (d == -1 and b["l"] <= ep - target * dist))
            if hit:
                px = min(b["o"], stop) if d == 1 else max(b["o"], stop)
                if new: px = stop
                mtm[i] += d * (px - ref) / dist - cost / 2 / dist
                trades.append({"i": ei, "j": i, "d": d, "R": (px - ep) * d / dist - cost / dist - swacc, "why": "stop"})
                d = 0
            elif tp:
                px = ep + d * target * dist
                if not new: px = max(b["o"], px) if d == 1 else min(b["o"], px)
                mtm[i] += d * (px - ref) / dist - cost / 2 / dist
                trades.append({"i": ei, "j": i, "d": d, "R": (px - ep) * d / dist - cost / dist - swacc, "why": "tp"})
                d = 0
            else:
                mtm[i] += d * (b["c"] - ref) / dist
                sw = (swap[0] if d == 1 else swap[1]) * b["c"] * bar_days / 365 / dist
                mtm[i] -= sw; swacc += sw
                if trail and a[i]:
                    ext = max(ext, b["c"]) if d == 1 else min(ext, b["c"])
                    ns = ext - d * trail * a[i]
                    stop = max(stop, ns) if d == 1 else min(stop, ns)
        if d and i == n - 1:
            trades.append({"i": ei, "j": i, "d": d, "R": (b["c"] - ep) * d / dist - cost / dist - swacc, "why": "open"})
    return trades, mtm


def daily(bars, mtm):
    out = {}
    for b, x in zip(bars, mtm):
        day = b["t"] // 86400
        out[day] = out.get(day, 0.0) + x
    return out


def stats(bars, trades, mtm, t0=None, t1=None):
    sel = [tr for tr in trades if (t0 is None or bars[tr["j"]]["t"] >= t0) and (t1 is None or bars[tr["i"]]["t"] < t1)]
    dd = {k: v for k, v in daily(bars, mtm).items() if (t0 is None or k * 86400 >= t0) and (t1 is None or k * 86400 < t1)}
    R = [t["R"] for t in sel]
    if not R: return {"n": 0}
    days = sorted(dd); vals = [dd[k] for k in days]
    yrs = (days[-1] - days[0]) / 365.25 if len(days) > 1 else 1
    mean = sum(vals) / len(vals); sd = (sum((x - mean) ** 2 for x in vals) / len(vals)) ** .5
    eq = pk = mdd = 0.0
    for x in vals:
        eq += x; pk = max(pk, eq); mdd = max(mdd, pk - eq)
    gp = sum(r for r in R if r > 0); gl = -sum(r for r in R if r < 0)
    tot = sum(vals)
    return {"n": len(R), "win": sum(r > 0 for r in R) / len(R), "avgR": sum(R) / len(R),
            "PF": gp / gl if gl else 99, "R/yr": tot / yrs, "maxDD_R": mdd,
            "sharpe": mean / sd * math.sqrt(252) if sd else 0, "MAR": (tot / yrs) / mdd if mdd else 99,
            "trades/yr": len(R) / yrs}


def ts(y): return datetime(y, 1, 1, tzinfo=timezone.utc).timestamp()
