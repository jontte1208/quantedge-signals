from lab import *
import test_nyheter as N  # händelsedatum

B = portfolio(); show("BASLINJE", B)
print("\n-- Trend: utgång / stop")
for lab, kw in [("chandelier 3 ATR", dict(exit_mode="chand", ch=3.0)), ("chandelier 4 ATR", dict(exit_mode="chand", ch=4.0)),
                ("chandelier 5 ATR", dict(exit_mode="chand", ch=5.0)), ("kanal + chandelier 4", dict(exit_mode="both", ch=4.0)),
                ("stop 1.5 ATR", dict(k=1.5)), ("stop 3 ATR", dict(k=3.0))]:
    show("  " + lab, portfolio(trend_kw=kw))
print("\n-- Pyramidering (lägg till enhet när trenden går rätt)")
for lab, kw in [("+1 enhet vid +1 ATR", dict(pyr=1, step=1.0)), ("+2 enheter var 1 ATR", dict(pyr=2, step=1.0)),
                ("+1 enhet vid +0.5 ATR", dict(pyr=1, step=0.5)), ("+3 enheter var 0.5 ATR (Turtle)", dict(pyr=3, step=0.5))]:
    show("  " + lab, portfolio(trend_kw=kw))
print("\n-- Blankning (sälj) av guld/BTC i nedtrend")
show("  trend+momentum båda riktningar", portfolio(per={"GULD": dict(short=True), "BTCUSD": dict(short=True)}))
show("  bara guld båda riktningar", portfolio(per={"GULD": dict(short=True)}))
print("\n-- DIPP-varianter")
for lab, kw in [("djup 2.0 ATR", dict(dip_k=2.0)), ("djup 3.0 ATR", dict(dip_k=3.0)), ("topp 5 dagar", dict(dip_look=5)),
                ("topp 20 dagar", dict(dip_look=20)), ("stop 2.0", dict(dip_stop=2.0)), ("stop 3.5", dict(dip_stop=3.5))]:
    show("  " + lab, portfolio(**kw))
print("\n-- Momentum-varianter")
for lab, kw in [("60 dagar", dict(p=60)), ("90 dagar", dict(p=90)), ("180 dagar", dict(p=180)), ("250 dagar", dict(p=250)),
                ("stop 3 ATR", dict(k=3.0)), ("stop 7 ATR", dict(k=7.0))]:
    show("  " + lab, portfolio(mom_kw=kw))
print("\n-- Filter")
nf = lambda t, d, *a: not N.near(t, 24 * 3600, 24 * 3600)
show("  nyhetsfilter ±24 h (alla)", portfolio(trend_kw=dict(filt=nf), dip_filt=nf))
nf6 = lambda t, d, *a: not N.near(t, 6 * 3600, 6 * 3600)
show("  nyhetsfilter ±6 h (alla)", portfolio(trend_kw=dict(filt=nf6), dip_filt=nf6))
sess = lambda t, d, *a: 7 <= datetime.fromtimestamp(t, timezone.utc).hour < 20
show("  DIPP bara 07-20 UTC", portfolio(dip_filt=sess))
wk = lambda t, d, *a: datetime.fromtimestamp(t, timezone.utc).weekday() < 5
show("  BTC inga nya affärer helg", portfolio(per={"BTCUSD": dict(trend_kw=dict(filt=wk), dip_filt=wk)}))
