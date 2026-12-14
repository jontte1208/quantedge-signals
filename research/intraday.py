import sys; sys.path.insert(0,'/home/user/quantedge-signals'); sys.dont_write_bytecode=True
from strats import *
from research import portfolio
from datetime import datetime, timezone
def wd(t): return datetime.fromtimestamp(t,timezone.utc).weekday()
h1=[b for b in load('PAXGUSD',1) if wd(b['t'])<5]
d1=[b for b in load('PAXGUSD',24) if wd(b['t'])<5]
a1=atr(d1); c1=[b['c'] for b in d1]
mom=[(1 if c1[i]>c1[i-120] else -1) if i>=120 else 0 for i in range(len(d1))]
s50=sma(c1,50); tr50=[0 if s50[i] is None else (1 if c1[i]>s50[i] else -1) for i in range(len(d1))]
def m(arr): # senaste stängda dag för varje timbar (stängd vid timbarens stängning)
    out=[None]*len(h1); j=-1
    for i,b in enumerate(h1):
        while j+1<len(d1) and d1[j+1]['t']+86400<=b['t']+3600: j+=1
        out[i]=arr[j] if j>=0 else None
    return out
A=m(a1); MOM=m(mom); T50=m(tr50)
c=[b['c'] for b in h1]
def dip(k, look_h, trend, both=False):
    n=len(h1); e=[0]*n; el=[False]*n; es=[False]*n
    for i in range(look_h,n):
        if A[i] is None or trend[i] is None: continue
        top=max(c[i-look_h:i]); bot=min(c[i-look_h:i])
        if trend[i]==1 and c[i]<top-k*A[i]: e[i]=1
        if both and trend[i]==-1 and c[i]>bot+k*A[i]: e[i]=-1
        el[i]=c[i]>=top or trend[i]!=1
        es[i]=c[i]<=bot or trend[i]!=-1
    return e,el,es
K=dict(cost_pct=0.0002,swap=(0.06,0.02),bar_days=1/24*1.4)
def yearly(bars,res):
    out={}
    for b,x in zip(bars,res[1]): y=datetime.fromtimestamp(b['t'],timezone.utc).year; out[y]=out.get(y,0)+x
    return " ".join(f"{str(y)[2:]}:{v:+5.1f}" for y,v in sorted(out.items()))
def show(nm,res):
    s=stats(h1,*res); i=stats(h1,*res,None,ts(2023)); o=stats(h1,*res,ts(2023),None)
    print(f"{nm:44s} n/år={s['trades/yr']:5.1f} win={s['win']*100:3.0f}% PF={s['PF']:.2f} R/år={s['R/yr']:+5.1f} DD={s['maxDD_R']:5.1f} Sh={s['sharpe']:+.2f} IS={i['PF']:.2f} OOS={o['PF']:.2f} | {yearly(h1,res)}")
if __name__=="__main__":
    for tname,T in (("mom120",MOM),("sma50",T50)):
        for k in (1.0,1.5,2.0):
            for look in (24,120):
                for stop in (1.0,1.5):
                    for tp in (None,1.0):
                        show(f"{tname} fall {k}ATRd fr {look}h-top stop{stop} tp{tp}", run(h1,*dip(k,look,T),A,k=stop,target=tp,max_bars=24*5,**K))
