#!/usr/bin/env python3
"""QuantEdge signalbot – raka köp/sälj-notiser med diagram till Telegram (inga ordrar).

Körs varje timme. Hämtar publika candles från Kraken (inget konto behövs) och skickar
signal + diagram när något händer. Symbolerna i notiserna är MT5-symboler.

Signaler (samma logik som backtesten i research/):
  DIPP      (varje timme) Trend upp = priset högre än för 120 dagar sedan. Köp när priset
            fallit 2,5×ATR(dag) under högsta dagsstängning senaste 10 dagar. Stäng när
            priset är tillbaka på toppen (målet) eller trenden vänder. Stop 2,5×ATR.
            (Marknader med båda riktningar: i nedtrend sälj när priset stigit lika mycket.)
  TREND20 / TREND55 (dagsstängning 00 UTC) Köp vid ny 20/55-dagars topp, stäng vid
            10/27-dagars botten. Stop 2×ATR.
  MOMENTUM  (dagsstängning) Med i 120-dagarstrenden. Stop 5×ATR.

Miljövariabler: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (kommaseparerade id).
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone

DAY, HOUR = 86400, 3600
ATR_N = 20
DIP_K, DIP_LOOK, DIP_STOP, TREND_DAYS = 2.5, 10, 2.5, 120
CHECK_MIN = int(os.environ.get("QE_CHECK_MIN") or 30)  # körs var 30:e minut (sätts i workflow)
DAILY_SLEEVES = [("DON", 10, 2.0, "TREND10"), ("DON", 20, 2.0, "TREND20"), ("DON", 55, 2.0, "TREND55"), ("MOM", TREND_DAYS, 5.0, "MOMENTUM")]

# Cent-konto i euro: 500 kr ≈ 45 € (= 4 500 eurocent). 1 cent-lot = 1/100 av standardlot.
# Mål 1 % risk per signal, "hoppa över" om minsta lot riskerar mer än 3 %.
ACCOUNT_EUR, RISK, MAX_RISK = 45.0, 0.01, 0.03
RISK_MULT = {"DIPP": 2.0}   # dippköp får dubbel risk (sprider risken bättre, test 2020–26)
NEWS_H = 24 * HOUR          # inga nya affärer ±24 h runt Fed-räntebesked och USA:s jobbsiffror
NEWS = []                   # [(tid, namn)] fylls i main()
EURUSD_RATE = {"v": 1.08}  # uppdateras med senaste EURUSD-pris vid varje körning

# mt5 = symbol i MT5, pair = Kraken-par för priset, weekend = handlas även lör/sön
INSTRUMENTS = [
    {"mt5": "XAUUSD", "name": "Guld", "pair": "PAXGUSD", "dec": 1, "long_only": True, "weekend": False, "cent_units": 1,
     "sleeves": ["DIPP", "TREND55", "MOMENTUM"]},   # TREND20 borttagen för guld (svag i test 2020–26)
    {"mt5": "BTCUSD", "name": "Bitcoin", "pair": "XBTUSD", "dec": 0, "long_only": True, "weekend": True, "cent_units": 0.01,
     "sleeves": ["DIPP", "TREND10", "TREND20", "TREND55", "MOMENTUM"]},   # TREND10 tillagd (fler affärer, test 2020–26)
    {"mt5": "EURUSD", "name": "Euro/Dollar", "pair": "EURUSD", "dec": 5, "long_only": False, "weekend": False, "cent_units": 1000,
     "sleeves": ["DIPP"], "despike": True},
]

TYPE_TEXT = {
    "DIPP": {1: "Dipp – stort fall i en upptrend", -1: "Rekyl – stor uppgång i en nedtrend"},
    "TREND10": {1: "Snabb trend – nytt 10-dagars högsta", -1: "Snabb trend – nytt 10-dagars lägsta"},
    "TREND20": {1: "Trend – nytt 20-dagars högsta", -1: "Trend – nytt 20-dagars lägsta"},
    "TREND55": {1: "Stark trend – nytt 55-dagars högsta", -1: "Stark trend – nytt 55-dagars lägsta"},
    "MOMENTUM": {1: "Momentum – långa trenden har vänt upp", -1: "Momentum – långa trenden har vänt ned"},
}


# ---------------------------------------------------------------- data
def fetch_kraken(pair, interval_min):
    url = f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval={interval_min}"
    req = urllib.request.Request(url, headers={"User-Agent": "quantedge-signal-checker"})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.load(r)
    if d.get("error"):
        raise RuntimeError(d["error"])
    key = [k for k in d["result"] if k != "last"][0]
    return [{"t": int(x[0]), "o": float(x[1]), "h": float(x[2]), "l": float(x[3]), "c": float(x[4])}
            for x in d["result"][key]]


def clean(bars, now, length, weekend=False):
    """Endast stängda candles; lördag/söndag bort för marknader som är stängda då i MT5."""
    return [b for b in bars if b["t"] + length <= now
            and (weekend or datetime.fromtimestamp(b["t"], timezone.utc).weekday() < 5)]


def despike(bars, mult=3.0):
    """Kapar orimliga vekar (tunn marknad på Kraken) till max mult×median-range utanför kroppen."""
    if len(bars) < 20:
        return bars
    rng = sorted(b["h"] - b["l"] for b in bars); med = rng[len(rng) // 2]
    return [dict(b, h=min(b["h"], max(b["o"], b["c"]) + mult * med), l=max(b["l"], min(b["o"], b["c"]) - mult * med))
            for b in bars]


# ---------------------------------------------------------------- indikatorer
def wilder_atr(bars, n=ATR_N):
    out, a = [], None
    for i, b in enumerate(bars):
        tr = b["h"] - b["l"] if i == 0 else max(b["h"], bars[i - 1]["c"]) - min(b["l"], bars[i - 1]["c"])
        a = tr if a is None else a + (tr - a) / n
        out.append(a if i >= n - 1 else None)
    return out


def daily_signals(d1, kind, p):
    n = len(d1); c = [b["c"] for b in d1]
    entry, xl, xs = [0] * n, [False] * n, [False] * n
    if kind == "DON":
        xn = max(p // 2, 5)
        for i in range(n):
            if i >= p:
                hi = max(b["h"] for b in d1[i - p:i]); lo = min(b["l"] for b in d1[i - p:i])
                entry[i] = 1 if c[i] > hi else (-1 if c[i] < lo else 0)
            if i >= xn:
                xl[i] = c[i] < min(b["l"] for b in d1[i - xn:i])
                xs[i] = c[i] > max(b["h"] for b in d1[i - xn:i])
    else:  # MOM
        for i in range(p, n):
            s = 1 if c[i] > c[i - p] else -1
            entry[i] = s; xl[i] = s < 0; xs[i] = s > 0
    return entry, xl, xs


def day_context(d1):
    """Per stängd dag: trend, ATR, 10-dagars topp/botten och dipp-/rekylnivåer."""
    c = [b["c"] for b in d1]; atr = wilder_atr(d1); out = []
    for j in range(len(d1)):
        if j < max(TREND_DAYS, DIP_LOOK - 1) or atr[j] is None:
            out.append(None); continue
        top, bot = max(c[j - DIP_LOOK + 1:j + 1]), min(c[j - DIP_LOOK + 1:j + 1])
        out.append({"trend": 1 if c[j] > c[j - TREND_DAYS] else -1, "atr": atr[j], "top": top, "bot": bot,
                    "dip": top - DIP_K * atr[j], "rally": bot + DIP_K * atr[j]})
    return out


def dip_context(h1, d1):
    """För varje timcandle: värden från senaste STÄNGDA dag."""
    per_day = day_context(d1); out, j = [], -1
    for b in h1:
        while j + 1 < len(d1) and d1[j + 1]["t"] + DAY <= b["t"] + HOUR:
            j += 1
        out.append(per_day[j] if j >= 0 else None)
    return out


def dip_signals(h1, ctx):
    n = len(h1); entry, xl, xs = [0] * n, [False] * n, [False] * n
    for i, b in enumerate(h1):
        x = ctx[i]
        if x is None:
            continue
        c = b["c"]
        if x["trend"] == 1 and c < x["dip"]:
            entry[i] = 1
        if x["trend"] == -1 and c > x["rally"]:
            entry[i] = -1
        xl[i] = c >= x["top"] or x["trend"] != 1
        xs[i] = c <= x["bot"] or x["trend"] != -1
    return entry, xl, xs


def replay(bars, atr, entry, xl, xs, k, long_only):
    """Signal vid stängning av candle i, affär på nästa candles öppning, stop loss inom candlen.
    Samma logik som backtesten i research/engine.py."""
    ok = (lambda d: d == 1) if long_only else (lambda d: d != 0)
    d, ep, stop, ev = 0, 0.0, 0.0, []
    for i in range(1, len(bars)):
        b = bars[i]
        if d and ((d == 1 and (xl[i - 1] or entry[i - 1] == -1)) or (d == -1 and (xs[i - 1] or entry[i - 1] == 1))):
            ev.append((i, "exit", d, b["o"], ep, stop)); d = 0
        new = False
        if d == 0 and entry[i - 1] and atr[i - 1] and ok(entry[i - 1]):
            d, ep = entry[i - 1], b["o"]
            stop = ep - d * k * atr[i - 1]
            ev.append((i, "entry", d, ep, ep, stop)); new = True
        if d and ((d == 1 and b["l"] <= stop) or (d == -1 and b["h"] >= stop)):
            px = stop if new else (min(b["o"], stop) if d == 1 else max(b["o"], stop))
            ev.append((i, "stop", d, px, ep, stop)); d = 0
    pos = {"dir": d, "entry": ep, "stop": stop} if d else None
    return pos, ev


def sleeve_actions(inst, bars, atr, sig, k, sleeve, target=None):
    """Åtgärder vid sista stängda candle (lista av dict) + ev. öppen position (dict)."""
    entry, xl, xs = sig
    last = len(bars) - 1; c = bars[last]["c"]
    pos, ev = replay(bars, atr, entry, xl, xs, k, inst["long_only"])
    acts, opened = [], None
    for (i, typ, d, px, ep, st) in ev:
        if i == last and typ == "stop":
            acts.append({"type": "stop", "dir": d, "sleeve": sleeve, "price": px, "pct": (px - ep) / ep * d * 100})
    if pos and ((pos["dir"] == 1 and (xl[last] or entry[last] == -1)) or (pos["dir"] == -1 and (xs[last] or entry[last] == 1))):
        hit = target and ((pos["dir"] == 1 and c >= target(last, 1)) or (pos["dir"] == -1 and c <= target(last, -1)))
        acts.append({"type": "exit", "dir": pos["dir"], "sleeve": sleeve, "price": c,
                     "pct": (c - pos["entry"]) / pos["entry"] * pos["dir"] * 100,
                     "why": "målet nått" if hit else "trenden har vänt"})
        pos = None
    ok = entry[last] == 1 or (entry[last] == -1 and not inst["long_only"])
    if pos is None and ok and atr[last]:
        d = entry[last]
        acts.append({"type": "entry", "dir": d, "sleeve": sleeve, "price": c, "sl": c - d * k * atr[last],
                     "target": target(last, d) if target else None})
    elif pos:
        opened = {"dir": pos["dir"], "sleeve": sleeve, "entry": pos["entry"], "sl": pos["stop"],
                  "pct": (c - pos["entry"]) / pos["entry"] * pos["dir"] * 100}
    return acts, opened


def trend_levels(d1, p):
    """Utbrottsnivåer per stängd dag j (gäller under dag j+1)."""
    atr = wilder_atr(d1); xn = max(p // 2, 5); out = []
    for j in range(len(d1)):
        if atr[j] is None or j < p:
            out.append(None); continue
        out.append({"atr": atr[j], "hi": max(b["h"] for b in d1[j - p + 1:j + 1]),
                    "lo": min(b["l"] for b in d1[j - p + 1:j + 1]),
                    "xlo": min(b["l"] for b in d1[j - xn + 1:j + 1]), "xhi": max(b["h"] for b in d1[j - xn + 1:j + 1])})
    return out


def touch_step(st, b, x, k, long_only, allow=lambda t: True):
    """Ett steg i direktmodellen: affär i samma stund som priset rör nivån.
    st = {"d","ep","stop"}; returnerar händelser [(typ, d, pris, ep, stop)]. Samma logik som research/touch.py."""
    ev = []
    if x is None:
        return ev
    d = st["d"]
    if d == 1 and b["l"] <= st["stop"]:
        ev.append(("stop", 1, min(b["o"], st["stop"]), st["ep"], st["stop"])); st["d"] = 0
    elif d == -1 and b["h"] >= st["stop"]:
        ev.append(("stop", -1, max(b["o"], st["stop"]), st["ep"], st["stop"])); st["d"] = 0
    elif d == 1 and b["l"] <= x["xlo"]:
        ev.append(("exit", 1, min(b["o"], x["xlo"]), st["ep"], st["stop"])); st["d"] = 0
    elif d == -1 and b["h"] >= x["xhi"]:
        ev.append(("exit", -1, max(b["o"], x["xhi"]), st["ep"], st["stop"])); st["d"] = 0
    if st["d"] == 0 and not ev:
        nd = 1 if b["h"] >= x["hi"] else (-1 if b["l"] <= x["lo"] and not long_only else 0)
        if nd and not allow(b["t"]):
            ev.append(("skip", nd, max(b["o"], x["hi"]) if nd == 1 else min(b["o"], x["lo"]), 0, 0)); nd = 0
        if nd:
            fill = max(b["o"], x["hi"]) if nd == 1 else min(b["o"], x["lo"])
            st.update(d=nd, ep=fill, stop=fill - nd * k * x["atr"])
            ev.append(("entry", nd, fill, fill, st["stop"]))
            if (nd == 1 and b["l"] <= st["stop"]) or (nd == -1 and b["h"] >= st["stop"]):  # försiktigt
                ev.append(("stop", nd, st["stop"], fill, st["stop"])); st["d"] = 0
    return ev


def trend_touch(inst, d1, intraday, p, k, name, w0, w1, bar_len, h1=()):
    """Direkta trendsignaler: läget byggs upp från dagshistoriken (timdata där den finns),
    sedan gås dagens intradagscandles igenom. Händelser i candles som stängt inom (w0, w1] rapporteras."""
    lv = trend_levels(d1, p); st = {"d": 0, "ep": 0.0, "stop": 0.0}
    today0 = d1[-1]["t"] + DAY
    hstart = h1[0]["t"] - h1[0]["t"] % DAY + DAY if h1 else today0   # första hela dagen med timdata
    j = 1
    while j < len(d1) and d1[j]["t"] < hstart:
        touch_step(st, d1[j], lv[j - 1], k, inst["long_only"], news_ok); j += 1
    day_idx = {b["t"]: i for i, b in enumerate(d1)}
    for b in h1:
        if hstart <= b["t"] < today0:
            i = day_idx.get(b["t"] - b["t"] % DAY)
            if i:
                touch_step(st, b, lv[i - 1], k, inst["long_only"], news_ok)
    today = [b for b in intraday if b["t"] >= today0]
    acts = []
    for b in today:
        for (typ, d, px, ep, stop) in touch_step(st, b, lv[-1], k, inst["long_only"], news_ok):
            if not (w0 < b["t"] + bar_len <= w1):
                continue
            if typ == "skip":
                acts.append({"type": "skip", "dir": d, "sleeve": name, "price": px, "news": news_near(b["t"])})
            elif typ == "entry":
                acts.append({"type": "entry", "dir": d, "sleeve": name, "price": px, "sl": stop, "target": None})
            elif typ == "exit":
                acts.append({"type": "exit", "dir": d, "sleeve": name, "price": px,
                             "pct": (px - ep) / ep * d * 100, "why": "trenden har vänt"})
            else:
                acts.append({"type": "stop", "dir": d, "sleeve": name, "price": px, "pct": (px - ep) / ep * d * 100})
    last = (today[-1] if today else d1[-1])["c"]
    opened = {"dir": st["d"], "sleeve": name, "entry": st["ep"], "sl": st["stop"],
              "pct": (last - st["ep"]) / st["ep"] * st["d"] * 100} if st["d"] else None
    return acts, opened, lv[-1]


def nfp_times(y0, y1):
    """USA:s jobbsiffror: normalt första fredagen i månaden 13:30 UTC (reserv om kalendern inte nås)."""
    out = []
    for y in range(y0, y1 + 1):
        for m in range(1, 13):
            d = datetime(y, m, 1, 13, 30, tzinfo=timezone.utc)
            while d.weekday() != 4:
                d = d.replace(day=d.day + 1)
            out.append((d.timestamp(), "USA:s jobbsiffror (NFP)"))
    return out


FOMC_DATES = """2020-01-29 2020-03-03 2020-03-15 2020-04-29 2020-06-10 2020-07-29 2020-09-16 2020-11-05 2020-12-16
2021-01-27 2021-03-17 2021-04-28 2021-06-16 2021-07-28 2021-09-22 2021-11-03 2021-12-15
2022-01-26 2022-03-16 2022-05-04 2022-06-15 2022-07-27 2022-09-21 2022-11-02 2022-12-14
2023-02-01 2023-03-22 2023-05-03 2023-06-14 2023-07-26 2023-09-20 2023-11-01 2023-12-13
2024-01-31 2024-03-20 2024-05-01 2024-06-12 2024-07-31 2024-09-18 2024-11-07 2024-12-18
2025-01-29 2025-03-19 2025-05-07 2025-06-18 2025-07-30 2025-09-17 2025-10-29 2025-12-10
2026-01-28 2026-03-18 2026-04-29 2026-06-17 2026-07-29 2026-09-16 2026-10-28 2026-12-09""".split()


def fetch_calendar():
    """Veckans stora USA-nyheter från ForexFactorys kalender (Fed-räntebesked, jobbsiffror)."""
    req = urllib.request.Request("https://nfs.faireconomy.media/ff_calendar_thisweek.json",
                                 headers={"User-Agent": "Mozilla/5.0 (signal-bot)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read().decode())
    out = []
    for e in data:
        t = (e.get("title") or "").lower()
        if e.get("country") != "USD" or e.get("impact") != "High":
            continue
        if "non-farm" in t or "federal funds rate" in t or "fomc statement" in t:
            ts = datetime.fromisoformat(e["date"]).timestamp()
            out.append((ts, "Fed-räntebesked" if "non-farm" not in t else "USA:s jobbsiffror (NFP)"))
    return out


def load_news(state, now):
    """Historiska + kommande nyheter. Kalendern hämtas högst var 6:e timme och sparas i state."""
    cal = state.get("cal", {"ts": 0, "ev": []})
    if now - cal["ts"] > 6 * HOUR:
        try:
            new = fetch_calendar()
            seen = {round(t) for t, _ in cal["ev"]}
            cal["ev"] = [e for e in cal["ev"] if e[0] > now - 60 * DAY] + [list(e) for e in new if round(e[0]) not in seen]
            cal["ts"] = now
        except Exception as e:
            print(f"Nyhetskalender ej nåbar ({type(e).__name__}) – använder reserv")
            cal["ts"] = now - 5 * HOUR   # nytt försök om en timme
    state["cal"] = cal
    y = datetime.fromtimestamp(now, timezone.utc).year
    ev = [(datetime.fromisoformat(d).replace(hour=19, tzinfo=timezone.utc).timestamp(), "Fed-räntebesked") for d in FOMC_DATES]
    nfp = nfp_times(2019, y + 1)
    live = [tuple(e) for e in cal["ev"]]
    # kalenderns jobbsiffror ersätter den uträknade fredagen samma månad
    live_months = {datetime.fromtimestamp(t, timezone.utc).strftime("%Y%m") for t, n in live if "NFP" in n}
    nfp = [e for e in nfp if datetime.fromtimestamp(e[0], timezone.utc).strftime("%Y%m") not in live_months]
    NEWS[:] = sorted(ev + nfp + live)


def se_time(t):
    try:
        from zoneinfo import ZoneInfo
        return datetime.fromtimestamp(t, ZoneInfo("Europe/Stockholm")).strftime("%d/%m kl %H:%M")
    except Exception:
        return datetime.fromtimestamp(t, timezone.utc).strftime("%d/%m kl %H:%M UTC")


def news_near(t):
    for e, name in NEWS:
        if e - NEWS_H <= t <= e + NEWS_H:
            return (e, name)
    return None


def news_ok(t):
    return news_near(t) is None


def check(inst, now, w0, w1):
    """Alla signaler vars candle stängt inom tidsfönstret (w0, w1]."""
    wk = inst["weekend"]
    d1 = clean(fetch_kraken(inst["pair"], 1440), now, DAY, wk)
    h1 = clean(fetch_kraken(inst["pair"], 60), now, HOUR, wk)
    m5 = clean(fetch_kraken(inst["pair"], 5), now, 300, wk) if any(s.startswith("TREND") for s in inst["sleeves"]) else []
    if inst.get("despike"):
        d1, h1, m5 = despike(d1), despike(h1), despike(m5)
    if len(d1) < TREND_DAYS + 30 or len(h1) < 100:
        raise RuntimeError(f"för lite data ({len(d1)} dagar, {len(h1)} timmar)")
    acts, opens, levels = [], [], {}
    in_win = lambda t, length: w0 < t + length <= w1

    if "DIPP" in inst["sleeves"]:      # bekräftad dipp: kollas när varje timme stänger
        ctx = dip_context(h1, d1)
        hatr = [x["atr"] if x else None for x in ctx]
        tgt = lambda i, d: ctx[i]["top"] if d == 1 else ctx[i]["bot"]
        raw = dip_signals(h1, ctx)
        sig = ([0 if e and not news_ok(h1[i]["t"]) else e for i, e in enumerate(raw[0])], raw[1], raw[2])
        for kk in range(len(h1)):
            if in_win(h1[kk]["t"], HOUR):
                e = raw[0][kk]
                if e and sig[0][kk] == 0 and (e == 1 or not inst["long_only"]):
                    pos, _ = replay(h1[:kk + 1], hatr[:kk + 1], *(x[:kk + 1] for x in sig), DIP_STOP, inst["long_only"])
                    if not pos:
                        acts.append({"type": "skip", "dir": e, "sleeve": "DIPP", "price": h1[kk]["c"], "news": news_near(h1[kk]["t"])})
                a, _ = sleeve_actions(inst, h1[:kk + 1], hatr[:kk + 1], tuple(x[:kk + 1] for x in sig), DIP_STOP, "DIPP", tgt)
                acts += a
        _, o = sleeve_actions(inst, h1, hatr, sig, DIP_STOP, "DIPP", tgt)
        opens += [o] if o else []

    datr = wilder_atr(d1)
    for kind, p, k, name in DAILY_SLEEVES:
        if name not in inst["sleeves"]:
            continue
        if kind == "DON":              # trend: direkt när priset rör nivån
            a, o, lv = trend_touch(inst, d1, m5, p, k, name, w0, w1, 300, h1)
            acts += a; levels[name] = lv
        else:                          # momentum: vid dagsstängning
            sig = daily_signals(d1, kind, p)
            if in_win(d1[-1]["t"], DAY):
                a, _ = sleeve_actions(inst, d1, datr, sig, k, name); acts += a
            _, o = sleeve_actions(inst, d1, datr, sig, k, name)
        opens += [o] if o else []
    price = (m5[-1] if m5 and m5[-1]["t"] > h1[-1]["t"] else h1[-1])["c"]
    if inst["mt5"] == "EURUSD":
        EURUSD_RATE["v"] = price
    return {"d1": d1, "price": price, "ctx": day_context(d1)[-1], "levels": levels, "actions": acts, "open": opens}


# ---------------------------------------------------------------- text
def num(x, dec):
    s = f"{x:,.{dec}f}".replace(",", " ").replace(".", ",")
    return s


def pct(x):
    return ("+" if x >= 0 else "−") + num(abs(x), 1) + " %"


def side(inst, d):
    return "KÖP" if d == 1 else "SÄLJ"


def lot_text(inst, dist, sleeve=""):
    """Lotstorlek för cent-kontot (enheter per 1,00 cent-lot: guld 1 oz, BTC 0,01, EURUSD 1 000 EUR)."""
    eur_per_001 = 0.01 * inst["cent_units"] * dist / EURUSD_RATE["v"]   # risk i € för 0,01 cent-lot
    lots = int(ACCOUNT_EUR * RISK * RISK_MULT.get(sleeve, 1.0) / eur_per_001) / 100
    if lots < 0.01:
        r = eur_per_001 / ACCOUNT_EUR
        if r > MAX_RISK:
            return f"Lot: HOPPA ÖVER – minsta lot riskerar {num(r * 100, 1)} % av kontot"
        lots = 0.01
    risk = lots / 0.01 * eur_per_001
    return f"Lot (cent-konto): {num(lots, 2)} → risk ≈ {num(risk, 2)} € ({num(risk / ACCOUNT_EUR * 100, 1)} %)"


def action_text(inst, a):
    t, d, dec = inst["mt5"], a["dir"], inst["dec"]
    if a["type"] == "entry":
        icon = "🟢" if d == 1 else "🔴"
        lines = [f"{icon} {side(inst, d)} {t} ({inst['name']})",
                 f"Pris: {num(a['price'], dec)}",
                 f"Stop loss: {num(a['sl'], dec)}",
                 f"Mål: {num(a['target'], dec)}" if a["target"] else "Mål: inget – vänta på STÄNG-signal",
                 lot_text(inst, abs(a["price"] - a["sl"]), a["sleeve"]),
                 f"Varför: {TYPE_TEXT[a['sleeve']][d]}"]
        return "\n".join(lines)
    if a["type"] == "skip":
        e, name = a["news"] or (0, "stor nyhet")
        when = se_time(e) if e else ""
        return (f"⏸️ HOPPA ÖVER {side(inst, d)} {t} ({inst['name']})\n"
                f"Signal vid {num(a['price'], dec)}, men {name} {when} (svensk tid).\n"
                f"Nya affärer nära stora nyheter gick sämre i testerna – vänta på nästa signal.")
    if a["type"] == "exit":
        return (f"🔵 STÄNG {side(inst, d)} {t} ({inst['name']})\n"
                f"Pris: {num(a['price'], dec)}\nResultat: {pct(a['pct'])}\nVarför: {a['why']} ({a['sleeve']})")
    return (f"⛔ STOP LOSS {t} ({inst['name']})\n"
            f"Ditt {side(inst, d).lower()} stängdes på {num(a['price'], dec)}\nResultat: {pct(a['pct'])}")


def open_text(inst, o):
    return (f"• {side(inst, o['dir'])} {inst['mt5']} ({o['sleeve']}) från {num(o['entry'], inst['dec'])}"
            f" | SL {num(o['sl'], inst['dec'])} | {pct(o['pct'])}")


def trend_text(ctx):
    return "UPP ▲" if ctx and ctx["trend"] == 1 else "NED ▼"


# ---------------------------------------------------------------- diagram
def chart_png(inst, d1, ctx, acts=(), days=120, ax=None, levels=None):
    """Dagscandles med grön/röd bakgrund för trend, dipp-nivå och nya signalers SL/mål."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    own = ax is None
    if own:
        plt.style.use("dark_background")
        fig, ax = plt.subplots(figsize=(8, 4.5), dpi=110)
        fig.patch.set_facecolor("#111418")
    ax.set_facecolor("#111418")
    allctx = day_context(d1)
    B, C = d1[-days:], allctx[-days:]
    n = len(B); dec = inst["dec"]
    for x, cx in enumerate(C):  # trendbakgrund
        if cx:
            ax.axvspan(x - 0.5, x + 0.5, color="#1b5e20" if cx["trend"] == 1 else "#5e1b1b", alpha=0.35, lw=0)
    for x, b in enumerate(B):
        col = "#26a69a" if b["c"] >= b["o"] else "#ef5350"
        ax.plot([x, x], [b["l"], b["h"]], color=col, lw=0.8)
        ax.add_patch(Rectangle((x - 0.35, min(b["o"], b["c"])), 0.7, max(abs(b["c"] - b["o"]), 1e-12), color=col))
    fs = 8 if own else 6

    def hline(y, col, txt, ls="-."):
        ax.hlines(y, -0.5, n - 0.5, color=col, lw=1, ls=ls)
        ax.text(n + 0.5, y, f" {txt} {num(y, dec)}", color=col, va="center", fontsize=fs)
    has_entry = any(a["type"] == "entry" for a in acts)
    if ctx and not has_entry and "DIPP" in inst["sleeves"]:
        if ctx["trend"] == 1:
            hline(ctx["dip"], "#4fc3f7", "Dippköp under")
        elif not inst["long_only"]:
            hline(ctx["rally"], "#ffb74d", "Sälj över")
    lvs = [(levels or {})[k] for k in ("TREND10", "TREND20", "TREND55") if (levels or {}).get(k)]
    lv20 = min(lvs, key=lambda x: x["hi"]) if lvs else None   # närmaste trendköpnivå
    if lv20 and not has_entry:
        hline(lv20["hi"], "#ce93d8", "Trendköp över", ":")
    for a in acts:
        if a["type"] == "entry":
            hline(a["sl"], "#ef5350", "Stop loss", "--")
            if a["target"]:
                hline(a["target"], "#66bb6a", "Mål", "--")
            ax.annotate("KÖP" if a["dir"] == 1 else "SÄLJ", (n - 1, a["price"]), xytext=(n - 12, a["price"]),
                        color="#ffffff", fontsize=fs + 1, fontweight="bold", va="center",
                        arrowprops=dict(arrowstyle="->", color="#ffffff"))
    col = "#26a69a" if ctx and ctx["trend"] == 1 else "#ef5350"
    ax.set_title(f"{inst['mt5']} ({inst['name']}) – Trend: {trend_text(ctx)}   nu {num(B[-1]['c'], dec)}",
                 color=col, fontsize=12 if own else 8, loc="left")
    ax.set_xlim(-1, n + (14 if own else 18))
    ticks = list(range(0, n, 30 if own else 40))
    ax.set_xticks(ticks)
    ax.set_xticklabels([datetime.fromtimestamp(B[t]["t"], timezone.utc).strftime("%d %b") for t in ticks], fontsize=fs)
    ax.tick_params(colors="#9aa0a6", labelsize=fs)
    ax.grid(alpha=0.12)
    for s in ax.spines.values():
        s.set_color("#333")
    if own:
        ax.text(0.01, 0.02, "Grön bakgrund = upptrend, röd = nedtrend", transform=ax.transAxes, fontsize=7, color="#9aa0a6")
        fig.tight_layout()
        buf = io.BytesIO(); fig.savefig(buf, format="png"); plt.close(fig)
        return buf.getvalue()


