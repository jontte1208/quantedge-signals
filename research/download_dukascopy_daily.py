import lzma, struct, time, urllib.request, urllib.error, os, json, calendar
OUT = os.path.dirname(os.path.abspath(__file__)) + "/rawd"
SCALE = {"XAUUSD": 1e3, "EURUSD": 1e5}
def get(url):
    for k in range(40):
        try:
            with urllib.request.urlopen(url, timeout=60) as r: return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404: return b""
            print("wait", e.code, flush=True); time.sleep(min(300, 60 * (k + 1)))
        except Exception as e:
            print("err", e, flush=True); time.sleep(30)
for y in range(2008, 2027):
    for sym in ["XAUUSD", "EURUSD"]:
        fn = f"{OUT}/{sym}_{y}.json"
        if os.path.exists(fn): continue
        raw = get(f"https://datafeed.dukascopy.com/datafeed/{sym}/{y}/BID_candles_day_1.bi5")
        rows = []
        if raw:
            d = lzma.decompress(raw); t0 = calendar.timegm((y, 1, 1, 0, 0, 0))
            for i in range(len(d) // 24):
                t, o, c, l, h, v = struct.unpack(">5if", d[i*24:i*24+24])
                if v > 0: rows.append([t0 + t, o/SCALE[sym], h/SCALE[sym], l/SCALE[sym], c/SCALE[sym]])
        json.dump(rows, open(fn, "w")); print(sym, y, len(rows), flush=True); time.sleep(5)
print("KLAR", flush=True)
