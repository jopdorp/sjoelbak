"""Sjoelbak from one 620 x 2500 sheet of 12 mm birch plywood (CP/CP), to the ANS Spelreglement 2026.09 figures 1 and 2
(https://sjoelsport.nl/wp-content/uploads/2026/09/Spelreglement-ANS-versie-2026.09.pdf).

x runs from the open player's end to the back wall, y across from the player's right, z up from the floor. The sides are
full height up to the afzetbalk, which lies on them, and drop in an S-curve to a low lip at the entrance. The
poortenbalk, standing 12 above them, and the back wall drop into 6 mm housings in the sides' inside faces, open at the
top, and the afzetbalk sits on their tops in housings in its underside. The tussenwanden go with 6 mm tenons into 7 mm
blind mortises in the back wall and the poortenbalk's back. The bottom sits in a 6 mm rabbet open at the lower edge of the sides and back wall, so the playing field is never cut. No tenon is relieved: each mortise runs out past its
tenon's ends far enough to take both bits' corner radii under the shoulder.
Run: uv run python sjoelbak.py  -> out/sjoelbak.step, out/stl/, out/explode.json, renders/maten_*.png, verification
"""
import csv
import json
from pathlib import Path

from build123d import (Align, Axis, Box, Compound, Cylinder, Face, GeomType, Kind, Line, Part, Plane, Pos, Side, Spline, ThreePointArc, Wire, export_step,
                       export_stl, extrude, fillet, offset)

