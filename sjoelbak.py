"""Sjoelbak from one 620 x 2500 sheet of 12 mm birch plywood (CP/CP), to the ANS Spelreglement 2026.09 figures 1 and 2
(https://sjoelsport.nl/wp-content/uploads/2026/09/Spelreglement-ANS-versie-2026.09.pdf).

x runs from the open player's end to the back wall, y across from the player's right, z up from the floor. The sides are
full height up to the afzetbalk, which lies on them, and drop in an S-curve to a low lip at the entrance. Every joint is
a 6 mm tenon in a 7 mm blind mortise, so the outside stays clean: back wall and poortenbalk into the sides, the
tussenwanden into the back wall and the poortenbalk's back, and the sides up into the afzetbalk's underside. The last
two halve their tenons (back wall, sides) so those mortises stay shut toward the end grain. The bottom sits in a 6 mm rabbet open at the lower edge
of the sides and back wall, so the playing field is never cut. No tenon is relieved: each mortise runs out past its
tenon's ends far enough to take both bits' corner radii under the shoulder.
Run: uv run python sjoelbak.py  -> out/sjoelbak.step, out/stl/, out/explode.json, out/dxf/, verification
"""
import json
from pathlib import Path

from build123d import (Align, Box, Compound, Face, GeomType, Kind, Line, Part, Plane, Pos, Side, Spline, ThreePointArc, Wire, export_step,
                       export_stl, extrude, offset)

T = 12.0  # birch ply, every part
L, W = 2000.0, 410.0  # outside, ANS fig. 1 and 2
FIELD_Z = T  # top of the playing field; the bottom sits flush with the sides' lower edge
H = FIELD_Z + 51  # ANS fig. 2: 63 for the side including the bottom, so 51 above the field
LIP, S_LEN, TIP_R = FIELD_Z + 17, 220.0, 10.0  # the sides' height at the entrance, the S-curve down to it, its rounded tip
GATE_W, GATE_H, POST, END_POST = 60.0, 17.0, 34.0, 22.0  # ANS fig. 2
BAR_X = L - 390  # front face of the poortenbalk, ANS fig. 1
BACK_X = L - T  # inside face of the back wall
AFZET_X, AFZET_W = L - 1570, 55.0  # front edge, ANS fig. 1; width scaled off fig. 1
SCORES = (10, 15, 20, 5)  # left to right as the player sees them, ANS 2.3's 2-3-4-1 as points
DIGIT_H, DIGIT_GAP, DIGIT_DEPTH = 20.0, 9.0, 2.0  # stick digits on the 6 mm bit's centreline: 3 mm between strokes
TENON, MORTISE = 6.0, 7.0  # every mortise blind from the inside face, 1 mm left under the tenon
CLEARANCE = 0.3  # per joint: a 6 mm tenon gets a 6.3 mm mortise, two passes of the 6 mm bit
PROFILE_D, POCKET_D = 6.0, 6.0  # bits: through cuts, pockets and digits (one bit, no tool change)
PROFILE_R, POCKET_R = PROFILE_D / 2, POCKET_D / 2
RUN_OUT = PROFILE_R + POCKET_R + 0.2  # mortise past each tenon end: the tenon's root fillet and the mortise's corners sit under the shoulder
WALL_TENON = (FIELD_Z + 11.5, H - 11.5)  # 5 mm of wood left past the run-out and clearance, to the top and to the rabbet
OUT = Path(__file__).parent / "out"
X, Y, Z = 0, 1, 2


def panel(x, y, z, dx, dy, dz) -> Part:
    return Pos(x, y, z) * Box(dx, dy, dz, align=Align.MIN)


def _box(lo, hi) -> Part:
    return panel(*lo, *(h - l for l, h in zip(lo, hi)))


def _overlap(a: Part, b: Part):
    o = (a & b).bounding_box()
    return list(o.min), list(o.max)


def thin(p: Part) -> int:
    size = tuple(p.bounding_box().size)
    return size.index(min(size))


def slot(p: Part, lo, hi, grow: float = 0.0) -> Part:
    """Cuts the box lo..hi from p, through or blind, grown by grow across p's face and run out of the faces it reaches."""
    a = thin(p)
    bb = p.bounding_box()
    lo, hi = list(lo), list(hi)
    for i in range(3):
        if i != a:
            lo[i], hi[i] = lo[i] - grow, hi[i] + grow
    out = [l - (l <= m + 1e-6) for l, m in zip(lo, tuple(bb.min))], [h + (h >= m - 1e-6) for h, m in zip(hi, tuple(bb.max))]
    return p - _box(*out)


