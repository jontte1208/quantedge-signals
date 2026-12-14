#!/usr/bin/env python3
"""QuantEdge signalbot för GULD och DOLLARN (endast notiser, inga ordrar).

Körs varje timme (mån–fre). Hämtar candles från Kraken (publika data, inget konto behövs):
  - Guld:   PAXG/USD som pris för XAUUSD (PAXG = 1 troy ounce guld)
  - Dollar: EUR/USD  (KÖP DOLLAR = sälj EURUSD, SÄLJ DOLLAR = köp EURUSD)

Strategi (vald efter backtest på guld 2019–2026 med MT5-kostnader, se research/):
  DIPP (kollas varje timme – signal mitt på dagen):
      I upptrend (priset högre än för 120 dagar sedan): köp när priset fallit 2,5×ATR(dag)
      under högsta dagsstängning senaste 10 dagar. Sälj när priset är tillbaka på toppen
      (målet) eller trenden vänder. Stop loss 2,5×ATR.
      Dollar även omvänt: i nedtrend sälj rekyler uppåt.
  TREND20 / TREND55 (kollas vid dagsstängning 00 UTC): Turtle-utbrott över högsta high
      senaste 20/55 dagar, ut under lägsta low senaste 10/27 dagar. Stop 2×ATR.
  MOMENTUM (vid dagsstängning): med i 120-dagarstrenden. Stop 5×ATR.
  Guld: endast köp. Dollar: båda riktningar.

Miljövariabler: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (kommaseparerade id).
Utan dem skrivs resultatet bara ut i terminalen.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

DAY, HOUR = 86400, 3600
ATR_N = 20
DIP_K, DIP_LOOK, DIP_STOP, TREND_DAYS = 2.5, 10, 2.5, 120

INSTRUMENTS = [
    {"name": "GULD", "pair": "PAXGUSD", "dec": 1, "long_only": True,
     "label": {1: "KÖP GULD (XAUUSD)", -1: "SÄLJ GULD (XAUUSD)"}},
    {"name": "DOLLAR", "pair": "EURUSD", "dec": 5, "long_only": False,
     "label": {1: "SÄLJ DOLLAR (KÖP EURUSD)", -1: "KÖP DOLLAR (SÄLJ EURUSD)"}},
]
DAILY_SLEEVES = [("DON", 20, 2.0, "TREND20"), ("DON", 55, 2.0, "TREND55"), ("MOM", TREND_DAYS, 5.0, "MOMENTUM")]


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


def clean(bars, now, length):
    """Endast stängda candles, och inga lördagar/söndagar (MT5-marknaden är stängd då)."""
    return [b for b in bars if b["t"] + length <= now
            and datetime.fromtimestamp(b["t"], timezone.utc).weekday() < 5]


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


def dip_context(h1, d1):
    """För varje timcandle: värden från senaste STÄNGDA dag (trend, ATR, 10-dagars topp/botten)."""
    c = [b["c"] for b in d1]; atr = wilder_atr(d1)
    per_day = []
    for j in range(len(d1)):
        ok = j >= max(TREND_DAYS, DIP_LOOK - 1) and atr[j] is not None
        per_day.append({"trend": (1 if c[j] > c[j - TREND_DAYS] else -1), "atr": atr[j],
                        "top": max(c[j - DIP_LOOK + 1:j + 1]), "bot": min(c[j - DIP_LOOK + 1:j + 1])} if ok else None)
    out, j = [], -1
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
        if x["trend"] == 1 and c < x["top"] - DIP_K * x["atr"]:
            entry[i] = 1
        if x["trend"] == -1 and c > x["bot"] + DIP_K * x["atr"]:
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


# ---------------------------------------------------------------- notiser
def sleeve_actions(inst, bars, atr, sig, k, name, target=None):
    """Åtgärder för sista stängda candle + ev. öppen position."""
    entry, xl, xs = sig
    last = len(bars) - 1
    lab, dec = inst["label"], inst["dec"]
    fmt = lambda x: f"{x:,.{dec}f}"
    c = bars[last]["c"]
    pos, ev = replay(bars, atr, entry, xl, xs, k, inst["long_only"])
    acts, opened = [], None
    for (i, typ, d, px, ep, st) in ev:
        if i == last and typ == "stop":
            acts.append(f"⛔ STOP LOSS nådd: {lab[d]} {name} ≈ {fmt(px)} ({(px - ep) * d / abs(ep - st):+.1f} R)")
    if pos and ((pos["dir"] == 1 and (xl[last] or entry[last] == -1)) or (pos["dir"] == -1 and (xs[last] or entry[last] == 1))):
        r = (c - pos["entry"]) * pos["dir"] / abs(pos["entry"] - pos["stop"])
        why = "målet nått" if target and ((pos["dir"] == 1 and c >= target(last, 1)) or (pos["dir"] == -1 and c <= target(last, -1))) else "signalen vände"
        acts.append(f"🔵 STÄNG {lab[pos['dir']]} {name} ≈ {fmt(c)} – {why} ({r:+.1f} R)")
        pos = None
    ok = entry[last] == 1 or (entry[last] == -1 and not inst["long_only"])
    if pos is None and ok and atr[last]:
        d = entry[last]; sl = c - d * k * atr[last]
        icon = "🟢" if lab[d].startswith("KÖP") else "🔴"
        tgt = f" | Mål {fmt(target(last, d))}" if target else ""
        acts.append(f"{icon} {lab[d]} – {name}\n   Pris ≈ {fmt(c)} | Stop loss {fmt(sl)}{tgt}")
    elif pos:
        r = (c - pos["entry"]) * pos["dir"] / abs(pos["entry"] - pos["stop"])
        opened = f"{lab[pos['dir']]} {name} från {fmt(pos['entry'])}, SL {fmt(pos['stop'])}, nu {r:+.1f} R"
    return acts, opened


def check(inst, now, daily_run):
    d1 = clean(fetch_kraken(inst["pair"], 1440), now, DAY)
    h1 = clean(fetch_kraken(inst["pair"], 60), now, HOUR)
    if len(d1) < TREND_DAYS + 30 or len(h1) < 100:
        return {"error": f"för lite data ({len(d1)} dagar, {len(h1)} timmar)"}
    acts, opens = [], []
    fresh_h = now - (h1[-1]["t"] + HOUR) < 2 * HOUR
    fresh_d = now - (d1[-1]["t"] + DAY) < 6 * HOUR

    ctx = dip_context(h1, d1)
    hatr = [x["atr"] if x else None for x in ctx]
    tgt = lambda i, d: ctx[i]["top"] if d == 1 else ctx[i]["bot"]
    a, o = sleeve_actions(inst, h1, hatr, dip_signals(h1, ctx), DIP_STOP, "DIPP", tgt)
    acts += a if fresh_h else []
    opens += [o] if o else []

    datr = wilder_atr(d1)
    for kind, p, k, name in DAILY_SLEEVES:
        a, o = sleeve_actions(inst, d1, datr, daily_signals(d1, kind, p), k, name)
        acts += a if (daily_run and fresh_d) else []
        opens += [o] if o else []
    return {"price": h1[-1]["c"], "hour": f"{datetime.fromtimestamp(h1[-1]['t'] + HOUR, timezone.utc):%Y-%m-%d %H:%M}",
            "actions": acts, "open": opens}


def send_telegram(text):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chats = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]
    if not token or not chats:
        print("(Telegram ej konfigurerat – ingen notis skickad)")
        return True
    ok = True
    for chat in chats:
        data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
        try:
            with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=30) as r:
                ok &= json.load(r).get("ok", False)
        except Exception as e:  # skriv inte ut token
            print(f"Telegram-fel för chat {chat}: {type(e).__name__}")
            ok = False
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--always", action="store_true", help="skicka status även utan signaler (test)")
    a = ap.parse_args()
    now_dt = datetime.now(timezone.utc); now = now_dt.timestamp()
    daily_run = now_dt.hour == 0                       # dagsstängning 00 UTC
    weekly = now_dt.weekday() == 4 and now_dt.hour == 20  # fredag kväll = veckostatus

    acts, opens, errors, stamp = [], [], [], "?"
    for inst in INSTRUMENTS:
        res = None
        for _ in range(2):  # ett nytt försök vid nätverksfel
            try:
                res = check(inst, now, daily_run); break
            except Exception as e:
                res = {"error": f"{type(e).__name__}: {e}"}
        print(f"[{inst['name']}] {json.dumps(res, ensure_ascii=False)}")
        if "error" in res:
            errors.append(f"{inst['name']}: {res['error']}"); continue
        stamp = res["hour"]
        acts += res["actions"]; opens += res["open"]

    status = ["Öppna positioner:"] + [f"• {o}" for o in opens] if opens else ["Inga öppna positioner."]
    if acts:
        msg = [f"QuantEdge – {stamp} UTC – {len(acts)} signal(er)", ""] + acts + [""] + status
        if errors:
            msg.append("Datafel: " + "; ".join(errors))
        msg.append("\nRiskera högst 0,5–1 % av kontot per signal. Lägg alltid in stop loss.")
        text = "\n".join(msg)
    elif errors and len(errors) == len(INSTRUMENTS):
        text = "QuantEdge: datafel – ingen signalkontroll denna gång (" + "; ".join(errors) + ")"
    elif a.always or weekly:
        head = "Veckostatus" if weekly and not a.always else "Status"
        text = "\n".join([f"QuantEdge {head} ({stamp} UTC) – inga nya signaler.", ""] + status)
    else:
        text = None

    if text:
        print("\n" + text)
        if not send_telegram(text):
            sys.exit(1)
    else:
        print(f"\nInga nya signaler ({stamp} UTC) – ingen notis skickad.")


if __name__ == "__main__":
    main()