def overview_png(items):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.style.use("dark_background")
    rows = (len(items) + 1) // 2
    fig, axs = plt.subplots(rows, 2, figsize=(10, 2.6 * rows), dpi=100, squeeze=False)
    fig.patch.set_facecolor("#111418")
    for k, ax in enumerate(axs.flat):
        if k < len(items):
            inst, res = items[k]
            chart_png(inst, res["d1"], res["ctx"], (), days=90, ax=ax, levels=res.get("levels"))
        else:
            ax.axis("off")
    fig.tight_layout()
    buf = io.BytesIO(); fig.savefig(buf, format="png"); plt.close(fig)
    return buf.getvalue()


# ---------------------------------------------------------------- telegram
def tg_targets():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chats = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]
    return token, chats


def tg_call(token, method, data, files=None):
    url = f"https://api.telegram.org/bot{token}/{method}"
    if files:
        bnd = uuid.uuid4().hex; body = io.BytesIO()
        for k, v in data.items():
            body.write(f"--{bnd}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
        for k, (fname, content) in files.items():
            body.write(f"--{bnd}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{fname}\"\r\n"
                       f"Content-Type: image/png\r\n\r\n".encode())
            body.write(content); body.write(b"\r\n")
        body.write(f"--{bnd}--\r\n".encode())
        req = urllib.request.Request(url, data=body.getvalue(), headers={"Content-Type": f"multipart/form-data; boundary={bnd}"})
    else:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode())
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r).get("ok", False)


