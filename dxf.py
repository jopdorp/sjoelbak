"""CNC DXF export, after keukenkast dxf.py: each part flattened with its thinnest axis as the tool axis, one DXF per part
and the whole set nested on the one 620 x 2500 sheet, layers CUT_THROUGH, POCKET_<depth>mm and LABELS, plus a PNG and
SVG of the sheet and cutlist.csv. Plywood has no grain to keep, so parts may turn 90 degrees to nest.
Run: uv run python dxf.py"""
import csv
from math import copysign, tan
from pathlib import Path
from random import Random

import ezdxf
import ezdxf.path
from build123d import Align, Compound, GeomType, Kind, Part, Plane, Pos, Rectangle, Rot, Shape, offset
from ezdxf.addons.drawing import Frontend, RenderContext, layout, svg
from PIL import Image, ImageChops, ImageDraw, ImageFont

import sjoelbak

SHEET = (2500.0, 620.0)
GAP = 14.0  # 6 mm bit on each side of a 2 mm web
MOUTH = 3.1  # keukenkast: pockets that open out of the outline run this far past it
EDGE_FENCE, EDGE_FREE = 7.0, 2.0  # keukenkast: clear of the bed's corner rabbet at x = 0 and y = 0, run off at the far edges
OUT = Path(__file__).parent / "out" / "dxf"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def area(s: Shape | None) -> float:
    return sum(f.area for f in s.faces()) if s else 0.0


def fuse(a: Shape | None, b: Shape) -> Shape:
    return b if a is None else a.fuse(b).clean()


def cut(a: Shape, b: Shape | None) -> Shape:
    return a if b is None else a.cut(b).clean()


def mouths(region: Shape, outline: Shape) -> Shape:
    grown = None
    for f in region.faces():
        for kind in (Kind.INTERSECTION, Kind.ARC):
            try:
                grown = fuse(grown, offset(f, MOUTH, kind=kind))
                break
            except (RuntimeError, AssertionError):
                continue
    return fuse(region, cut(grown, outline)) if grown else region


def mirror(s: Shape, w: float) -> Shape:
    return Pos(0, w) * s.mirror(Plane.XZ)


def flatten(p: Part) -> dict:
    """Outline and pockets per face, the longest side along x; a pocket region at depth d is everything removed from that face down to d."""
    size = tuple(p.bounding_box().size)
    q = [Rot(0, 90, 0), Rot(90, 0, 0), Rot()][size.index(min(size))] * p
    if q.bounding_box().size.Y > q.bounding_box().size.X:
        q = Rot(0, 0, 90) * q
    q = Pos(-q.bounding_box().min) * q
    L, W, t = tuple(q.bounding_box().size)
    part = {"label": p.label, "L": L, "W": W, "t": round(t, 1), "A": [], "B": []}
    planes = [f for f in q.faces() if f.geom_type == GeomType.PLANE]
    zs = sorted({round(f.center().Z, 3) for f in planes if abs(f.normal_at().Z) > 0.999})
    big = Rectangle(L + 10, W + 10, align=Align.MIN).face().moved(Pos(-5, -5))
    at = lambda z: Pos(0, 0, -z) * Compound(q.intersect(Pos(0, 0, z) * big))  # noqa: E731
    slabs = [(lo, hi, fuse(at(lo + 0.01), at(hi - 0.01))) for lo, hi in zip(zs, zs[1:])]
    outline = None
    for *_, s in slabs:
        outline = fuse(outline, s)
    for side, order in (("A", slabs[::-1]), ("B", slabs)):
        acc = None
        for lo, hi, s in order:
            acc = fuse(acc, s)
            region = cut(outline, acc)
            if area(region) > 1:
                part[side].append((round(t - lo if side == "A" else hi, 1), mouths(region, outline)))
    if part["B"] and not part["A"]:  # work only from below: turn the part over
        part["A"], part["B"] = [(d, mirror(r, W)) for d, r in part["B"]], []
        outline = mirror(outline, W)
    assert not part["B"], f"{p.label} needs work from both faces"
    part["outline"] = outline
    return part


def turned(p: dict) -> dict:
    move = lambda s: Pos(p["W"], 0) * (Rot(0, 0, 90) * s)  # noqa: E731
    return {**p, "L": p["W"], "W": p["L"], "outline": move(p["outline"]), "A": [(d, move(r)) for d, r in p["A"]], "turned": True}


