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
from build123d import Align, Circle, Compound, GeomType, Kind, Part, Plane, Pos, Rectangle, Rot, Shape, offset
from ezdxf.addons.drawing import Frontend, RenderContext, layout, svg
from PIL import Image, ImageChops, ImageDraw, ImageFont

import sjoelbak

SHEET = (2500.0, 620.0)
GAP = 14.0  # 6 mm bit on each side of a 2 mm web
DISC, DISCS, DISC_GAP = 52.0, 30, 8.0  # schijven, ANS 2.5.4, from what is left; one 6 mm cut between two of them
MOUTH = sjoelbak.POCKET_R + 0.1  # keukenkast: pockets that open out of the outline run this far past it
FACE_ALLOWANCE = 0.2  # the plank is faced to BOARD_T plus this, then sanded by hand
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
            except (RuntimeError, AssertionError, ValueError):
                continue
    return fuse(region, cut(grown, outline)) if grown else region


def mirror(s: Shape, w: float) -> Shape:
    return Pos(0, w) * s.mirror(Plane.XZ)


def flatten(p: Part) -> dict:
    """Outline and pockets per face, the longest side along x; a pocket region at depth d is everything removed from that face down to d."""
    label, lines = p.label, Compound(getattr(p, "engrave", []))
    p = getattr(p, "plain", p)
    size = tuple(p.bounding_box().size)
    turn = [Rot(0, 90, 0), Rot(90, 0, 0), Rot()][size.index(min(size))]
    q = turn * p
    if q.bounding_box().size.Y > q.bounding_box().size.X:
        turn = Rot(0, 0, 90) * turn
        q = Rot(0, 0, 90) * q
    move = Pos(-q.bounding_box().min)
    q, lines = move * q, move * (turn * lines)
    L, W, t = tuple(q.bounding_box().size)
    part = {"label": label, "L": L, "W": W, "t": round(t, 1), "A": [], "B": [],
            "engrave": {side: [w for w in lines.wires() if (abs(w.center().Z - t) < 1e-3) == (side == "A")] for side in "AB"}}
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
                part[side].append((round(t - lo if side == "A" else hi, 1), region))
        part[side] = [(d, mouths(r, outline)) for i, (d, r) in enumerate(part[side])  # a depth with no floor from this face is no pocket
                      if i + 1 == len(part[side]) or abs(area(r) - area(part[side][i + 1][1])) > 1]
    if sum(area(r) for _, r in part["B"]) > sum(area(r) for _, r in part["A"]):  # the bigger pockets up, so a flip can't shift them
        part["A"], part["B"] = [(d, mirror(r, W)) for d, r in part["B"]], [(d, mirror(r, W)) for d, r in part["A"]]
        part["engrave"] = {"A": [mirror(w, W) for w in part["engrave"]["B"]], "B": [mirror(w, W) for w in part["engrave"]["A"]]}
        outline = mirror(outline, W)
    part["outline"] = outline
    return part


def turned(p: dict) -> dict:
    move = lambda s: Pos(p["W"], 0) * (Rot(0, 0, 90) * s)  # noqa: E731
    return {**p, "L": p["W"], "W": p["L"], "outline": move(p["outline"]), "turned": True,
            **{side: [(d, move(r)) for d, r in p[side]] for side in "AB"}, "engrave": {s: [move(w) for w in ws] for s, ws in p["engrave"].items()}}


# MaxRects best-short-side fit, from keukenkast dxf.py, with each part also tried turned
def blank(L: float, H: float) -> list[tuple]:
    return [(EDGE_FENCE, EDGE_FENCE, L - EDGE_FENCE - EDGE_FREE + GAP, H - EDGE_FENCE - EDGE_FREE + GAP)]


def best(p: dict, free: list[tuple]) -> tuple | None:
    fits = [(min(fw - q["L"] - GAP, fh - q["W"] - GAP), fx, fy, q) for q in (p, p["_turned"])
            for fx, fy, fw, fh in free if q["L"] + GAP <= fw and q["W"] + GAP <= fh]
    return min(fits, key=lambda f: f[:3], default=None)


