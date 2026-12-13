# QuantEdge – köp-/säljnotiser för guld och dollar via Telegram

Skickar endast notiser – lägger inga ordrar och kopplar inte till någon mäklare.
Körs i GitHub Actions var 4:e timme och skickar till Telegram.

- Guld: PAXG/USD (följer 1 oz guld, handlas dygnet runt)
- Dollar: EUR/USD. KÖP DOLLAR = sälj EUR/USD, SÄLJ DOLLAR = köp EUR/USD.
- Data: Kraken publika H4-candles.
- Strategi: Donchian 20/55/100 + EMA 20/100, stop loss 2×ATR(20), risk 0,25 % av kontot på 4 delar.
- Notis bara vid KÖP/SÄLJ/STÄNG/STOP LOSS.

Secrets som krävs: TELEGRAM_BOT_TOKEN och TELEGRAM_CHAT_ID (flera id kommaseparerade).
Valfria variables: QE_EQUITY, QE_RISK.
Test: Actions → QuantEdge guld/dollar-signaler → Run workflow.

Ej verifierad strategi – inga råd. Lägg alltid in stop loss.
