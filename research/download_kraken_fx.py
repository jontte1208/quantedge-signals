import json, time, urllib.request, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
for pair in sys.argv[1:]:
    out = f"{HERE}/raw/{pair}_all.json"
    if os.path.exists(out): continue
    ST = f"{HERE}/{pair}_state.json"
    st = json.load(open(ST)) if os.path.exists(ST) else {"since": "0", "bars": {}}
    bars = st["bars"]; n = 0
    while True:
        for k in range(20):
            try:
                with urllib.request.urlopen(f"https://api.kraken.com/0/public/Trades?pair={pair}&since={st['since']}&count=1000", timeout=60) as r:
                    d = json.load(r)
                if d.get("error"): raise RuntimeError(d["error"])
                break
            except Exception as e:
                print("retry", pair, e, flush=True); time.sleep(10 * (k + 1))
        key = [x for x in d["result"] if x != "last"][0]; tr = d["result"][key]
        for p, v, t, *_ in tr:
            p = float(p); h = str(int(float(t)) // 3600 * 3600); b = bars.get(h)
            if b: b[1] = max(b[1], p); b[2] = min(b[2], p); b[3] = p
            else: bars[h] = [p, p, p, p]
        st["since"] = d["result"]["last"]; n += 1
        if n % 100 == 0 or len(tr) < 1000:
            json.dump(st, open(ST, "w")); print(pair, n, time.strftime("%Y-%m-%d", time.gmtime(float(tr[-1][2]))), flush=True)
        if len(tr) < 1000 or n > 2500: break
        time.sleep(1.1)
    json.dump(sorted([int(h)] + v for h, v in bars.items()), open(out, "w")); print("KLAR", pair, len(bars), "anrop", n, flush=True)
print("ALLA KLARA", flush=True)