# MaxRects best-short-side fit, from keukenkast dxf.py, with each part also tried turned
def blank(L: float, H: float) -> list[tuple]:
    return [(EDGE_FENCE, EDGE_FENCE, L - EDGE_FENCE - EDGE_FREE + GAP, H - EDGE_FENCE - EDGE_FREE + GAP)]


def best(p: dict, free: list[tuple]) -> tuple | None:
    fits = [(min(fw - q["L"] - GAP, fh - q["W"] - GAP), fx, fy, q) for q in (p, p["_turned"])
            for fx, fy, fw, fh in free if q["L"] + GAP <= fw and q["W"] + GAP <= fh]
    return min(fits, key=lambda f: f[:3], default=None)


def claim(free: list[tuple], x: float, y: float, p: dict) -> list[tuple]:
    w, h, split = p["L"] + GAP, p["W"] + GAP, []
    for r in free:
        fx, fy, fw, fh = r
        if x >= fx + fw or x + w <= fx or y >= fy + fh or y + h <= fy:
            split.append(r)
            continue
        split += [c for c in ((fx, fy, x - fx, fh), (x + w, fy, fx + fw - x - w, fh), (fx, fy, fw, y - fy),
                              (fx, y + h, fw, fy + fh - y - h)) if c[2] > 0 and c[3] > 0]
    return [a for a in split if not any(a != b and b[0] <= a[0] and b[1] <= a[1] and a[0] + a[2] <= b[0] + b[2]
                                        and a[1] + a[3] <= b[1] + b[3] for b in split)]


def pack(parts: list[dict], L: float, H: float) -> tuple[list, list]:
    free, placed, left = blank(L, H), [], []
    for p in parts:
        if fit := best(p, free):
            _, x, y, q = fit
            placed.append((q, x, y))
            free = claim(free, x, y, q)
        else:
            left.append(p)
    return placed, left


def nest(parts: list[dict], L: float, H: float) -> tuple[list, list]:
    """The order, from 2000 shuffles and the largest-first one, that leaves the least area off the sheet."""
    for p in parts:
        p["_turned"] = turned(p)
    orders = [sorted(parts, key=lambda p: -p["L"] * p["W"])] + [Random(i).sample(parts, len(parts)) for i in range(2000)]
    return min((pack(o, L, H) for o in orders), key=lambda r: (sum(p["L"] * p["W"] for p in r[1]), len(r[1])))


def polylines(msp, shape: Shape, layer: str) -> None:
    """keukenkast: closed LWPOLYLINEs with arc bulges, so Vectric reads each loop as one closed vector."""
    for face in shape.faces():
        for w in [face.outer_wire(), *face.inner_wires()]:
            segs = [[e.start_point(), e.end_point(), e] for e in w.order_edges()]
            if len(segs) == 1:
                c, r = segs[0][2].arc_center, segs[0][2].radius
                msp.add_lwpolyline([(c.X - r, c.Y, 1), (c.X + r, c.Y, 1)], format="xyb", close=True, dxfattribs={"layer": layer})
                continue
            if len(segs) > 1 and min((segs[0][0] - v).length for v in segs[1][:2]) < 1e-3:
                segs[0][:2] = segs[0][1::-1]
            pts = []
            for i, seg in enumerate(segs):
                if i and (seg[0] - segs[i - 1][1]).length > 1e-3:
                    seg[:2] = seg[1::-1]
                a, b, e = seg
                assert i == 0 or (a - segs[i - 1][1]).length < 1e-3, f"open loop on {layer}"
                bulge = 0.0
                if e.geom_type == GeomType.CIRCLE:
                    m, c = e.position_at(0.5) - a, b - a
                    bulge = -copysign(tan(e.length / e.radius / 4), c.X * m.Y - c.Y * m.X)
                elif e.geom_type != GeomType.LINE:  # the digits' splines, as 0.5 mm chords
                    n = max(2, int(e.length / 0.5))
                    flip = (e.position_at(0) - a).length > 1e-3
                    pts += [(v.X, v.Y, 0.0) for v in (e.position_at(1 - i / n if flip else i / n) for i in range(n))]
                    continue
                pts.append((a.X, a.Y, bulge))
            msp.add_lwpolyline(pts, format="xyb", close=True, dxfattribs={"layer": layer})