def tabs(parts: dict, tab: str, mate: str, k: int, spans: list[tuple[float, float]], margin: float = MORTISE - TENON,
         run_out: float = RUN_OUT) -> None:
    """Tabs of `tab` along axis k over spans, into `mate`: the rest of their overlap is cut from `tab`, plain, and the
    mortises in `mate` run margin past the tab and run_out past each end along k, grown by the clearance."""
    lo, hi = _overlap(parts[tab], parts[mate])
    m = thin(parts[mate])
    edges = [lo[k], *(e for s in spans for e in s), hi[k]]
    for g0, g1 in zip(edges[::2], edges[1::2]):
        if g1 - g0 > 1e-6:
            parts[tab] = slot(parts[tab], *_span(lo, hi, k, g0, g1))
    for s0, s1 in spans:
        slo, shi = _span(lo, hi, k, s0 - run_out, s1 + run_out)
        if tuple(parts[tab].center())[m] < (lo[m] + hi[m]) / 2:
            shi[m] += margin
        else:
            slo[m] -= margin
        parts[mate] = slot(parts[mate], slo, shi, CLEARANCE / 2)


def _span(lo, hi, k, a, b):
    lo, hi = list(lo), list(hi)
    lo[k], hi[k] = a, b
    return lo, hi


def gates() -> list[tuple[float, float]]:
    """The four openings in y, from the player's right."""
    y, out = T + END_POST, []
    for _ in range(4):
        out.append((y, y + GATE_W))
        y += GATE_W + POST
    return out


def side(y: float) -> Part:
    """Full height from the back to the afzetbalk, then an S-curve (quintic smoothstep, level at both ends) down to the
    lip, which runs to the entrance and ends rounded. The tenon for the afzetbalk stands on top."""
    b = AFZET_X
    ts = [i / 40 for i in range(41)]
    s_curve = [(b - S_LEN * t, H - (H - LIP) * t ** 3 * (10 - 15 * t + 6 * t * t), 0) for t in ts]
    edges = [Line((0, 0, 0), (L, 0, 0)), Line((L, 0, 0), (L, 0, H)), Line((L, 0, H), (b, 0, H)),
             Spline([(x, 0, z) for x, z, _ in s_curve], tangents=[(-1, 0, 0), (-1, 0, 0)]),
             Line((b - S_LEN, 0, LIP), (0, 0, LIP)), Line((0, 0, LIP), (0, 0, 0))]
    profile = Face(Wire(edges))
    profile = profile.fillet_2d(TIP_R, [v for v in profile.vertices() if abs(v.X) + abs(v.Z - LIP) < 1e-6])
    return Pos(0, y, 0) * extrude(profile, amount=T, dir=(0, 1, 0)) + panel(b, y, H, AFZET_W, T, TENON)


def build() -> dict[str, Part]:
    walls = [(g1 + g2) / 2 for (_, g1), (g2, _) in zip(gates(), gates()[1:])]  # tussenwanden on the post centres
    y0, y1, x1 = T - TENON, W - T + TENON, BACK_X + TENON  # across, and back to, the tenon ends
    p = {"side right": side(0), "side left": side(W - T), "end back": panel(BACK_X, y0, 0, T, y1 - y0, H),
         "bottom": panel(0, y0, 0, x1, y1 - y0, T),
         "afzetbalk": panel(AFZET_X, 0, H, AFZET_W, W, T),
         "poortenbalk": panel(BAR_X, y0, FIELD_Z, T, y1 - y0, H - FIELD_Z),
         **{f"tussenwand {i + 1}": panel(BAR_X + T - TENON, y - T / 2, FIELD_Z, x1 - BAR_X - T + TENON, T, H - FIELD_Z)
            for i, y in enumerate(walls)}}
    for s in ("side right", "side left"):
        lo, hi = _overlap(p["end back"], p[s])
        lo[X] += T - TENON  # the tenon on the inner half only, so the side's mortise stays shut toward its end
        p["end back"] = slot(p["end back"], lo, hi)
        tabs(p, "end back", s, Z, [WALL_TENON])
        tabs(p, "bottom", s, X, [(0, BACK_X)], margin=0)  # its corners notched, so the rabbet stops 5 mm short of the side's end
        lo, hi = _overlap(p[s], p["afzetbalk"])
        hi[Y] = lo[Y] + T - TENON if lo[Y] < W / 2 else hi[Y]
        lo[Y] = hi[Y] - (T - TENON) if hi[Y] > W / 2 else lo[Y]
        p[s] = slot(p[s], lo, hi)  # off the outside face, so the tenon is the inner half and its mortise stays shut
        tabs(p, s, "afzetbalk", X, [(AFZET_X + 5 + RUN_OUT + CLEARANCE, AFZET_X + AFZET_W - 5 - RUN_OUT - CLEARANCE)])
        tabs(p, "poortenbalk", s, Z, [WALL_TENON])
    tabs(p, "bottom", "end back", Y, [(y0, y1)], margin=0, run_out=POCKET_R + 0.2)
    for i in range(len(walls)):
        for host in ("poortenbalk", "end back"):
            tabs(p, f"tussenwand {i + 1}", host, Z, [WALL_TENON])
    for g0, g1 in gates():
        p["poortenbalk"] -= panel(BAR_X - 1, g0, FIELD_Z - 1, T + 2, g1 - g0, GATE_H + 1)
    plain, lines = p["poortenbalk"], []
    for (g0, g1), score in zip(reversed(gates()), SCORES):
        strokes = digits(str(score))
        width = max(w.bounding_box().max.X for w in strokes)
        front = Plane(origin=(BAR_X, (g0 + g1) / 2, H - 4 - PROFILE_R - DIGIT_H), x_dir=(0, -1, 0), z_dir=(-1, 0, 0))  # as the player reads it
        for w in strokes:
            w = Pos(-width / 2, 0) * w
            band = w.offset_2d(PROFILE_R, kind=Kind.ARC, side=Side.BOTH, closed=True)
            cut = Face(band) if not w.is_closed else Face(w.offset_2d(PROFILE_R, kind=Kind.ARC)) - Face(w.offset_2d(-PROFILE_R, kind=Kind.ARC))
            p["poortenbalk"] -= extrude(front * cut, amount=DIGIT_DEPTH, dir=(1, 0, 0))
            lines.append(front * w)
    for k, part in p.items():
        part.label = k
    p["poortenbalk"].plain, p["poortenbalk"].engrave = plain, lines  # dxf.py draws the digits as centrelines
    return p