T = 12.0  # birch ply, every part but these two
BOARD_T = 14.0  # back wall and poortenbalk, ANS: from a solid plank faced down on the CNC
L, W = 2000.0, 410.0  # outside, ANS fig. 1 and 2
FIELD_Z = T  # top of the playing field; the bottom sits flush with the sides' lower edge
H = FIELD_Z + 51  # ANS fig. 2: 63 for the side including the bottom, so 51 above the field
LIP, S_LEN, TIP_R = FIELD_Z + 17, 220.0, 10.0  # the sides' height at the entrance, the S-curve down to it, its rounded tip
GATE_W, GATE_H, POST, END_POST = 60.0, 17.0, 34.0, 22.0  # ANS fig. 2
BAR_X = L - 390  # front face of the poortenbalk, ANS fig. 1
BACK_X = L - BOARD_T  # inside face of the back wall
AFZET_X, AFZET_W, AFZET_HOUSING = L - 1570, 55.0, 6.0  # front edge, ANS fig. 1; width scaled off fig. 1; the sides sit this deep in its underside
SCORES = (10, 15, 20, 5)  # left to right as the player sees them, ANS 2.3's 2-3-4-1 as points
BAR_H = 63.0  # the poortenbalk above the field, so it stands 12 over the sides
DIGIT_H, DIGIT_GAP, DIGIT_DEPTH = 18.0, 9.0, 1.0  # stick digits on the 6 mm bit's centreline: 3 mm between strokes
TENON, MORTISE = 6.0, 7.0  # every mortise blind from the inside face, 1 mm left under the tenon
CLEARANCE = 0.3  # per joint: a 6 mm tenon gets a 6.3 mm mortise, two passes of the 6 mm bit
PROFILE_D, POCKET_D = 6.0, 6.0  # bits: through cuts, pockets and digits (one bit, no tool change)
PROFILE_R, POCKET_R = PROFILE_D / 2, POCKET_D / 2
RUN_OUT = PROFILE_R + POCKET_R + 0.2  # mortise past each tenon end: the tenon's root fillet and the mortise's corners sit under the shoulder
LID_T, GROOVE = 9.0, 4.0  # the lid over the middle vakken, from a leftover; it runs in grooves in the outer tussenwanden
LID_SLOT = max(LID_T + 1, PROFILE_D + 0.2)  # slot in the back wall and grooves; a hair over the bit, so it is a pocket, not a plunge line
LID_WOOD = 10.0  # wood above the slot in the back wall
SCHIJF_D, SCHIJF_T, LAYERS = 52.0, 13.0, 2  # official schijven, stored zigzag in 2 layers under the lid
LID_Z = H - LID_WOOD - LID_SLOT  # the lid's underside
LID_POCKET = max(0.0, FIELD_Z + LAYERS * SCHIJF_T + 1 - LID_Z)  # under the lid, only when the layers don't fit
LID_BAND, FINGER_D, FINGER_X = 20.0, 20.0, L - 40  # the lid's unpocketed rear band, and a hole to pull it out
WALL_TENON = (FIELD_Z + 11.5, LID_Z - 11.5)  # 5 mm of wood left past the run-out and clearance, to the rabbet and to the slot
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
    lip, which runs to the entrance and ends rounded."""
    b = AFZET_X
    ts = [i / 40 for i in range(41)]
    s_curve = [(b - S_LEN * t, H - (H - LIP) * t ** 3 * (10 - 15 * t + 6 * t * t), 0) for t in ts]
    edges = [Line((0, 0, 0), (L, 0, 0)), Line((L, 0, 0), (L, 0, H)), Line((L, 0, H), (b, 0, H)),
             Spline([(x, 0, z) for x, z, _ in s_curve], tangents=[(-1, 0, 0), (-1, 0, 0)]),
             Line((b - S_LEN, 0, LIP), (0, 0, LIP)), Line((0, 0, LIP), (0, 0, 0))]
    profile = Face(Wire(edges))
    profile = profile.fillet_2d(TIP_R, [v for v in profile.vertices() if abs(v.X) + abs(v.Z - LIP) < 1e-6])
    return Pos(0, y, 0) * extrude(profile, amount=T, dir=(0, 1, 0))


def build() -> dict[str, Part]:
    walls = [(g1 + g2) / 2 for (_, g1), (g2, _) in zip(gates(), gates()[1:])]  # tussenwanden on the post centres
    y0, y1, x1 = T - TENON, W - T + TENON, BACK_X + TENON  # across, and back to, the tenon ends
    p = {"side right": side(0), "side left": side(W - T), "end back": panel(BACK_X, y0, 0, BOARD_T, y1 - y0, H),
         "bottom": panel(0, y0, 0, x1, y1 - y0, T),
         "afzetbalk": panel(AFZET_X, 0, H - AFZET_HOUSING, AFZET_W, W, T),
         "poortenbalk": fillet(panel(BAR_X, y0, FIELD_Z, BOARD_T, y1 - y0, BAR_H).edges().filter_by(Axis.X).group_by(Axis.Z)[-1], 8),
         **{f"tussenwand {i + 1}": panel(BAR_X + BOARD_T - TENON, y - T / 2, FIELD_Z, x1 - BAR_X - BOARD_T + TENON, T,
                                         (H if i != 1 else LID_Z - 0.5) - FIELD_Z) for i, y in enumerate(walls)}}
    xa, ya, yb = BAR_X + BOARD_T, walls[0] + T / 2, walls[2] - T / 2  # the lid's vak: poortenbalk to back, between the outer walls
    slope = Face(Wire.make_polygon([(xa, 0, H), (xa, 0, FIELD_Z + BAR_H), (BACK_X, 0, H)]))  # outer walls rise to the poortenbalk's top
    for i in (0, 2):
        p[f"tussenwand {i + 1}"] += Pos(0, walls[i] - T / 2, 0) * extrude(slope, amount=T, dir=(0, 1, 0))
    p["lid"] = panel(xa, ya - GROOVE + CLEARANCE / 2, LID_Z, L - xa, yb - ya + 2 * GROOVE - CLEARANCE, LID_T)
    if LID_POCKET:
        p["lid"] -= panel(xa - 1, ya, LID_Z - 1, L - LID_BAND - xa + 1, yb - ya, LID_POCKET + 1)
    p["lid"] -= Pos(FINGER_X, (ya + yb) / 2, LID_Z - 1) * Cylinder(FINGER_D / 2, LID_T + 2, align=(Align.CENTER, Align.CENTER, Align.MIN))
    for s in ("side right", "side left"):
        if AFZET_HOUSING:
            p["afzetbalk"] = slot(p["afzetbalk"], *_overlap(p["afzetbalk"], p[s]), CLEARANCE / 2)
        for wall in ("poortenbalk", "end back"):
            lo, hi = _overlap(p[wall], p[s])
            p[s] = slot(p[s], (lo[X], lo[Y], 0), (hi[X], hi[Y], H), CLEARANCE / 2)
        tabs(p, "bottom", s, X, [(0, x1)], margin=0)
    tabs(p, "bottom", "end back", Y, [(y0, y1)], margin=0, run_out=POCKET_R + 0.2)
    for i in range(len(walls)):
        for host in ("poortenbalk", "end back"):
            tabs(p, f"tussenwand {i + 1}", host, Z, [WALL_TENON])
    ends = GROOVE + PROFILE_R + 0.2  # past the lid's corners, so the bit's radius stays clear of them
    p["end back"] -= panel(BACK_X - 1, ya - ends, LID_Z, BOARD_T + 2, yb - ya + 2 * ends, LID_SLOT)
    p["tussenwand 1"] -= panel(xa - TENON - 1, ya - GROOVE, LID_Z, x1 - xa + TENON + 2, GROOVE + 1, LID_SLOT)
    p["tussenwand 3"] -= panel(xa - TENON - 1, yb - 1, LID_Z, x1 - xa + TENON + 2, GROOVE + 1, LID_SLOT)
    for g0, g1 in gates():
        p["poortenbalk"] -= panel(BAR_X - 1, g0, FIELD_Z - 1, BOARD_T + 2, g1 - g0, GATE_H + 1)
    plain, lines = p["poortenbalk"], []
    for (g0, g1), score in zip(reversed(gates()), SCORES):
        strokes = digits(str(score))
        width = max(w.bounding_box().max.X for w in strokes)
        front = Plane(origin=(BAR_X, (g0 + g1) / 2, FIELD_Z + (GATE_H + BAR_H - DIGIT_H) / 2), x_dir=(0, -1, 0), z_dir=(-1, 0, 0))  # as the player reads it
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


GLYPHS = {  # centrelines, DIGIT_H tall, from the lower left; a 6 mm cut around each, 9 between strokes leaves 3 of wood
    "0": lambda: [Wire([Line((0, 5.5), (0, 12.5)), ThreePointArc((0, 12.5), (5.5, 18), (11, 12.5)), Line((11, 12.5), (11, 5.5)),
                        ThreePointArc((11, 5.5), (5.5, 0), (0, 5.5))])],
    "1": lambda: [Wire([Line((0, 0), (0, 18))])],
    "2": lambda: [Wire([ThreePointArc((0, 12.5), (5.5, 18), (9.71, 8.96)), ThreePointArc((9.71, 8.96), (6, 3), (0, 0)), Line((0, 0), (11, 0))])],
    "5": lambda: [Wire([Line((10, 18), (0, 18)), Line((0, 18), (0, 9)), Line((0, 9), (4.5, 9)), ThreePointArc((4.5, 9), (9, 4.5), (4.5, 0)),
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
           "bottom": (0, 0, 0), "afzetbalk": (0, 0, 140), "poortenbalk": (0, 0, 140), "lid": (160, 0, 300)}
    off |= {k: (60, 0, 260) for k in p if k.startswith("tussenwand")}
    return off


def runs(part: Part, axis: int, at) -> list[tuple[float, float]]:
    """Where a thin probe along axis through at passes through wood."""
    lo, size = [c - 0.25 for c in at], [0.5] * 3
    lo[axis], size[axis] = -10, L + 20
    return sorted(((b := s.bounding_box()).min.X, b.min.Y, b.min.Z)[axis:axis + 1] + (b.max.X, b.max.Y, b.max.Z)[axis:axis + 1]
                  for s in (part & panel(*lo, *size)).solids())


def storage(p: dict) -> tuple[dict[str, Part], list[int], float]:
    """30 official schijven in the two middle vakken, zigzag between the walls, LAYERS high; the places per vak and
    layer, and the height left above the top layer."""
    b = [p[f"tussenwand {i}"].bounding_box() for i in (1, 2, 3)]
    x0, x1 = p["poortenbalk"].bounding_box().max.X, p["end back"].bounding_box().min.X
    r, per_vak, spots = SCHIJF_D / 2 + 0.1, [], []
    for ya, yb in ((b[0].max.Y, b[1].min.Y), (b[1].max.Y, b[2].min.Y)):
        dy = yb - ya - 2 * r
        dx = ((2 * r) ** 2 - dy ** 2) ** 0.5
        per_vak.append(n := int((x1 - x0 - 2 * r) / dx) + 1)
        spots += [(x0 + r + i * dx, ya + r + dy * (i % 2), FIELD_Z + k * SCHIJF_T) for k in range(LAYERS) for i in range(n)]
    discs = {f"schijf {i + 1}": Pos(*xyz) * Cylinder(SCHIJF_D / 2, SCHIJF_T, align=(Align.CENTER, Align.CENTER, Align.MIN))
             for i, xyz in enumerate(spots[:30])}
    return discs, per_vak, LID_Z + LID_POCKET - FIELD_Z - LAYERS * SCHIJF_T


def mouths(p: dict) -> dict[str, float]:
    """How far each tussenwand's end face, groove side, reaches past the mouth of its mortise; under 0 the mouth shows."""
    out = {}
    for host, hx, tx in (("poortenbalk", -0.5, 0.5), ("end back", 0.5, -0.5)):
        face = p[host].bounding_box().max.X if host == "poortenbalk" else p[host].bounding_box().min.X
        for k in [k for k in p if k.startswith("tussenwand")]:
            b = p[k].bounding_box()
            yc, y_side = b.center().Y, {"tussenwand 1": b.max.Y - 0.5, "tussenwand 3": b.min.Y + 0.5}.get(k, b.center().Y)
            segs = runs(p[host], Z, (face + hx, yc, 0))
            lo, hi = segs[0][1], segs[1][0]
            out[f"{k} in {host}"] = max((min(lo - c0, c1 - hi) for c0, c1 in runs(p[k], Z, (face + tx, y_side, 0))), default=-1.0)
    return out