def document(items: list[tuple[dict, float, float]]) -> ezdxf.document.Drawing:
    doc = ezdxf.new(units=ezdxf.units.MM)
    msp = doc.modelspace()
    for p, x, y in items:
        polylines(msp, Pos(x, y) * p["outline"], "CUT_THROUGH")
        for d, region in p["A"]:
            polylines(msp, Pos(x, y) * region, f"POCKET_{d:g}mm")
        msp.add_text(p["label"], height=min(12, p["W"] / 3), dxfattribs={"layer": "LABELS"}).set_placement((x + 20, y + p["W"] / 2 - 4))
    for i, layer in enumerate(sorted({e.dxf.layer for e in msp})):
        doc.layers.add(layer, color=i + 1)
    return doc


def preview(doc, L: float, H: float, k: float = 1.0) -> Image.Image:
    """keukenkast preview, trimmed: parts white, pockets blue, cuts black, labels."""
    img = Image.new("RGB", (round(L * k), round(H * k)), "#ccc")
    draw, msp = ImageDraw.Draw(img), doc.modelspace()
    xy = lambda e: [(v.x * k, (H - v.y) * k) for v in ezdxf.path.make_path(e).flattening(0.05)]  # noqa: E731
    for layer, colour in (("CUT_THROUGH", "#f3e7cf"), ("POCKET_2mm", "#4a7fd0")):
        mask = Image.new("1", img.size)
        for e in msp.query(f'LWPOLYLINE[layer=="{layer}"]'):
            loop = Image.new("1", img.size)
            ImageDraw.Draw(loop).polygon(xy(e), fill=1)
            mask = ImageChops.logical_xor(mask, loop)
        img.paste(colour, mask=mask)
    for e in msp.query("LWPOLYLINE"):
        draw.line([*xy(e), xy(e)[0]], fill="black", width=1)
    font = ImageFont.truetype(FONT, round(11 * k))
    for e in msp.query("TEXT"):
        x, y, _ = e.dxf.insert
        draw.text((x * k, (H - y - 10) * k), e.dxf.text, "black", font)
    return img


def write() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*"):
        f.unlink()
    flat = [flatten(p) for p in sjoelbak.build().values()]
    for p in flat:
        document([(p, 0, 0)]).saveas(OUT / f"{p['label'].replace(' ', '_')}.dxf")
    L, H = SHEET
    placed, left = nest(flat, L, H)
    assert not left, f"off the sheet: {[p['label'] for p in left]}"
    for p, x, y in placed:
        assert EDGE_FENCE - 1e-6 <= x and x + p["L"] <= L - EDGE_FREE + 1e-6 and EDGE_FENCE - 1e-6 <= y and y + p["W"] <= H - EDGE_FREE + 1e-6, p["label"]
    for i, (p, x, y) in enumerate(placed):  # bounding boxes GAP apart
        for q, u, v in placed[i + 1:]:
            assert x + p["L"] + GAP <= u + 1e-6 or u + q["L"] + GAP <= x + 1e-6 or y + p["W"] + GAP <= v + 1e-6 or v + q["W"] + GAP <= y + 1e-6, (p["label"], q["label"])
    doc = document(placed)
    doc.modelspace().add_lwpolyline([(0, 0), (L, 0), (L, H), (0, H)], close=True, dxfattribs={"layer": "SHEET"})
    doc.saveas(OUT / "sheet_620x2500.dxf")
    preview(doc, L, H, 1.0).save(OUT / "sheet_620x2500.png")
    backend = svg.SVGBackend()
    Frontend(RenderContext(doc), backend).draw_layout(doc.modelspace())
    (OUT / "sheet_620x2500.svg").write_text(backend.get_string(layout.Page(L, H, layout.Units.mm)))
    used = sum(p["L"] * p["W"] for p, *_ in placed) / (L * H)
    with open(OUT / "cutlist.csv", "w", newline="") as f:
        csv.writer(f).writerows([["part", "thickness", "length", "width", "sheet x", "sheet y", "turned", "pockets"],
                                 *[[p["label"], p["t"], round(p["L"], 1), round(p["W"], 1), round(x, 1), round(y, 1),
                                    "yes" if p.get("turned") else "", " ".join(f"{d:g}mm" for d, _ in p["A"])] for p, x, y in placed]])
    print(f"{len(placed)} parts on one {L:g} x {H:g} sheet, {used:.0%} used")


if __name__ == "__main__":
    write()