GLYPHS = {  # centrelines, DIGIT_H tall, from the lower left; a 6 mm cut around each
    "0": lambda: [Wire([Line((0, 5.5), (0, 14.5)), ThreePointArc((0, 14.5), (5.5, 20), (11, 14.5)), Line((11, 14.5), (11, 5.5)),
                        ThreePointArc((11, 5.5), (5.5, 0), (0, 5.5))])],
    "1": lambda: [Wire([Line((0, 0), (0, 20))])],
    "2": lambda: [Wire([ThreePointArc((0, 14.5), (5.5, 20), (10, 11.35)), Line((10, 11.35), (0, 0)), Line((0, 0), (11, 0))])],
    "5": lambda: [Wire([Line((10, 20), (0, 20)), Line((0, 20), (0, 11)), Line((0, 11), (4.5, 11)), ThreePointArc((4.5, 11), (10, 5.5), (4.5, 0)),
                        Line((4.5, 0), (0, 0))])],
}


def digits(text: str) -> list[Wire]:
    out, u = [], 0.0
    for ch in text:
        ws = [Pos(u, 0) * w for w in GLYPHS[ch]()]
        out += ws
        u = max(w.bounding_box().max.X for w in ws) + DIGIT_GAP
    return out


def field(p: dict) -> Part:
    """The playing field: the bottom from the entrance to the back wall, between the sides, full thickness."""
    return panel(0, T, 0, BACK_X, W - T * 2, T)


def _grow(f: Face, a: float, b: float) -> Face | None:
    for kind in (Kind.ARC, Kind.INTERSECTION):  # OCC fails some offsets with arcs, square corners leave more
        try:
            return offset(offset(f, a, kind=kind), b, kind=kind)
        except (RuntimeError, ValueError):
            pass
    return None


def _polygon(f: Face) -> Face:
    """f with its curves as 0.5 mm chords, for the faces OCC can't offset with the splines in them."""
    def chords(w):
        pts = []
        for e in w.order_edges():
            n = 1 if e.geom_type == GeomType.LINE else max(2, int(e.length / 0.5))
            pts += [e.position_at(i / n) for i in range(n)]
        return Wire.make_polygon(pts, close=True)
    return Face(chords(f.outer_wire()), [chords(w) for w in f.inner_wires()])


def closed(f: Face, label: str, r: float) -> Face:
    """f with its inside corners filled to the bit radius: the outline closed and each hole opened, one at a time,
    as OCC fails the whole face often; a loop it can't offset stays as drawn and is reported."""
    loops = [(Face(f.outer_wire()), r)] + [(Face(w), -r) for w in f.inner_wires()]
    done = []
    for g, d in loops:
        h = _grow(g, d, -d) or _grow(_polygon(g), d, -d)
        if h is None:
            print(f"{label}: a loop left as drawn, OCC can't offset it: {tuple(round(v) for v in g.bounding_box().size)} at {tuple(round(v) for v in g.center())}")
        done.append(h or g)
    out = done[0]
    for h in done[1:]:
        out = out - h
    return out


