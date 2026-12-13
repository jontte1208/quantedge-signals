#!/usr/bin/env python3
"""QuantEdge signalkontroll för GULD och DOLLARN (endast notiser, inga ordrar).

Hämtar stängda H4-candles från Kraken (publika data, inget konto behövs):
  - Guld:   PAXG/USD (token som följer 1 troy ounce guld, handlas dygnet runt)
  - Dollar: EUR/USD  (SÄLJ EUR/USD = dollarn stärks, KÖP EUR/USD = dollarn försvagas)
Spelar upp strategin (Donchian 20/55/100 + EMA 20/100, stop 2×ATR20) och skickar
KÖP/SÄLJ/STÄNG/STOP LOSS-signaler som är aktuella nu till Telegram.

Miljövariabler:
  TELEGRAM_BOT_TOKEN  token från @BotFather
  TELEGRAM_CHAT_ID    en eller flera chat-id:n, kommaseparerade
Utan dessa skrivs bara resultatet ut i terminalen.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

SLEEVES = [("DON", 20, 0, 2.0), ("DON", 55, 0, 2.0), ("DON", 100, 0, 2.0), ("EMA", 20, 100, 2.0)]
ATR_N = 20
H4 = 4 * 3600

# namn, Kraken-par, decimaler, enhet för positionsstorlek, beskrivning av riktning
INSTRUMENTS = [
    {"name": "GULD", "pair": "PAXGUSD", "dec": 0, "unit": "oz", "label": {1: "KÖP GULD", -1: "SÄLJ GULD"}},
    {"name": "DOLLAR", "pair": "EURUSD", "dec": 4, "unit": "EUR",
     "label": {1: "SÄLJ DOLLAR (KÖP EUR/USD)", -1: "KÖP DOLLAR (SÄLJ EUR/USD)"}},
]


def fetch_kraken(pair):
    url = f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval=240"
    req = urllib.request.Request(url, headers={"User-Agent": "quantedge-signal-checker"})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.load(r)
    if d.get("error"):
        raise RuntimeError(d["error"])
    key = [k for k in d["result"] if k != "last"][0]
    bars = [{"t": int(x[0]), "o": float(x[1]), "h": float(x[2]), "l": float(x[3]), "c": float(x[4])}
            for x in d["result"][key]]
    now = datetime.now(timezone.utc).timestamp()
    return [b for b in bars if b["t"] + H4 <= now]


def wilder_atr(bars, n=ATR_N):
    out, a = [], None
    for i, b in enumerate(bars):
        tr = b["h"] - b["l"] if i == 0 else max(b["h"], bars[i - 1]["c"]) - min(b["l"], bars[i - 1]["c"])
        a = tr if a is None else a + (tr - a) / n
        out.append(a if i >= n - 1 else None)
    return out


def ema(vals, span):
    al, e, out = 2.0 / (span + 1), None, []
    for i, v in enumerate(vals):
        e = v if e is None else e + al * (v - e)
        out.append(e if i >= span - 1 else None)
    return out


def sleeve_signals(bars, kind, p1, p2):
    n = len(bars)
    entry, xl, xs = [0] * n, [False] * n, [False] * n
    c = [b["c"] for b in bars]
    if kind == "DON":
        xn = max(p1 // 2, 5)
        for i in range(n):
            if i >= p1:
                hi = max(b["h"] for b in bars[i - p1:i]); lo = min(b["l"] for b in bars[i - p1:i])
                entry[i] = 1 if c[i] > hi else (-1 if c[i] < lo else 0)
            if i >= xn:
                xl[i] = c[i] < min(b["l"] for b in bars[i - xn:i])
                xs[i] = c[i] > max(b["h"] for b in bars[i - xn:i])
    else:
        f, s = ema(c, p1), ema(c, p2)
        prev = 0
        for i in range(n):
            st = 0 if f[i] is None or s[i] is None else (1 if f[i] > s[i] else (-1 if f[i] < s[i] else 0))
            entry[i] = 1 if (st > 0 and prev <= 0) else (-1 if (st < 0 and prev >= 0) else 0)
            xl[i], xs[i] = st < 0, st > 0
            prev = st
    return entry, xl, xs


def replay(bars, atr, kind, p1, p2, k):
    entry, xl, xs = sleeve_signals(bars, kind, p1, p2)
    d, ep, stop, ev = 0, 0.0, 0.0, []
    for i in range(1, len(bars)):
        b = bars[i]
        if d == 1 and (xl[i - 1] or entry[i - 1] == -1) or d == -1 and (xs[i - 1] or entry[i - 1] == 1):
            ev.append((i, "exit", d, b["o"])); d = 0
        if d == 0 and entry[i - 1] != 0 and atr[i - 1]:
            d, ep = entry[i - 1], b["o"]
            stop = ep - d * k * atr[i - 1]
            ev.append((i, "entry", d, ep))
        if d == 1 and b["l"] <= stop or d == -1 and b["h"] >= stop:
            ev.append((i, "stop", d, min(b["o"], stop) if d == 1 else max(b["o"], stop))); d = 0
    pos = {"dir": d, "entry": ep, "stop": stop} if d else None
    return pos, ev, entry, xl, xs


def due_actions(inst, bars, equity, risk):
    atr = wilder_atr(bars)
    last = len(bars) - 1
    lab, dec, unit = inst["label"], inst["dec"], inst["unit"]
    fmt = lambda x: f"{x:,.{dec}f}"
    acts, open_pos = [], []
    for kind, p1, p2, k in SLEEVES:
        name = f"DON{p1}" if kind == "DON" else f"EMA{p1}/{p2}"
        pos, ev, entry, xl, xs = replay(bars, atr, kind, p1, p2, k)
        for (i, typ, d, px) in ev:
            if i == last and typ == "stop":
                acts.append(f"STOP LOSS nådd {lab[d]} {name} ≈ {fmt(px)}")
        c = bars[last]["c"]
        if pos and (pos["dir"] == 1 and (xl[last] or entry[last] == -1) or pos["dir"] == -1 and (xs[last] or entry[last] == 1)):
            r = (c - pos["entry"]) * pos["dir"] / abs(pos["entry"] - pos["stop"])
            acts.append(f"STÄNG {lab[pos['dir']]} {name} ≈ {fmt(c)} ({r:+.2f} R)")
            pos = None
        if pos is None and entry[last] != 0 and atr[last]:
            d = entry[last]
            dist = k * atr[last]
            sl = c - d * dist
            size = equity * risk / len(SLEEVES) / dist
            size_s = f"{size:.3f} {unit}" if unit == "oz" else f"{size:,.0f} {unit}"
            acts.append(f"{lab[d]} {name} ≈ {fmt(c)} SL {fmt(sl)} | {size_s} (konto {equity:,.0f} USD)")
        elif pos:
            open_pos.append(f"{lab[pos['dir']]} {name} från {fmt(pos['entry'])} SL {fmt(pos['stop'])}")
    return acts, open_pos


def check(inst, equity, risk):
    bars = fetch_kraken(inst["pair"])
    if len(bars) < 600:
        return {"error": f"bara {len(bars)} candles"}
    closed = datetime.fromtimestamp(bars[-1]["t"] + H4, timezone.utc)
    stale = (datetime.now(timezone.utc) - closed).total_seconds() > 5 * 3600
    if stale:  # t.ex. helg för valutor: ingen ny candle = inga nya signaler
        return {"closed": f"{closed:%Y-%m-%d %H:%M}", "stale": True, "actions": [], "open": []}
    acts, open_pos = due_actions(inst, bars, equity, risk)
    return {"closed": f"{closed:%Y-%m-%d %H:%M}", "close": bars[-1]["c"], "actions": acts, "open": open_pos}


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
    ap.add_argument("--equity", type=float, default=float(os.environ.get("QE_EQUITY", 10000)))
    ap.add_argument("--risk", type=float, default=float(os.environ.get("QE_RISK", 0.0025)))
    ap.add_argument("--always", action="store_true", help="skicka notis även när det inte finns signaler (test)")
    a = ap.parse_args()

    lines, errors, n_acts, times = [], [], 0, []
    for inst in INSTRUMENTS:
        res = None
        for _ in range(2):  # ett nytt försök vid nätverksfel
            try:
                res = check(inst, a.equity, a.risk); break
            except Exception as e:
                res = {"error": f"{type(e).__name__}: {e}"}
        print(f"[{inst['name']}] {json.dumps(res, ensure_ascii=False)}")
        if "error" in res:
            errors.append(f"{inst['name']}: {res['error']}"); continue
        times.append(res["closed"])
        if res["actions"]:
            n_acts += len(res["actions"])
            lines.extend(res["actions"])

    t = max(times) if times else "?"
    if n_acts:
        msg = [f"QuantEdge Guld/Dollar H4 ({t} UTC) – {n_acts} signal(er)"] + lines
        if errors:
            msg.append("Datafel: " + "; ".join(errors))
        msg.append("Ej verifierad strategi – ditt eget beslut. Lägg alltid in stop loss.")
        text = "\n".join(msg)
    elif errors and len(errors) == len(INSTRUMENTS):
        text = "QuantEdge: datafel – ingen signalkontroll denna gång (" + "; ".join(errors) + ")"
    elif a.always:
        text = f"Inga nya signaler för guld eller dollar (H4 {t} UTC)."
    else:
        text = None

    if text:
        print("\n" + text)
        if not send_telegram(text):
            sys.exit(1)
    else:
        print(f"\nInga nya signaler (H4 {t} UTC) – ingen notis skickad.")


if __name__ == "__main__":
    main()
