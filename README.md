# QuantEdge – köp-/säljnotiser med diagram via Telegram

Skickar endast notiser – lägger inga ordrar. Körs i GitHub Actions **var 5:e minut, dygnet runt** (den minns var den slutade och vilka signaler den skickat – samma signal skickas max en gång per 20 timmar) och skickar
en rak signal + ett diagram till Telegram när något händer. Symbolerna är MT5-symboler.
Inga inställningar behövs utöver Telegram.

## Marknader och signaler

| MT5-symbol | Signaler | Riktning |
|---|---|---|
| **XAUUSD** (guld) | DIPP, TREND55, MOMENTUM | endast köp |
| **BTCUSD** (bitcoin) | DIPP, TREND10, TREND20, TREND55, MOMENTUM | endast köp |
| **EURUSD** | DIPP | köp och sälj |

- **DIPP** (när varje timme stänger): trenden upp (pris > för 120 dagar sedan) och priset har fallit 2,5×ATR
  under högsta dagsstängning senaste 10 dagar → köp. Mål = 10-dagarstoppen. Stop 2,5×ATR.
  EURUSD även omvänt: i nedtrend sälj när priset stigit lika mycket.
- **TREND10 / TREND20 / TREND55** (DIREKT, 5-minuterscandles): köp i samma stund som priset passerar 10/20/55-dagars
  toppen; stäng direkt när priset går under 10/27-dagars botten. Stop 2×ATR. (Test: lika mycket vinst som
  vid dagsstängning men ca 25 % mindre största nedgång.) Diagrammet visar nivån "Trendköp över".
- **MOMENTUM** (dagsstängning): med i 120-dagarstrenden. Stop 5×ATR.

## Notiser

```
🟢 KÖP XAUUSD (Guld)
Pris: 4 463,9
Stop loss: 4 183,3
Mål: 4 755,6
Varför: Dipp – stort fall i en upptrend
```
plus diagram (grön bakgrund = upptrend, röd = nedtrend, med stop loss och mål inritade).
Fredag kväll: veckoöversikt med diagram över alla marknader och öppna positioner.

## Backtest (MT5-liknande kostnader inkl. spread och swap)

Portfölj 2020–2026: ca 44 affärer/år, 49 % vinnare, profit factor 2,8.
Per år (R = risk per signal): 2020 +62, 2021 +43, 2022 −6, 2023 +13, 2024 +36, 2025 +38, 2026 ±0.
Med 0,5 % risk per signal ≈ +13 %/år, största nedgång ≈ 30 %. Mest vinst från BTC.

Testat men **inte** med: ETHUSD (följer BTC, svag senare år), GBPUSD/AUDUSD (förlorade),
trend/momentum på EURUSD (förlorade). Kod och resultat i `research/`.

## Inställningar

Lotstorlek i notisen gäller ett cent-konto i euro på ca 500 kr (45 €), 1 % risk, och "HOPPA ÖVER" om minsta lot
riskerar mer än 3 %. Ändras i `ACCOUNT_EUR` i qe_signals.py när kontot växer. Dippköp får dubbel risk (2 %).

**Nyhetsfilter:** inga nya affärer ±24 h runt Fed-räntebesked och USA:s jobbsiffror (ForexFactorys kalender,
med inbyggd reserv). Då kommer i stället "⏸️ HOPPA ÖVER". Öppna affärer påverkas inte.
Förbättringarna (guld utan TREND20, dubbel dipprisk, nyhetsfilter) testades i `research/forbattringar/`:
Sharpe 0,93 → 1,04 och största nedgång 49 → 41 R, lika i båda halvorna av 2020–26.

Secrets: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`. Test: Actions → QuantEdge signaler → Run workflow.

Ingen garanti – historik säger inte allt om framtiden. Lägg alltid in stop loss.