def wedstrijdmaten(p: dict) -> list[list]:
    """The ANS and sportinfrastructuur.nl C0088 figures against the model, each with where a gauge of the official length
    goes in the FreeCAD file: rows of what, official, model, tolerance, status, gauge start x, y, z, axis."""
    b = {k: v.bounding_box() for k, v in p.items()}
    sr, sl, pb, eb, af = b["side right"], b["side left"], b["poortenbalk"], b["end back"], b["afzetbalk"]
    x_pb, xp = pb.min.X, pb.min.X + BOARD_T / 2
    segs = runs(p["poortenbalk"], Y, (xp, 0, FIELD_Z + 1))
    gaps = [(a[1], c[0]) for a, c in zip(segs, segs[1:])]
    gate_h = runs(p["poortenbalk"], Z, (xp, sum(gaps[0]) / 2, 0))[0][0] - FIELD_Z
    rows = [("lengte", 2000, sr.size.X, 3, (0, -6, 0), X), ("buitenbreedte", 410, sl.max.Y - sr.min.Y, 1, (L + 6, 0, H), Y),
            ("binnenbreedte", 386, sl.min.Y - sr.max.Y, 1, (1000, sr.max.Y, H + 6), Y),
            ("voorkant poortenbalk tot achterkant", 390, L - x_pb, 1, (x_pb, -6, H), X),
            ("voorkant afzetbalk tot achterkant", 1570, L - af.min.X, 2, (af.min.X, W + 6, H), X),
            ("voorkant afzetbalk vanaf ingang", 430, af.min.X, 1, (0, W + 6, H + 10), X),
            ("zijwand hoogte", 63, sr.size.Z, 1, (L - 50, -6, 0), Z), ("zijwand dikte", 12, sr.size.Y, 1, (L - 50, 0, H + 6), Y),
            ("achterwand hoogte", 63, eb.size.Z, 1, (L + 6, W / 2, 0), Z), ("achterwand dikte", 14, eb.size.X, 1, (eb.min.X, W / 2, H + 6), X),
            ("poortenbalk hoogte", 63, pb.size.Z, 1, (x_pb - 6, W / 2, FIELD_Z), Z),
            ("poortenbalk dikte", 14, pb.size.X, 1, (x_pb, W / 2, pb.max.Z + 6), X),
            ("tussenwand dikte", 12, b["tussenwand 2"].size.Y, 1, (BACK_X - 20, b["tussenwand 2"].min.Y, H + 6), Y),
            *[(f"poort {i + 1} breedte", 60, g1 - g0, 1, (x_pb - 6, g0, FIELD_Z + 8), Y) for i, (g0, g1) in enumerate(gaps)],
            ("poort hoogte", 17, gate_h, 1, (x_pb - 6, sum(gaps[0]) / 2, FIELD_Z), Z),
            ("eerste poort vanaf zijwand", 22, gaps[0][0] - sr.max.Y, 1, (x_pb - 6, sr.max.Y, FIELD_Z + 3), Y),
            ("laatste poort tot zijwand", 22, sl.min.Y - gaps[-1][1], 1, (x_pb - 6, gaps[-1][1], FIELD_Z + 3), Y),
            *[(f"tussen poort {i + 1} en {i + 2}", 34, c - a, 1, (x_pb - 6, a, FIELD_Z + 3), Y) for i, ((_, a), (c, _)) in enumerate(zip(gaps, gaps[1:]))],
            ("afzetbalk lengte", 410, af.size.Y, 1, (af.max.X + 6, 0, af.max.Z), Y),
            ("afzetbalk breedte", 55, af.size.X, 1, (af.min.X, -6, af.max.Z), X),
            ("afzetbalk dikte", 5, af.size.Z, 1, (af.min.X - 6, W / 2, af.min.Z), Z),
            ("bodem dikte", 4, b["bottom"].size.Z, 1, (-6, W / 2, 0), Z),
            ("schijf dikte (uit de 12 mm plaat)", SCHIJF_T, T, 1, (-80, 20, 0), Z),
            ("schijf diameter (alleen in dxf.py)", SCHIJF_D, None, 1, (-80, 20, 0), Y),
            ("controlelijn onder achterkant afzetbalk x", "lijn", f"{af.max.X:g} niet gefreesd", "", None, ""),
            ("cijfers op de poortjes", "2-3-4-1", "-".join(map(str, SCORES)), "", None, "")]
    return [[what, off, round(m, 1) if isinstance(m, float) else m, tol,
             "niet in 3D" if m is None else "ok" if isinstance(m, float) and abs(m - off) <= tol + 1e-6 else "AFWIJKING", *(at or ("", "", "")), "XYZ"[ax] if at else ""]
            for what, off, m, tol, at, ax in rows]


