"""out/sjoelbak.step as a FreeCAD document, one named part each. Run: freecadcmd fcstd.py"""
from pathlib import Path

import FreeCAD
import Import

out = Path(FreeCAD.ConfigGet("UserHomePath")) / "development" / "sjoelbak" / "out"
doc = FreeCAD.newDocument("sjoelbak")
Import.insert(str(out / "sjoelbak.step"), doc.Name)
doc.recompute()
doc.saveAs(str(out / "sjoelbak.FCStd"))
