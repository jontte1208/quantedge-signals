#!/usr/bin/env python3
"""QuantEdge signalbot för GULD och DOLLARN (endast notiser, inga ordrar).

Kör en gång per dag efter dagsstängning (00:00 UTC). Hämtar dagscandles från Kraken
(publika data, inget konto behövs):
  - Guld:   PAXG/USD som pris för XAUUSD (PAXG = 1 troy ounce guld)
  - Dollar: EUR/USD  (KÖP DOLLAR = sälj EURUSD, SÄLJ DOLLAR = köp EURUSD)

Strategi (vald efter backtest 2019–2026 på guld med MT5-kostnader, se research/):
  GULD, endast köp, tre delar med lika risk:
    TREND20/TREND55  Turtle-utbrott: köp när close > högsta high senaste 20/55 dagar.
                     Sälj när close < lägsta low senaste 10/27 dagar. Stop 2×ATR(20).
    MOMENTUM         Köp när close > close för 120 dagar sedan, sälj när den vänder. Stop 5×ATR.
    DIPP             I upptrend (momentum positivt): köp när close fallit 2×ATR under högsta
                     close senaste 10 dagar. Sälj när priset är tillbaka på den toppen
                     eller trenden vänder. Stop 2,5×ATR.
  DOLLAR, båda riktningar: TREND20, TREND55 och MOMENTUM (ej backtestat på lång EURUSD-data).

Miljövariabler:
  TELEGRAM_BOT_TOKEN  token från @BotFather
  TELEGRAM_CHAT_ID    en eller flera chat-id:n, kommaseparerade
  QE_EQUITY           kontostorlek i USD (standard 10000)
  QE_RISK             risk per signal som andel av kontot (standard 0.005 = 0,5 %)
Utan Telegram-variablerna skrivs resultatet bara ut i terminalen.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

DAY = 86400
ATR_N = 20

# kind, parameter, stop i ATR, namn
GOLD_SLEEVES = [("DON", 20, 2.0, "TREND20"), ("DON", 55, 2.0, "TREND55"),
                ("MOM", 120, 5.0, "MOMENTUM"), ("DIP", 120, 2.5, "DIPP")]
FX_SLEEVES = [("DON", 20, 2.0, "TREND20"), ("DON", 55, 2.0, "TREND55"), ("MOM", 120, 5.0, "MOMENTUM")]

INSTRUMENTS = [
    {"name": "GULD", "mt5": "XAUUSD", "pair": "PAXGUSD", "dec": 1, "contract": 100, "unit": "oz",
     "long_only": True, "sleeves": GOLD_SLEEVES,
     "label": {1: "KÖP GULD (XAUUSD)", -1: "SÄLJ GULD (XAUUSD)"}},
    {"name": "DOLLAR", "mt5": "EURUSD", "pair": "EURUSD", "dec": 5, "contract": 100000, "unit": "EUR",
     "long_only": False, "sleeves": FX_SLEEVES,
     "label": {1: "SÄLJ DOLLAR (KÖP EURUSD)", -1: "KÖP DOLLAR (SÄLJ EURUSD)"}},
]


# ---------------------------------------------------------------- data
def fetch_kraken_daily(pair):
    url = f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval=1440"
    req = urllib.request.Request(url, headers={"User-Agent": "quantedge-signal-checker"})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.load(r)
    if d.get("error"):
        raise RuntimeError(d["error"])
    key = [k for k in d["result"] if k != "last"][0]
    bars = [{"t": int(x[0]), "o": float(x[1]), "h": float(x[2]), "l": float(x[3]), "c": float(x[4])}
            for x in d["result"][key]]
    return clean_daily(bars, datetime.now(timezone.utc).timestamp())


def clean_daily(bars, now):
    """Endast stängda dagar, och inga lördagar/söndagar (MT5-marknaden är stängd då)."""
    return [b for b in bars if b["t"] + DAY <= now
            and datetime.fromtimestamp(b["t"], timezone.utc).weekday() < 5]


# ---------------------------------------------------------------- indikatorer
def wilder_atr(bars, n=ATR_N):
    out, a = [], None
    for i, b in enumerate(bars):
        tr = b["h"] - b["l"] if i == 0 else max(b["h"], bars[i - 1]["c"]) - min(b["l"], bars[i - 1]["c"])
        a = tr if a is None else a + (tr - a) / n
        out.append(a if i >= n - 1 else None)
    return out


def signals(bars, atr, kind, p):
    """entry[i] in {-1,0,1} och exit-flaggor vid stängning av dag i."""
    n = len(bars); c = [b["c"] for b in bars]
    entry, xl, xs = [0] * n, [False] * n, [False] * n
    if kind == "DON":
        xn = max(p // 2, 5)
        for i in range(n):
            if i >= p:
                hi = max(b["h"] for b in bars[i - p:i]); lo = min(b["l"] for b in bars[i - p:i])
                entry[i] = 1 if c[i] > hi else (-1 if c[i] < lo else 0)
            if i >= xn:
                xl[i] = c[i] < min(b["l"] for b in bars[i - xn:i])
                xs[i] = c[i] > max(b["h"] for b in bars[i - xn:i])
    elif kind == "MOM":
        for i in range(p, n):
            s = 1 if c[i] > c[i - p] else -1
            entry[i] = s; xl[i] = s < 0; xs[i] = s > 0
    elif kind == "DIP":
        look, k = 10, 2.0
        for i in range(max(p, look), n):
            if atr[i] is None:
                continue
            up = c[i] > c[i - p]
            top = max(c[i - look:i])
            if up and c[i] < top - k * atr[i]:
                entry[i] = 1
            xl[i] = c[i] >= top or not up
    return entry, xl, xs


def replay(bars, atr, kind, p, k, long_only):
    """Spelar upp strategin dag för dag: signal vid stängning, affär på nästa dags öppning,
    stop loss kontrolleras inom dagen. Samma logik som backtesten i research/."""
    entry, xl, xs = signals(bars, atr, kind, p)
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
    return pos, ev, entry, xl, xs


# ---------------------------------------------------------------- notiser
def lots_text(inst, dist, equity, risk):
    risk_usd = equity * risk
    lots = risk_usd / dist / inst["contract"]
    lots_r = int(lots * 100) / 100
    if lots_r >= 0.01:
        return f"{lots_r:.2f} lot (risk {risk * 100:.2f} % ≈ {lots_r * inst['contract'] * dist:,.0f} USD)"
    real = 0.01 * inst["contract"] * dist / equity * 100
    return f"0.01 lot = minsta storlek, ger risk {real:.1f} % av kontot ({0.01 * inst['contract'] * dist:,.0f} USD) – överväg att avstå"


def due_actions(inst, bars, equity, risk):
    atr = wilder_atr(bars)
    last = len(bars) - 1
    lab, dec = inst["label"], inst["dec"]
    fmt = lambda x: f"{x:,.{dec}f}"
    c = bars[last]["c"]
    acts, open_pos = [], []
    for kind, p, k, name in inst["sleeves"]:
        pos, ev, entry, xl, xs = replay(bars, atr, kind, p, k, inst["long_only"])
        for (i, typ, d, px, ep, st) in ev:
            if i == last and typ == "stop":
                r = (px - ep) * d / abs(ep - st)
                acts.append(f"⛔ STOP LOSS nådd: {lab[d]} {name} ≈ {fmt(px)} ({r:+.1f} R)")
        if pos and ((pos["dir"] == 1 and (xl[last] or entry[last] == -1)) or
                    (pos["dir"] == -1 and (xs[last] or entry[last] == 1))):
            r = (c - pos["entry"]) * pos["dir"] / abs(pos["entry"] - pos["stop"])
            acts.append(f"🔵 STÄNG {lab[pos['dir']]} {name} ≈ {fmt(c)} ({r:+.1f} R)")
            pos = None
        ok = entry[last] == 1 or (entry[last] == -1 and not inst["long_only"])
        if pos is None and ok and atr[last]:
            d = entry[last]
            dist = k * atr[last]
            sl = c - d * dist
            icon = "🟢" if lab[d].startswith("KÖP") else "🔴"
            acts.append(f"{icon} {lab[d]} – {name}\n   Pris ≈ {fmt(c)} | SL {fmt(sl)} ({fmt(dist)} från pris)\n"
                        f"   {lots_text(inst, dist, equity, risk)}")
        elif pos:
            r = (c - pos["entry"]) * pos["dir"] / abs(pos["entry"] - pos["stop"])
            open_pos.append(f"{lab[pos['dir']]} {name} från {fmt(pos['entry'])}, SL {fmt(pos['stop'])}, nu {r:+.1f} R")
    return acts, open_pos


def check(inst, equity, risk):
    bars = fetch_kraken_daily(inst["pair"])
    if len(bars) < 250:
        return {"error": f"bara {len(bars)} dagscandles"}
    closed = datetime.fromtimestamp(bars[-1]["t"] + DAY, timezone.utc)
    stale = (datetime.now(timezone.utc) - closed).total_seconds() > 30 * 3600
    acts, open_pos = due_actions(inst, bars, equity, risk)
    if stale:  # helg eller körning utan ny dag: inga nya signaler, bara status
        acts = []
    return {"day": f"{datetime.fromtimestamp(bars[-1]['t'], timezone.utc):%Y-%m-%d}", "close": bars[-1]["c"],
            "stale": stale, "actions": acts, "open": open_pos}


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
    ap.add_argument("--equity", type=float, default=float(os.environ.get("QE_EQUITY") or 10000))
    ap.add_argument("--risk", type=float, default=float(os.environ.get("QE_RISK") or 0.005))
    ap.add_argument("--always", action="store_true", help="skicka status även utan signaler (test)")
    a = ap.parse_args()
    weekly = datetime.now(timezone.utc).weekday() == 5  # lördagskörningen = veckostatus

    acts, opens, errors, days = [], [], [], []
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
        days.append(res["day"])
        acts += res["actions"]
        opens += res["open"]

    day = max(days) if days else "?"
    status = ["Öppna positioner:"] + [f"• {o}" for o in opens] if opens else ["Inga öppna positioner."]
    if acts:
        msg = [f"QuantEdge – dagsstängning {day} – {len(acts)} signal(er)", ""] + acts + [""] + status
        if errors:
            msg.append("Datafel: " + "; ".join(errors))
        msg.append("\nLägg alltid in stop loss. Ej garanterad strategi – ditt eget beslut.")
        text = "\n".join(msg)
    elif errors and len(errors) == len(INSTRUMENTS):
        text = "QuantEdge: datafel – ingen signalkontroll denna gång (" + "; ".join(errors) + ")"
    elif a.always or weekly:
        head = "Veckostatus" if weekly and not a.always else "Status"
        text = "\n".join([f"QuantEdge {head} – inga nya signaler (dag {day}).", ""] + status)
    else:
        text = None

    if text:
        print("\n" + text)
        if not send_telegram(text):
            sys.exit(1)
    else:
        print(f"\nInga nya signaler (dag {day}) – ingen notis skickad.")


if __name__ == "__main__":
    main()
