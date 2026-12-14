from engine import *


def don_sig(bars, p):
    c = [b["c"] for b in bars]; hi, lo = donchian(bars, p); xh, xl_ = donchian(bars, max(p // 2, 5))
    n = len(bars)
    entry = [0] * n; el = [False] * n; es = [False] * n
    for i in range(n):
        if hi[i] is not None: entry[i] = 1 if c[i] > hi[i] else (-1 if c[i] < lo[i] else 0)
        if xh[i] is not None: el[i] = c[i] < xl_[i]; es[i] = c[i] > xh[i]
    return entry, el, es


def ema_sig(bars, f, s):
    c = [b["c"] for b in bars]; F, S = ema(c, f), ema(c, s)
    n = len(bars); entry = [0] * n; el = [False] * n; es = [False] * n; prev = 0
    for i in range(n):
        st = 0 if F[i] is None or S[i] is None else (1 if F[i] > S[i] else -1 if F[i] < S[i] else 0)
        entry[i] = 1 if st > 0 and prev <= 0 else (-1 if st < 0 and prev >= 0 else 0)
        el[i], es[i] = st < 0, st > 0; prev = st
    return entry, el, es


def daily_trend_map(h4, d1, n=200):
    """För varje H4-bar: +1/-1 om senaste STÄNGDA dagens close är över/under SMA(n) på dagsdata."""
    c = [b["c"] for b in d1]; s = sma(c, n)
    out = [0] * len(h4); j = -1
    for i, b in enumerate(h4):
        tclose = b["t"] + 4 * 3600
        while j + 1 < len(d1) and d1[j + 1]["t"] + 86400 <= tclose: j += 1
        if j >= 0 and s[j] is not None: out[i] = 1 if c[j] > s[j] else -1
    return out


def holy_grail(bars, adx_min=30):
    """Linda Raschke: stark trend (ADX>30), rekyl till EMA20, gå med trenden."""
    c = [b["c"] for b in bars]; e = ema(c, 20); A = adx(bars); n = len(bars)
    entry = [0] * n; el = [False] * n; es = [False] * n
    for i in range(1, n):
        if e[i] is None or A[i] is None or e[i-1] is None: continue
        up = e[i] > e[i - 20] if i >= 20 and e[i-20] else False
        dn = e[i] < e[i - 20] if i >= 20 and e[i-20] else False
        if A[i] > adx_min and up and bars[i]["l"] <= e[i] and c[i] > e[i]: entry[i] = 1
        if A[i] > adx_min and dn and bars[i]["h"] >= e[i] and c[i] < e[i]: entry[i] = -1
    return entry, el, es


def rsi2(bars, lo=10, hi=90):
    """Larry Connors RSI(2): köp dippar i upptrend (över SMA200), sälj rusningar i nedtrend."""
    c = [b["c"] for b in bars]; R = rsi(c, 2); s200 = sma(c, 200); s5 = sma(c, 5); n = len(bars)
    entry = [0] * n; el = [False] * n; es = [False] * n
    for i in range(n):
        if None in (R[i], s200[i], s5[i]): continue
        if c[i] > s200[i] and R[i] < lo: entry[i] = 1
        if c[i] < s200[i] and R[i] > hi: entry[i] = -1
        el[i] = c[i] > s5[i]; es[i] = c[i] < s5[i]
    return entry, el, es


def tsmom(bars, look):
    """Tidsseriemomentum (AQR/Moskowitz): riktning = tecken på avkastning senaste `look` bars."""
    c = [b["c"] for b in bars]; n = len(bars)
    entry = [0] * n; el = [False] * n; es = [False] * n
    for i in range(look, n):
        s = 1 if c[i] > c[i - look] else -1
        entry[i] = s; el[i] = s < 0; es[i] = s > 0
    return entry, el, es


def bb_revert(bars, n=20, z=2.0):
    """Bollinger-rekyl: köp under nedre band, sälj över övre, ut vid mittlinjen."""
    c = [b["c"] for b in bars]; m = sma(c, n); N = len(bars)
    entry = [0] * N; el = [False] * N; es = [False] * N
    for i in range(n, N):
        w = c[i-n+1:i+1]; mu = m[i]; sd = (sum((x - mu) ** 2 for x in w) / n) ** .5
        if c[i] < mu - z * sd: entry[i] = 1
        if c[i] > mu + z * sd: entry[i] = -1
        el[i] = c[i] >= mu; es[i] = c[i] <= mu
    return entry, el, es


def sma_trend(bars, n=200, longonly=True):
    """Meb Faber / PTJ: lång när close > SMA(n), annars ute (eller kort)."""
    c = [b["c"] for b in bars]; s = sma(c, n); N = len(bars)
    entry = [0] * N; el = [False] * N; es = [False] * N
    for i in range(N):
        if s[i] is None: continue
        up = c[i] > s[i]
        entry[i] = 1 if up else (0 if longonly else -1)
        el[i] = not up; es[i] = up
    return entry, el, es


def buyhold(bars):
    N = len(bars); return [1] * N, [False] * N, [False] * N


def d1_map(h4, d1, arr):
    """Värde från senaste STÄNGDA dag för varje H4-bar."""
    out = [None] * len(h4); j = -1
    for i, b in enumerate(h4):
        tclose = b["t"] + 4 * 3600
        while j + 1 < len(d1) and d1[j + 1]["t"] + 86400 <= tclose: j += 1
        if j >= 0: out[i] = arr[j]
    return out


def uptrend_d1(d1, kind="sma200"):
    c = [b["c"] for b in d1]
    if kind == "sma200":
        s = sma(c, 200); return [s[i] is not None and c[i] > s[i] for i in range(len(c))]
    if kind == "mom120":
        return [i >= 120 and c[i] > c[i - 120] for i in range(len(c))]
    if kind == "both":
        s = sma(c, 200); return [s[i] is not None and c[i] > s[i] and c[i] > c[i - 120] for i in range(len(c))]


def dip_rsi2(bars, up, lo=10, exit_rsi=70):
    """Köp dipp: upptrend + RSI(2) < lo. Ut när RSI(2) > exit_rsi eller trenden bryts."""
    c = [b["c"] for b in bars]; R = rsi(c, 2); n = len(bars)
    entry = [0] * n; el = [False] * n; es = [False] * n
    for i in range(n):
        if R[i] is None or up[i] is None: continue
        if up[i] and R[i] < lo: entry[i] = 1
        el[i] = R[i] > exit_rsi or not up[i]
    return entry, el, es


def dip_ema(bars, up, n_ema=20):
    """Köp rekyl till EMA: upptrend, low under EMA men close över. Ut vid nytt 10-bars high eller trendbrott."""
    c = [b["c"] for b in bars]; e = ema(c, n_ema); hi, _ = donchian(bars, 10); n = len(bars)
    entry = [0] * n; el = [False] * n; es = [False] * n
    for i in range(n):
        if e[i] is None or up[i] is None or hi[i] is None: continue
        if up[i] and bars[i]["l"] <= e[i] < c[i]: entry[i] = 1
        el[i] = c[i] > hi[i] or not up[i]
    return entry, el, es


def dip_atr(bars, up, a, k=2.0, look=10):
    """Köp när priset fallit k*ATR från högsta close senaste `look` bars i upptrend. Ut vid återhämtning till det high."""
    c = [b["c"] for b in bars]; n = len(bars)
    entry = [0] * n; el = [False] * n; es = [False] * n
    for i in range(look, n):
        if a[i] is None or up[i] is None: continue
        h = max(c[i - look:i])
        if up[i] and c[i] < h - k * a[i]: entry[i] = 1
        el[i] = c[i] >= h or not up[i]
    return entry, el, es