def send(text, png=None, save_as=None):
    """Skicka bild med text (eller bara text). Utan Telegram: skriv ut och spara bilden lokalt."""
    print("\n" + text)
    token, chats = tg_targets()
    if not token or not chats:
        if png and save_as:
            open(save_as, "wb").write(png); print(f"(bild sparad: {save_as})")
        print("(Telegram ej konfigurerat – ingen notis skickad)")
        return True
    ok = True
    for chat in chats:
        try:
            if png and len(text) <= 1024:
                ok &= tg_call(token, "sendPhoto", {"chat_id": chat, "caption": text}, {"photo": ("chart.png", png)})
            else:
                if png:
                    ok &= tg_call(token, "sendPhoto", {"chat_id": chat}, {"photo": ("chart.png", png)})
                ok &= tg_call(token, "sendMessage", {"chat_id": chat, "text": text})
        except Exception as e:  # skriv inte ut token
            print(f"Telegram-fel för chat {chat}: {type(e).__name__}")
            ok = False
    return ok


def safe_png(fn, *args):
    try:
        return fn(*args)
    except Exception as e:  # diagram får aldrig stoppa en signal
        print(f"Diagramfel: {type(e).__name__}: {e}")
        return None


# ---------------------------------------------------------------- main
def demo(now):
    """Skickar påhittade exempel på alla meddelandetyper, med dagens riktiga grafer. Rör inte sparat läge."""
    data = {}
    for inst in INSTRUMENTS:
        data[inst["mt5"]] = (inst, check(inst, now, now, now)); time.sleep(0.5)
    def ex(sym, a):
        inst, r = data[sym]; c = r["ctx"]; px = r["price"]
        a = a(px, c["atr"], c)
        text = "🧪 EXEMPEL – ingen riktig signal\n\n" + action_text(inst, a)
        png = safe_png(chart_png, inst, r["d1"], c, [a] if a["type"] != "skip" else [], 120, None, r.get("levels"))
        return send(text, png, f"exempel_{sym}_{a['type']}.png")
    ok = send("🧪 Här kommer exempel på hur signalerna ser ut. Inget av detta är riktiga signaler.")
    ok &= ex("BTCUSD", lambda px, atr, c: {"type": "entry", "dir": 1, "sleeve": "DIPP", "price": px,
                                         "sl": px - DIP_STOP * atr, "target": max(c["top"], px + atr)})
    ok &= ex("EURUSD", lambda px, atr, c: {"type": "entry", "dir": -1, "sleeve": "DIPP", "price": px,
                                         "sl": px + DIP_STOP * atr, "target": min(c["bot"], px - atr)})
    ok &= ex("BTCUSD", lambda px, atr, c: {"type": "entry", "dir": 1, "sleeve": "TREND20", "price": px,
                                         "sl": px - 2 * atr, "target": None})
    ok &= ex("XAUUSD", lambda px, atr, c: {"type": "exit", "dir": 1, "sleeve": "DIPP", "price": px,
                                         "pct": 6.8, "why": "målet nått"})
    ok &= ex("EURUSD", lambda px, atr, c: {"type": "stop", "dir": -1, "sleeve": "DIPP", "price": px, "pct": -1.9})
    ok &= ex("XAUUSD", lambda px, atr, c: {"type": "skip", "dir": 1, "sleeve": "DIPP", "price": px,
                                         "news": (now + 20 * HOUR, "Fed-räntebesked")})
    if not ok:
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--always", action="store_true", help="skicka översikt även utan signaler (test)")
    ap.add_argument("--demo", action="store_true", help="skicka exempel på alla signaltyper (test)")
    a = ap.parse_args()
    now = datetime.now(timezone.utc).timestamp()
    if a.demo:
        return demo(now)
    step = CHECK_MIN * 60
    w1 = now // step * step
    state_file = os.environ.get("QE_STATE_FILE", "")
    state = {}
    if state_file and os.path.exists(state_file):
        try:
            state = json.load(open(state_file))
        except Exception:
            state = {}
    last = state.get("last_w1")
    # minne av skickade signaler: samma signal (marknad + typ + riktning + strategi) skickas max en gång per 20 h
    sent = {k: v for k, v in state.get("sent", {}).items() if now - v < 3 * DAY}
    load_news(state, now)
    # fönster = från förra körningens slut (max 6 timmar bakåt), så inget missas eller skickas dubbelt
    w0 = last if last and w1 - 6 * HOUR <= last <= w1 else w1 - step
    t20 = w1 - w1 % DAY + 20 * HOUR; t20 -= DAY if t20 > w1 else 0     # senaste kl 20 UTC
    weekly = w0 < t20 <= w1 and datetime.fromtimestamp(t20, timezone.utc).weekday() == 4  # fredag
    print(f"Kontrollerar {datetime.fromtimestamp(w0, timezone.utc):%Y-%m-%d %H:%M} – {datetime.fromtimestamp(w1, timezone.utc):%H:%M} UTC")

    results, errors, ok = [], [], True
    for inst in INSTRUMENTS:
        res = None
        for attempt in range(2):  # ett nytt försök vid nätverksfel
            try:
                res = check(inst, now, w0, w1); break
            except Exception as e:
                res = {"error": f"{type(e).__name__}: {e}"}
                time.sleep(2)
        time.sleep(0.5)
        if "error" in res:
            print(f"[{inst['mt5']}] FEL {res['error']}")
            errors.append(f"{inst['mt5']}: {res['error']}"); continue
        print(f"[{inst['mt5']}] pris {res['price']} trend {trend_text(res['ctx'])} "
              f"signaler {len(res['actions'])} öppna {len(res['open'])}")
        results.append((inst, res))

    sent_any = False
    for inst, res in results:
        fresh = []
        for x in res["actions"]:
            key = f"{inst['mt5']}|{x['sleeve']}|{x['type']}|{x['dir']}"
            if now - sent.get(key, 0) < 20 * HOUR:
                print(f"[{inst['mt5']}] redan skickad, hoppar över: {key}")
                continue
            sent[key] = now; fresh.append(x)
        if not fresh:
            continue
        text = "\n\n".join(action_text(inst, x) for x in fresh)
        png = safe_png(chart_png, inst, res["d1"], res["ctx"], [x for x in fresh if x["type"] != "skip"], 120, None, res.get("levels"))
        ok &= send(text, png, f"signal_{inst['mt5']}.png"); sent_any = True

    all_err = errors and len(errors) == len(INSTRUMENTS)
    if all_err and now - state.get("err_ts", 0) < 6 * HOUR and not a.always:
        print("Datafel igen – felmeddelande redan skickat senaste 6 h.")
    elif all_err:
        state["err_ts"] = now
        ok &= send("QuantEdge: datafel – ingen signalkontroll denna gång.\n" + "\n".join(errors))
    elif a.always or (weekly and not sent_any):
        lines = ["📊 Veckoöversikt" if weekly and not a.always else "📊 Översikt", ""]
        lines += [f"{i['mt5']}: trend {trend_text(r['ctx'])}" for i, r in results]
        opens = [open_text(i, o) for i, r in results for o in r["open"]]
        lines += ["", "Öppna positioner:"] + opens if opens else ["", "Inga öppna positioner."]
        if errors:
            lines += ["", "Datafel: " + "; ".join(errors)]
        png = safe_png(overview_png, results)
        ok &= send("\n".join(lines), png, "oversikt.png")
    elif not sent_any:
        print("Inga nya signaler – ingen notis skickad.")
    if not ok:
        sys.exit(1)
    if state_file:
        # vid datafel flyttas inte fönstret fram: nästa körning tittar om på samma tid (minnet stoppar dubbletter)
        state.update(last_w1=w0 if errors else w1, sent=sent)
        json.dump(state, open(state_file, "w"))


if __name__ == "__main__":
    main()
