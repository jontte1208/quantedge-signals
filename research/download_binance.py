import io, json, os, re, sys, time, urllib.request, zipfile
OUT = os.path.dirname(os.path.abspath(__file__)) + "/raw"
B = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
for sym, name in [("BTCUSDT","BTCUSD"),("ETHUSDT","ETHUSD"),("EURUSDT","EURUSD_BN"),("GBPUSDT","GBPUSD_BN"),("AUDUSDT","AUDUSD_BN"),("PAXGUSDT","PAXG_BN")]:
    fn = f"{OUT}/{name}_all.json"
    if os.path.exists(fn): continue
    lst = urllib.request.urlopen(f"{B}?prefix=data/spot/monthly/klines/{sym}/1h/&max-keys=1000", timeout=60).read().decode()
    months = sorted(set(re.findall(rf"{sym}-1h-(\d{{4}}-\d{{2}})\.zip<", lst)))
    rows = []
    for m in months:
        for k in range(5):
            try:
                z = urllib.request.urlopen(f"{B}/data/spot/monthly/klines/{sym}/1h/{sym}-1h-{m}.zip", timeout=60).read(); break
            except Exception as e:
                print("retry", sym, m, e, flush=True); time.sleep(5)
        with zipfile.ZipFile(io.BytesIO(z)) as zf:
            for line in zf.read(zf.namelist()[0]).decode().splitlines():
                p = line.split(",")
                if not p[0].isdigit(): continue
                t = int(p[0]); t = t // 1000000 if t > 10**14 else t // 1000
                rows.append([t, float(p[1]), float(p[2]), float(p[3]), float(p[4])])
    json.dump(rows, open(fn, "w")); print("KLAR", name, len(rows), months[0], months[-1], flush=True)
print("ALLA KLARA", flush=True)
