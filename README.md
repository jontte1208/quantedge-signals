# QuantEdge – köp-/säljnotiser för guld och dollar via Telegram

Skickar endast notiser – lägger inga ordrar och kopplar inte till någon mäklare.
Körs i GitHub Actions en gång per handelsdag (00:07 UTC tis–lör, efter dagsstängning)
och skickar till Telegram. Signalerna är anpassade för MT5 (XAUUSD och EURUSD).

## Strategi (dagsgraf)

**Guld – endast köp, fyra delar med lika risk**
- **TREND20 / TREND55** (Turtle): köp när close bryter över högsta high senaste 20/55 dagar.
  Stäng när close går under lägsta low senaste 10/27 dagar. Stop loss 2×ATR(20).
- **MOMENTUM**: köp när priset är högre än för 120 dagar sedan, stäng när det vänder. Stop 5×ATR.
- **DIPP**: när trenden är upp, köp när priset fallit 2×ATR under högsta stängning senaste
  10 dagar. Stäng när priset är tillbaka på toppen eller trenden vänder. Stop 2,5×ATR.

**Dollar (EUR/USD) – båda riktningar**: TREND20, TREND55 och MOMENTUM.
KÖP DOLLAR = sälj EURUSD, SÄLJ DOLLAR = köp EURUSD.

Data: Kraken publika dagscandles (PAXG/USD som guldpris, EUR/USD). Lördag/söndag tas bort.

## Backtest (guld okt 2019 – dec 2026, MT5-kostnader inkl. spread och swap)

| | Affärer/år | Vinst-% | Profit factor | Största nedgång |
|---|---|---|---|---|
| Gamla systemet (H4, köp + sälj) | 136 | 24 % | 0,92 | 56 R |
| **Nya systemet (D1, bara köp)** | 15 | 49 % | 2,11 | 7 R |

Vinsten kommer främst från guldets uppgång 2024–2026; 2019–2023 gick ungefär jämnt till svagt minus.
EUR/USD är inte backtestat på lång historik. Se `research/` för kod och resultat.

## Inställningar

Secrets (krävs): `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (flera id kommaseparerade).

Variables (Settings → Secrets and variables → Actions → Variables):
- `QE_EQUITY` – kontostorlek i USD (standard 10000). Används för lotstorlek.
- `QE_RISK` – risk per signal, t.ex. `0.005` = 0,5 % (standard).

Notisen visar lotstorlek för MT5. Om minsta lot (0.01) ger högre risk än inställt varnar boten.

Test: Actions → QuantEdge guld/dollar-signaler → Run workflow.
Varje lördag skickas en veckostatus med öppna positioner.

Ingen garanti – historiska resultat säger inte allt om framtiden. Lägg alltid in stop loss.