def _layers(part: Part):
    """(z0, z1, faces) for each slab of part between its faces across the thin axis, faces moved to z = 0."""
    a, bb = thin(part), part.bounding_box()
    levels = sorted({round(tuple(f.center())[a], 3) for f in part.faces() if abs(tuple(f.normal_at())[a]) > 0.999})
    for z0, z1 in zip(levels, levels[1:]):
        lo, hi = list(bb.min), list(bb.max)
        lo[a], hi[a] = (z0 + z1) / 2, (z0 + z1) / 2 + 0.01
        back = [0.0] * 3
        back[a] = -lo[a]
        yield z0, z1, [Pos(*back) * f for f in (part & _box(lo, hi)).faces()
                       if abs(tuple(f.normal_at())[a]) > 0.999 and abs(tuple(f.center())[a] - lo[a]) < 1e-3]


def _fuse(faces):
    out = faces[0]
    for f in faces[1:]:
        out = out + f
    return out


def machined(part: Part) -> Part:
    """What the bits leave of a part: the outline closed by the profile bit's radius, then each layer's pockets, run
    out past the outline as dxf.MOUTH does, opened by the pocket bit's radius."""
    a = thin(part)
    n = [0.0] * 3
    n[a] = 1.0
    layers = list(_layers(part))
    outline = _fuse([f for *_, fs in layers for f in fs])
    filled = _fuse([closed(f, part.label, PROFILE_R) for f in outline.faces()])
    out = []
    for z0, z1, fs in layers:
        left = filled
        for g in (outline - _fuse(fs)).faces():
            reach = g + (offset(g, POCKET_R + 0.1, kind=Kind.INTERSECTION) - outline)
            cut = [h for f in reach.faces() for h in [_grow(f, -POCKET_R, POCKET_R)] if h is not None]
            if len(cut) < len(reach.faces()):
                print(f"{part.label}: a pocket at {tuple(round(v) for v in g.center())} the pocket bit can't reach, or OCC can't offset")
            for h in cut:
                left = left - h
        out += [Pos(*[c * z0 for c in n]) * extrude(f, amount=z1 - z0, dir=tuple(n)) for f in left.faces()]
    return Compound(out)


def thinnest(part: Part, widths=(3.0, 4.0, 5.0, 6.0)) -> float:
    """The largest of widths that every layer of part holds everywhere: opening a layer by half of it loses nothing
    bigger than the tip of a 45 degree corner."""
    best = 0.0
    for w in widths:
        r = w / 2 - 0.01
        for *_, fs in _layers(part):
            for f in fs:
                kept = _grow(f, -r, r) or _grow(_polygon(f), -r, r)
                lost = (f - kept).faces() if kept is not None else [f]
                if any(g.area > 1.3 * r * r for g in lost):
                    return best
        best = w
    return best


def collisions(p: dict, shapes: dict) -> list[tuple[str, str, float]]:
    keys, out = list(p), []
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            lo, hi = _overlap(p[a], p[b])
            if all(h > l for l, h in zip(lo, hi)):
                v = (shapes[a] & shapes[b]).volume
                if v > 1e-3:
                    out.append((a, b, round(v, 2)))
    return out


def exploded(p: dict) -> dict[str, tuple[float, float, float]]:
    """Offsets in mm for the exploded view: walls out along their thin axis, the insides up."""
    off = {"side right": (0, -160, 0), "side left": (0, 160, 0), "end back": (160, 0, 0),
           "bottom": (0, 0, 0), "afzetbalk": (0, 0, 140), "poortenbalk": (0, 0, 140)}
    off |= {k: (60, 0, 260) for k in p if k.startswith("tussenwand")}
    return off


if __name__ == "__main__":
    p = build()
    (OUT / "stl").mkdir(parents=True, exist_ok=True)
    export_step(Compound(children=list(p.values()), label="sjoelbak"), OUT / "sjoelbak.step")
    for k, part in p.items():
        export_stl(part, OUT / "stl" / f"{k}.stl")
    (OUT / "explode.json").write_text(json.dumps(exploded(p), indent=1))
    print("nominal collisions:", collisions(p, p))
    print("machined collisions:", collisions(p, {k: machined(getattr(v, "plain", v)) for k, v in p.items()}))
    print("thinnest material, mm:", {k: thinnest(v) for k, v in p.items()})
    f = field(p)
    print("field cut away:", (f - p["bottom"]).volume, "mm3")
