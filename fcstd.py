"""out/sjoelbak.step as a FreeCAD document, one named part each, plus a group "wedstrijdmaten": one bar of each official
length from out/wedstrijdmaten.csv, ticked at both ends, next to what it measures. Run: freecadcmd fcstd.py"""
import csv
from pathlib import Path

import FreeCAD
import Import
import Part

out = Path(FreeCAD.ConfigGet("UserHomePath")) / "development" / "sjoelbak" / "out"
doc = FreeCAD.newDocument("sjoelbak")
Import.insert(str(out / "sjoelbak.step"), doc.Name)
group = doc.addObject("App::DocumentObjectGroup", "wedstrijdmaten")
for i, r in enumerate(csv.DictReader(open(out / "wedstrijdmaten.csv"))):
    if not r["axis"]:
        continue
    a, n, at = "XYZ".index(r["axis"]), float(r["official"]), [float(r[c]) for c in "xyz"]
    t = 0 if a == 2 else 2  # ticks stand across the bar

    def box(start, size):
        lo = [c - s / 2 if k != a else c for k, (c, s) in enumerate(zip(start, size))]
        return Part.makeBox(*size, FreeCAD.Vector(*lo))

    bar, tick = [2.0] * 3, [2.0] * 3
    bar[a], tick[t] = n, 8.0
    end = list(at)
    end[a] += n - 2
    g = doc.addObject("Part::Feature", f"ref{i}")
    g.Shape = Part.makeCompound([box(at, bar), box(at, tick), box(end, tick)])
    g.Label = f"REF {r['official']} {r['what']} | model {r['model'] or r['status']}" + (" AFWIJKING" if r["status"] == "AFWIJKING" else "")
    group.addObject(g)
doc.recompute()
doc.saveAs(str(out / "sjoelbak.FCStd"))
