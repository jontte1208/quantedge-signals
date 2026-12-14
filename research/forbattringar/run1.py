from lab import *
base = portfolio(); show("BASLINJE (dagens bot)", base)
for nm in CFG:
    for s in CFG[nm][2]:
        show(f"   {nm} {s}", part(base, nm, s))
