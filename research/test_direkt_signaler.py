"""Omedelbara signaler: affär i samma stund som priset rör nivån (nivåer från stängda dagar)."""
from test_alla_marknader import *


def day_levels(d1, kind, p):
    """Nivåer per stängd dag j (gäller under dag j+1)."""
    atr = q.wilder_atr(d1); c = [b["c"] for b in d1]; out = []
    for j in range(len(d1)):
        if atr[j] is None or j < max(p, q.TREND_DAYS):
            out.append(None); continue
        x = {"atr": atr[j], "trend": 1 if c[j] > c[j - q.TREND_DAYS] else -1}
        if kind == "DON":
            xn = max(p // 2, 5)
            x.update(hi=max(b["h"] for b in d1[j - p + 1:j + 1]), lo=min(b["l"] for b in d1[j - p + 1:j + 1]),
                     xlo=min(b["l"] for b in d1[j - xn + 1:j + 1]), xhi=max(b["h"] for b in d1[j - xn + 1:j + 1]))
        else:  # DIP
            top, bot = max(c[j - 9:j + 1]), min(c[j - 9:j + 1])
            x.update(top=top, bot=bot, dip=top - q.DIP_K * atr[j], rally=bot + q.DIP_K * atr[j])
        out.append(x)
    return out


def map_hours(h1, d1, per_day):
    out, j = [], -1
    for b in h1:
        while j + 1 < len(d1) and d1[j + 1]["t"] + 86400 <= b["t"]:
            j += 1
        out.append(per_day[j] if j >= 0 else None)
    return out


def run_touch(h1, ctx, kind, k, long_only, cost_pct, swap, bar_days):
    n = len(h1); mtm = [0.0] * n; trades = []
    d = 0; ep = stop = dist = cost = 0.0; ei = 0; swacc = 0.0

    def close(i, px, ref, why):
        nonlocal d
        mtm[i] += d * (px - ref) / dist - cost / 2 / dist
        trades.append({"i": ei, "j": i, "d": d, "R": (px - ep) * d / dist - cost / dist - swacc, "why": why}); d = 0

    for i in range(1, n):
        b, x = h1[i], ctx[i]; ref = h1[i - 1]["c"]
        if x is None:
            continue
        if d:
            if d == 1 and b["l"] <= stop: close(i, min(b["o"], stop), ref, "stop")
            elif d == -1 and b["h"] >= stop: close(i, max(b["o"], stop), ref, "stop")
            elif kind == "DON" and d == 1 and b["l"] <= x["xlo"]: close(i, min(b["o"], x["xlo"]), ref, "exit")
            elif kind == "DON" and d == -1 and b["h"] >= x["xhi"]: close(i, max(b["o"], x["xhi"]), ref, "exit")
            elif kind == "DIP" and d == 1 and b["h"] >= x["top"]: close(i, max(b["o"], x["top"]), ref, "tp")
            elif kind == "DIP" and d == -1 and b["l"] <= x["bot"]: close(i, min(b["o"], x["bot"]), ref, "tp")
            elif kind == "DIP" and x["trend"] != d: close(i, b["o"], ref, "trend")
        if d == 0:
            nd, fill = 0, None
            if kind == "DON":
                if b["h"] >= x["hi"]: nd, fill = 1, max(b["o"], x["hi"])
                elif b["l"] <= x["lo"] and not long_only: nd, fill = -1, min(b["o"], x["lo"])
            else:
                if x["trend"] == 1 and b["l"] <= x["dip"]: nd, fill = 1, min(b["o"], x["dip"])
                elif x["trend"] == -1 and b["h"] >= x["rally"] and not long_only: nd, fill = -1, max(b["o"], x["rally"])
            if nd:
                d, ep, ei = nd, fill, i; dist = k * x["atr"]; stop = ep - d * dist
                cost = cost_pct * ep; swacc = 0.0
                mtm[i] -= cost / 2 / dist
                if (d == 1 and b["l"] <= stop) or (d == -1 and b["h"] >= stop):  # försiktigt: stop samma timme
                    ref = ep; close(i, stop, ref, "stop"); continue
                mtm[i] += d * (b["c"] - ep) / dist
                continue
        if d:
            mtm[i] += d * (b["c"] - ref) / dist
            sw = (swap[0] if d == 1 else swap[1]) * b["c"] * bar_days / 365 / dist
            mtm[i] -= sw; swacc += sw
    return trades, mtm


def legs_touch(h1, d1, kind_, long_only):
    K = COSTS[kind_]; bd = (1.0 if kind_ == "crypto" else 1.4) / 24; out = {}
    for nm, (kind, p, k) in {"TREND20": ("DON", 20, 2.0), "TREND55": ("DON", 55, 2.0), "DIPP": ("DIP", 0, q.DIP_STOP)}.items():
        ctx = map_hours(h1, d1, day_levels(d1, kind, p))
        out[nm] = (h1, run_touch(h1, ctx, kind, k, long_only, K["cost_pct"], K["swap"], bd))
    return out


if __name__ == "__main__":
    cfg = {"GULD": (True, ["DIPP", "TREND20", "TREND55"]), "BTCUSD": (True, ["DIPP", "TREND20", "TREND55"]),
           "EURUSD": (False, ["DIPP"])}
    for name, path, kind in MARKETS:
        if name not in cfg: continue
        lo, ss = cfg[name]
        h1, d1 = bars_for(path, kind)
        if name == "EURUSD": h1, d1 = q.despike(h1), q.despike(d1)
        mid = d1[len(d1) // 2]["t"]
        A, B = legs(h1, d1, kind, lo), legs_touch(h1, d1, kind, lo)
        print(f"\n=== {name}")
        for s in ss:
            for lab, L in (("vid stängning", A), ("DIREKT      ", B)):
                a, i_, o_ = summ(L, [s]), summ(L, [s], None, mid), summ(L, [s], mid, None)
                print(f"  {s:8s} {lab} {fmt(a)} | halvor PF {i_['PF']:.2f}/{o_['PF']:.2f}")
