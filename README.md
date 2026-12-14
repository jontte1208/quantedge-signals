# QuantEdge – köp-/säljnotiser för guld och dollar via Telegram

Skickar endast notiser – lägger inga ordrar och kopplar inte till någon mäklare.
Körs i GitHub Actions **varje timme mån–fre** och skickar till Telegram när något händer.
Signalerna gäller MT5-symbolerna XAUUSD och EURUSD. Inga inställningar behövs.

## Signaler

| Signal | Kollas | Köp | Sälj / stäng | Stop loss |
|---|---|---|---|---|
| **DIPP** | varje timme | Trenden upp (pris > för 120 dagar sedan) och priset har fallit 2,5×ATR under högsta dagsstängning senaste 10 dagar | Priset tillbaka på 10-dagarstoppen (målet, uppdateras dagligen) eller trenden vänder | 2,5×ATR |
| **TREND20 / TREND55** | dagsstängning 00 UTC | Stängning över högsta high senaste 20/55 dagar | Stängning under lägsta low senaste 10/27 dagar | 2×ATR |
| **MOMENTUM** | dagsstängning 00 UTC | Priset högre än för 120 dagar sedan | När det vänder | 5×ATR |

Guld: endast köp. Dollar: båda riktningar (KÖP DOLLAR = sälj EURUSD, SÄLJ DOLLAR = köp EURUSD;
DIPP säljer då rekyler uppåt i nedtrend). Fredag kväll kommer en veckostatus.
Data: Kraken publika candles (PAXG/USD som guldpris, EUR/USD). Lördag/söndag tas bort.

## Backtest guld okt 2019 – dec 2026 (MT5-kostnader inkl. spread och swap)

| | Affärer/år | Vinst-% | Profit factor | R/år |
|---|---|---|---|---|
| DIPP (timme) | 5 | 68 % | 1,54 | +0,7 |
| TREND20 / TREND55 / MOMENTUM | 9 | 30–38 % | 1,4–5,8 | +4,8 |
| **Hela portföljen** | 14 | 46 % | 2,02 | +5,5 |
| Gamla H4-systemet (jämförelse) | 136 | 24 % | 0,92 | −7 |

1 R = risken per signal. Största nedgång 29,5 R. 2019–2023 gick minus (−17 R), vinsten kom 2024–2025.
Grunda dippar (1–2×ATR) och RSI-dippar inom dagen förlorade i testet. EUR/USD är inte backtestat
på lång historik. Se `research/` för kod och resultat.

## Inställningar

Secrets: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (flera id kommaseparerade). Inget annat.
Test: Actions → QuantEdge guld/dollar-signaler → Run workflow.

Riskera högst 0,5–1 % av kontot per signal. Ingen garanti. Lägg alltid in stop loss.