if __name__ == "__main__":
    p = build()
    (OUT / "stl").mkdir(parents=True, exist_ok=True)
    export_step(Compound(children=list(p.values()), label="sjoelbak"), OUT / "sjoelbak.step")
    for k, part in p.items():
        export_stl(part, OUT / "stl" / f"{k}.stl")
    (OUT / "explode.json").write_text(json.dumps(exploded(p), indent=1))
    maten = wedstrijdmaten(p)
    with open(OUT / "wedstrijdmaten.csv", "w", newline="") as f:
        csv.writer(f).writerows([["what", "official", "model", "tolerance", "status", "x", "y", "z", "axis"], *maten])
    for row in maten:
        print(*row[:5], sep=" | ")
    discs, per_vak, free = storage(p)
    print(f"stored {len(discs)} schijven, places per vak and layer {per_vak}, {free:g} free above them, collisions:",
          collisions(p | discs, p | discs))
    print("mortise mouths covered past their ends, mm:", {k: round(v, 2) for k, v in mouths(p).items()})
    print(f"lid slot {LID_SLOT:g}, pocket {LID_POCKET:g}, wood above the slot {H - LID_Z - LID_SLOT:g}")
    print("nominal collisions:", collisions(p, p))
    print("machined collisions:", collisions(p, {k: machined(getattr(v, "plain", v)) for k, v in p.items()}))
    print("thinnest material, mm:", {k: thinnest(v) for k, v in p.items()})
    f = field(p)
    print("field cut away:", (f - p["bottom"]).volume, "mm3")
    import maten

    maten.write(p)