def claim(free: list[tuple], x: float, y: float, p: dict, gap: float = GAP) -> list[tuple]:
    w, h, split = p["L"] + gap, p["W"] + gap, []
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
    return placed, left, free


def discs(free: list[tuple], L: float, H: float) -> list[tuple[float, float]]:
    """Schijven bottom-left into what the parts leave, at least DISC_GAP from each other and the parts."""
    free = [(x, y, min(w, L - EDGE_FREE + DISC_GAP - x), min(h, H - EDGE_FREE + DISC_GAP - y)) for x, y, w, h in free]
    disc, out = {"L": DISC, "W": DISC}, []
    while len(out) < DISCS and (fits := [(fy, fx) for fx, fy, fw, fh in free if fw >= DISC + DISC_GAP and fh >= DISC + DISC_GAP]):
        y, x = min(fits)
        out.append((x, y))
        free = claim(free, x, y, disc, DISC_GAP)
    return out


def nest(parts: list[dict], L: float, H: float) -> tuple[list, list, list]:
    """The order, from 2000 shuffles and the largest-first one, that leaves the least area off the sheet, then holds the most schijven."""
    for p in parts:
        p["_turned"] = turned(p)
    orders = [sorted(parts, key=lambda p: -p["L"] * p["W"])] + [Random(i).sample(parts, len(parts)) for i in range(2000)]
    placed, left, free = min((pack(o, L, H) for o in orders), key=lambda r: (sum(p["L"] * p["W"] for p in r[1]), len(r[1]), -len(discs(r[2], L, H))))
    return placed, left, discs(free, L, H)


def polylines(msp, shape: Shape, layer: str) -> None:
    """keukenkast: closed LWPOLYLINEs with arc bulges, so Vectric reads each loop as one closed vector."""
    for face in shape.faces():
        for w in [face.outer_wire(), *face.inner_wires()]:
            segs = [[e.start_point(), e.end_point(), e] for e in w.order_edges()]
            if len(segs) == 1 and segs[0][2].geom_type == GeomType.CIRCLE:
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
                elif e.geom_type != GeomType.LINE:  # the side's curves, as 0.5 mm chords
                    n = max(2, int(e.length / 0.5))
                    flip = (e.position_at(0) - a).length > 1e-3
                    pts += [(v.X, v.Y, 0.0) for v in (e.position_at(1 - i / n if flip else i / n) for i in range(n))]
                    continue
                pts.append((a.X, a.Y, bulge))
            msp.add_lwpolyline(pts, format="xyb", close=True, dxfattribs={"layer": layer})


def chords(w) -> list[tuple[float, float]]:
    """An open centreline as points: lines by their ends, arcs as 0.5 mm chords."""
    pts = []
    for e in w.order_edges():
        a, b = e.start_point(), e.end_point()
        flip = bool(pts) and (b - pts[-1]).length < (a - pts[-1]).length
        n = 1 if e.geom_type == GeomType.LINE else max(2, int(e.length / 0.5))
        pts += [e.position_at(1 - i / n if flip else i / n) for i in range(n + 1)][1 if pts else 0:]
    return [(v.X, v.Y) for v in pts]


def document(items: list[tuple[dict, float, float]], H: float, side: str = "A") -> ezdxf.document.Drawing:
    """Side B as keukenkast writes it: the sheet turned over its long edge, so it is mirrored across y, its outlines
    on OUTLINE to register the flip by, only the parts with work on that face."""
    doc = ezdxf.new(units=ezdxf.units.MM)
    msp = doc.modelspace()
    for p, x, y in items:
        if side == "B" and not (p["B"] or p["engrave"]["B"]):
            continue
        at = lambda s: mirror(Pos(x, y) * s, H) if side == "B" else Pos(x, y) * s  # noqa: E731
        polylines(msp, at(p["outline"]), "CUT_THROUGH" if side == "A" else "OUTLINE")
        for d, region in p[side]:
            polylines(msp, at(region), f"POCKET_{d:g}mm")
        for w in p["engrave"][side]:
            msp.add_lwpolyline(chords(at(w)), dxfattribs={"layer": f"ENGRAVE_{sjoelbak.DIGIT_DEPTH:g}mm"})
        ty = H - y - p["W"] / 2 - 4 if side == "B" else y + p["W"] / 2 - 4
        msp.add_text(p["label"].removeprefix("schijf "), height=min(12, p["W"] / 3), dxfattribs={"layer": "LABELS"}).set_placement((x + 20, ty))
    for i, layer in enumerate(sorted({e.dxf.layer for e in msp})):
        doc.layers.add(layer, color=i + 1)
    return doc


def preview(doc, L: float, H: float, k: float = 1.0) -> Image.Image:
    """keukenkast preview, trimmed: parts white, pockets blue, cuts black, labels."""
    img = Image.new("RGB", (round(L * k), round(H * k)), "#ccc")
    draw, msp = ImageDraw.Draw(img), doc.modelspace()
    xy = lambda e: [(v.x * k, (H - v.y) * k) for v in ezdxf.path.make_path(e).flattening(0.05)]  # noqa: E731
    pockets = sorted({e.dxf.layer for e in msp if e.dxf.layer.startswith("POCKET_")})
    for layer in ["CUT_THROUGH", "OUTLINE", *pockets]:
        colour = {"CUT_THROUGH": "#f3e7cf", "OUTLINE": "#f3e7cf", "POCKET_2mm": "#4a7fd0", "POCKET_7mm": "#d0704a"}.get(layer, "#3aa36a")
        mask = Image.new("1", img.size)
        for e in msp.query(f'LWPOLYLINE[layer=="{layer}"]'):
            loop = Image.new("1", img.size)
            ImageDraw.Draw(loop).polygon(xy(e), fill=1)
            mask = ImageChops.logical_xor(mask, loop)
        img.paste(colour, mask=mask)
    for e in msp.query("LWPOLYLINE"):
        if e.dxf.layer.startswith("ENGRAVE"):
            draw.line(xy(e), fill="#4a7fd0", width=round(sjoelbak.PROFILE_D * k), joint="curve")
        else:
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
    stocks = {t: [p for p in flat if p["t"] == t] for t in {p["t"] for p in flat} - {sjoelbak.T}}  # the plank and the lid's leftover
    flat = [p for p in flat if p["t"] == sjoelbak.T]
    for p in flat + stocks.get(sjoelbak.BOARD_T, []):
        for side in "AB" if p["B"] or p["engrave"]["B"] else "A":
            document([(p, 0, 0)], p["W"], side).saveas(OUT / f"{p['label'].replace(' ', '_')}{'_B' * (side == 'B')}.dxf")
    L, H = SHEET
    placed, left, spots = nest(flat, L, H)
    assert not left, f"off the sheet: {[p['label'] for p in left]}"
    circle = Pos(DISC / 2, DISC / 2) * Circle(DISC / 2)
    placed += [({"label": f"schijf {i + 1}", "L": DISC, "W": DISC, "t": sjoelbak.T, "A": [], "B": [], "engrave": {"A": [], "B": []},
                 "outline": circle, "disc": True}, x, y)
               for i, (x, y) in enumerate(spots)]
    for p, x, y in placed:
        assert EDGE_FENCE - 1e-6 <= x and x + p["L"] <= L - EDGE_FREE + 1e-6 and EDGE_FENCE - 1e-6 <= y and y + p["W"] <= H - EDGE_FREE + 1e-6, p["label"]
    for i, (p, x, y) in enumerate(placed):  # bounding boxes GAP apart
        for q, u, v in placed[i + 1:]:
            g = DISC_GAP if "disc" in p or "disc" in q else GAP
            assert x + p["L"] + g <= u + 1e-6 or u + q["L"] + g <= x + 1e-6 or y + p["W"] + g <= v + 1e-6 or v + q["W"] + g <= y + 1e-6, (p["label"], q["label"])
    edge = min(min(x, y, L - x - p["L"], H - y - p["W"]) for p, x, y in placed)
    apart = min(max(u - x - p["L"], x - u - q["L"], v - y - p["W"], y - v - q["W"]) for i, (p, x, y) in enumerate(placed) for q, u, v in placed[i + 1:])
    print(f"bounding boxes at least {edge:g} from the sheet edge and {apart:g} apart")
    doc = document(placed, H)
    doc.modelspace().add_lwpolyline([(0, 0), (L, 0), (L, H), (0, H)], close=True, dxfattribs={"layer": "SHEET"})
    doc.saveas(OUT / "sheet_620x2500.dxf")
    preview(doc, L, H, 1.0).save(OUT / "sheet_620x2500.png")
    backend = svg.SVGBackend()
    Frontend(RenderContext(doc), backend).draw_layout(doc.modelspace())
    (OUT / "sheet_620x2500.svg").write_text(backend.get_string(layout.Page(L, H, layout.Units.mm)))
    used = sum(p["L"] * p["W"] for p, *_ in placed) / (L * H)
    sheets = [(f"{sjoelbak.T:g} mm sheet {H:g}x{L:g}", placed)]
    for t, parts in stocks.items():
        faced = t == sjoelbak.BOARD_T
        fence, edge = (EDGE_FENCE, sjoelbak.PROFILE_D + 1) if faced else (0, 0)  # the lid is sawn by hand, registered by its corner
        on = [(p, fence, fence + sum(q["W"] + GAP for q in parts[:i])) for i, p in enumerate(parts)]
        bl, bh = max(x + p["L"] for p, x, _ in on) + edge, max(y + p["W"] for p, _, y in on) + edge
        board = document(on, bh)
        if not faced:  # only the finger hole is cut
            max(board.modelspace().query("LWPOLYLINE[layer=='CUT_THROUGH']"), key=lambda e: len(e)).dxf.layer = "OUTLINE"
        if faced:
            face = f"FACE_TO_{t + FACE_ALLOWANCE:g}mm"  # first job, from the spoilboard: every pocket depth counts from this face
            board.modelspace().add_lwpolyline([(0, 0), (bl, 0), (bl, bh), (0, bh)], close=True, dxfattribs={"layer": face})
            board.layers.add(face, color=8)
        name = f"plank_{t:g}mm" if faced else f"lid_{t:g}mm"
        board.saveas(OUT / f"{name}.dxf")
        preview(board, bl, bh, 1.0).save(OUT / f"{name}.png")
        sheets.append((f"{t:g} mm plank, faced area {bh:g}x{bl:g}" if faced else f"{t:g} mm poplar offcut, sawn by hand to {bh:g} x {bl:g}", on))
    with open(OUT / "cutlist.csv", "w", newline="") as f:
        csv.writer(f).writerows([["part", "stock", "thickness", "length", "width", "sheet x", "sheet y", "turned", "pockets", "note"],
                                 *[[p["label"], stock, p["t"], round(p["L"], 1), round(p["W"], 1), round(x, 1), round(y, 1),
                                    "yes" if p.get("turned") else "", " ".join([f"{d:g}mm" for d, _ in p["A"]] + [f"{d:g}mm B" for d, _ in p["B"]]
                                             + [f"engrave {sjoelbak.DIGIT_DEPTH:g}mm{' B' * (s == 'B')}" for s in "AB" if p["engrave"][s]]),
                                    "1 mm round-over by hand" if "disc" in p else "CNC: finger hole only" if p["t"] not in (sjoelbak.T, sjoelbak.BOARD_T) else (f"pockets from the face milled to {sjoelbak.BOARD_T + FACE_ALLOWANCE:g}; " if p["t"] == sjoelbak.BOARD_T else "") + (f"other face: {p['label'].replace(' ', '_')}_B.dxf as a loose part, register on OUTLINE" if p["B"] or p["engrave"]["B"] else "")]
                                   for stock, items in sheets for p, x, y in items]])
    print(f"{len(placed) - len(spots)} parts and {len(spots)} of {DISCS} schijven on one {L:g} x {H:g} sheet, {used:.0%} used;",
          "; ".join(f"{', '.join(p['label'] for p, *_ in on)} on {stock}" for stock, on in sheets[1:]))


if __name__ == "__main__":
    write()
