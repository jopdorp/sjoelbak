"""Sjoelbak from one 620 x 2500 sheet of 12 mm birch plywood (CP/CP), to the ANS Spelreglement 2026.09 figures 1 and 2
(https://sjoelsport.nl/wp-content/uploads/2026/09/Spelreglement-ANS-versie-2026.09.pdf).

x runs from the open player's end to the back wall, y across from the player's right, z up from the floor. Box joints
at the two back corners; the sides swoop down toward the entrance. Every other joint is a 6 mm tenon in a 7 mm blind
mortise from the inside face, so the outside stays clean: bottom, ribs and poortenbalk into the sides, the flat afzetbalk
into notches open at the side tops, bottom and tussenwanden into the back wall, the tussenwanden into the poortenbalk's back.
Joint corners get T-bones (slot); where a tenon leaves the bottom the relief goes into the tenon, so the playing field is
never cut.
Run: uv run python sjoelbak.py  -> out/sjoelbak.step, out/stl/, out/explode.json, out/dxf/, verification
"""
import json
from pathlib import Path

from build123d import (Align, Box, Compound, Cylinder, Face, Kind, Line, Part, Plane, Pos, Rot, Spline, Text, Wire, export_step,
                       export_stl, extrude, offset)

T = 12.0  # birch ply, every part
L, W = 2000.0, 410.0  # outside, ANS fig. 1 and 2
RIB_H = 18.0
FIELD_Z = RIB_H + T  # top of the playing field above the floor
H = FIELD_Z + 51  # ANS fig. 2: 63 for the side including the bottom, so 51 above the field
LOW, SWOOP = FIELD_Z + 13, 900.0  # the sides' height at the entrance, and where they reach full height
GATE_W, GATE_H, POST, END_POST = 60.0, 17.0, 34.0, 22.0  # ANS fig. 2
BAR_X = L - 390  # front face of the poortenbalk, ANS fig. 1
AFZET_X, AFZET_W, AFZET_CLEAR = L - 1570, 55.0, 25.0  # front edge, ANS fig. 1; width scaled off fig. 1, clearance under it assumed
SEAT = FIELD_Z + AFZET_CLEAR + T  # side height under the afzetbalk, flush with its top
RIBS = 7
SCORES = (10, 15, 20, 5)  # left to right as the player sees them, ANS 2.3's 2-3-4-1 as points
DIGIT, DIGIT_DEPTH = 28.0, 2.0
TENON, MORTISE = 6.0, 7.0  # every mortise blind from the inside face, 1 mm left under the tenon
CLEARANCE = 0.2  # fit gap per mating face pair, as keukenkast
DOGBONE_D = 6.1  # keukenkast maten.py, the 6 mm bit
BIT_R = 3.0
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
OUT = Path(__file__).parent / "out"
X, Y, Z = 0, 1, 2


def panel(x, y, z, dx, dy, dz) -> Part:
    return Pos(x, y, z) * Box(dx, dy, dz, align=Align.MIN)


def _box(lo, hi) -> Part:
    return panel(*lo, *(h - l for l, h in zip(lo, hi)))


def _overlap(a: Part, b: Part):
    A, B = a.bounding_box(), b.bounding_box()
    return [max(p, q) for p, q in zip(A.min, B.min)], [min(p, q) for p, q in zip(A.max, B.max)]


def thin(p: Part) -> int:
    size = tuple(p.bounding_box().size)
    return size.index(min(size))


def slot(p: Part, lo, hi, along: int, grow: float = 0.0) -> Part:
    """Cuts the box lo..hi from p, through or blind, grown by grow across p's face, with a T-bone at each inside corner
    that reaches past the box along `along` (keukenkast joints.pocket, without its cover test: bones may show outside here)."""
    a = thin(p)
    v = 3 - a - along
    bb = p.bounding_box()
    pmin, pmax = tuple(bb.min), tuple(bb.max)
    lo, hi = list(lo), list(hi)
    for i in (along, v):
        lo[i], hi[i] = lo[i] - grow, hi[i] + grow
    out = [l - (l <= m + 1e-6) for l, m in zip(lo, pmin)], [h + (h >= m - 1e-6) for h, m in zip(hi, pmax)]  # clear of p's faces
    cut, r = _box(*out), DOGBONE_D / 2
    for cu in (lo[along], hi[along]):
        for cv, sv in ((lo[v], 1), (hi[v], -1)):
            if pmin[along] + 1e-6 < cu < pmax[along] - 1e-6 and pmin[v] + 1e-6 < cv < pmax[v] - 1e-6:
                c = [0.0] * 3
                c[along], c[v], c[a] = cu, cv + sv * r, out[0][a]
                cut += Pos(*c) * (Rot(0, 90, 0), Rot(-90, 0, 0), Rot())[a] * Cylinder(r, out[1][a] - out[0][a], align=(Align.CENTER, Align.CENTER, Align.MIN))
    return p - cut


def tabs(parts: dict, tab: str, mate: str, k: int, spans: list[tuple[float, float]], slots: bool = True) -> None:
    """Tabs of `tab` along axis k over spans, into `mate`. The rest of their overlap is cut from `tab`, its bones
    reaching into the tabs along the joint, so nothing is taken from the tab part's body; the mortises in `mate` run
    MORTISE deep, are grown by the clearance and boned along their longer side."""
    lo, hi = _overlap(parts[tab], parts[mate])
    m = thin(parts[mate])
    along = 3 - thin(parts[tab]) - m
    edges = [lo[k], *(e for s in spans for e in s), hi[k]]
    for g0, g1 in zip(edges[::2], edges[1::2]):
        if g1 - g0 > 1e-6:
            parts[tab] = slot(parts[tab], *_span(lo, hi, k, g0, g1), along)
    for s0, s1 in spans if slots else ():
        slo, shi = _span(lo, hi, k, s0, s1)
        if tuple(parts[tab].center())[m] < (lo[m] + hi[m]) / 2:
            shi[m] += MORTISE - TENON
        else:
            slo[m] -= MORTISE - TENON
        inplane = [i for i in range(3) if i != m]
        long = max(inplane, key=lambda i: (round(shi[i] - slo[i], 3), i != Z))
        parts[mate] = slot(parts[mate], slo, shi, long, CLEARANCE / 2)


def _span(lo, hi, k, a, b):
    lo, hi = list(lo), list(hi)
    lo[k], hi[k] = a, b
    return lo, hi


def box_joint(parts: dict, a: str, b: str, n: int = 5) -> None:
    """Fingers over the height: a keeps the even ones, b the odd; each slot's bones reach along the fingers."""
    lo, hi = _overlap(parts[a], parts[b])
    step = (hi[Z] - lo[Z]) / n
    for i in range(n):
        name, mate = (b, a) if i % 2 == 0 else (a, b)
        slo, shi = _span(lo, hi, Z, lo[Z] + i * step, lo[Z] + (i + 1) * step)
        parts[name] = slot(parts[name], slo, shi, Z, CLEARANCE / 2)


def gates() -> list[tuple[float, float]]:
    """The four openings in y, from the player's right."""
    y, out = T + END_POST, []
    for _ in range(4):
        out.append((y, y + GATE_W))
        y += GATE_W + POST
    return out


def side(y: float) -> Part:
    """Full height from SWOOP to the back, an S-curve down to the afzetbalk seat, flat under it, another down to LOW."""
    a, b = AFZET_X + AFZET_W, AFZET_X
    s = lambda p, q: Spline((p, 0, H if p == SWOOP else SEAT), (q, 0, SEAT if q == a else LOW), tangents=[(-1, 0, 0), (-1, 0, 0)])  # noqa: E731
    edges = [Line((0, 0, 0), (L, 0, 0)), Line((L, 0, 0), (L, 0, H)), Line((L, 0, H), (SWOOP, 0, H)), s(SWOOP, a),
             Line((a, 0, SEAT), (b, 0, SEAT)), s(b, 0), Line((0, 0, LOW), (0, 0, 0))]
    return Pos(0, y, 0) * extrude(Face(Wire(edges)), amount=T, dir=(0, 1, 0))


def build() -> dict[str, Part]:
    pitch = (L - T - 2 * T) / RIBS
    rib_x = [2 * T + i * pitch for i in range(RIBS)]  # the first one carries the open entrance
    walls = [(g1 + g2) / 2 for (_, g1), (g2, _) in zip(gates(), gates()[1:])]  # tussenwanden on the post centres
    y0, y1, x1 = T - TENON, W - T + TENON, L - T + TENON  # across, and back to, the tenon ends
    p = {"side right": side(0), "side left": side(W - T), "end back": panel(L - T, 0, 0, T, W, H),
         "bottom": panel(0, y0, RIB_H, x1, y1 - y0, T),
         **{f"rib {i + 1}": panel(x - T / 2, y0, 0, T, y1 - y0, RIB_H) for i, x in enumerate(rib_x)},
         "afzetbalk": panel(AFZET_X, y0, SEAT - T, AFZET_W, y1 - y0, T),
         "poortenbalk": panel(BAR_X, y0, FIELD_Z, T, y1 - y0, H - FIELD_Z),
         **{f"tussenwand {i + 1}": panel(BAR_X + T - TENON, y - T / 2, FIELD_Z, x1 - BAR_X - T + TENON, T, H - FIELD_Z)
            for i, y in enumerate(walls)}}
    notch = (AFZET_X + 10, AFZET_X + AFZET_W - 10)
    for s in ("side right", "side left"):
        box_joint(p, s, "end back")
        mids = [(a + b) / 2 for a, b in zip(rib_x, rib_x[1:] + [L - T])]  # between the ribs, so mortises don't stack
        tabs(p, "bottom", s, X, [(c - 40, c + 40) for c in mids])
        for i in range(RIBS):
            tabs(p, f"rib {i + 1}", s, Z, [(4, RIB_H)])
        tabs(p, "afzetbalk", s, X, [notch], slots=False)
        lo, hi = _overlap(p["afzetbalk"], p[s])
        lo, hi = [notch[0], lo[Y] - (lo[Y] < W / 2), SEAT - T], [notch[1], hi[Y] + (hi[Y] > W / 2), SEAT + 10]
        p[s] = slot(p[s], lo, hi, X, CLEARANCE / 2)  # open to the top, so the afzetbalk drops in
        tabs(p, "poortenbalk", s, Z, [(FIELD_Z + 20, H - 12)])
    tabs(p, "bottom", "end back", Y, [(W / 4 - 50, W / 4 + 50), (3 * W / 4 - 50, 3 * W / 4 + 50)])
    for i in range(len(walls)):
        for host in ("poortenbalk", "end back"):
            tabs(p, f"tussenwand {i + 1}", host, Z, [(FIELD_Z + 6, H - 6)])
    for g0, g1 in gates():
        p["poortenbalk"] -= panel(BAR_X - 1, g0, FIELD_Z - 1, T + 2, g1 - g0, GATE_H + 1)
    face = Plane(origin=(0, 0, 0), x_dir=(0, -1, 0), z_dir=(-1, 0, 0))  # the front, as the player reads it
    for (g0, g1), score in zip(reversed(gates()), SCORES):
        at = Pos(BAR_X, (g0 + g1) / 2, (FIELD_Z + GATE_H + H) / 2)
        p["poortenbalk"] -= extrude(at * (face * Text(str(score), DIGIT, font_path=FONT, align=(Align.CENTER, Align.CENTER))), amount=-DIGIT_DEPTH)
    for k, part in p.items():
        part.label = k
    return p


def field(p: dict) -> Part:
    """The playing field: the bottom from the entrance to the back wall, between the sides, full thickness."""
    return panel(0, T, RIB_H, L - T, W - T * 2, T)


def _grow(f: Face, a: float, b: float) -> Face | None:
    for kind in (Kind.ARC, Kind.INTERSECTION):  # OCC fails some offsets with arcs, square corners leave more
        try:
            return offset(offset(f, a, kind=kind), b, kind=kind)
        except RuntimeError:
            pass
    return None


def closed(f: Face, label: str) -> Face:
    """f with its inside corners filled to the bit radius: the outline closed and each hole opened, one at a time,
    as OCC fails the whole face often; a loop it can't offset stays as drawn and is reported."""
    loops = [(Face(f.outer_wire()), BIT_R)] + [(Face(w), -BIT_R) for w in f.inner_wires()]
    done = []
    for g, r in loops:
        h = _grow(g, r, -r)
        if h is None:
            print(f"{label}: a loop left as drawn, OCC can't offset it: {tuple(round(v) for v in g.bounding_box().size)} at {tuple(round(v) for v in g.center())}")
        done.append(h or g)
    out = done[0]
    for h in done[1:]:
        out = out - h
    return out


def machined(part: Part) -> Part:
    """What a 6 mm bit leaves of a part: each layer between its faces across the tool axis, closed by the bit radius."""
    a, bb = thin(part), part.bounding_box()
    levels = sorted({round(tuple(f.center())[a], 3) for f in part.faces() if abs(tuple(f.normal_at())[a]) > 0.999})
    n = [0.0] * 3
    n[a] = 1.0
    out = []
    for z0, z1 in zip(levels, levels[1:]):
        lo, hi = list(bb.min), list(bb.max)
        lo[a], hi[a] = (z0 + z1) / 2, (z0 + z1) / 2 + 0.01
        for f in (part & _box(lo, hi)).faces():
            if abs(tuple(f.normal_at())[a]) > 0.999 and abs(tuple(f.center())[a] - lo[a]) < 1e-3:
                f = closed(f, part.label)
                out.append(Pos(*[c * (z0 - lo[a]) for c in n]) * extrude(f, amount=z1 - z0, dir=tuple(n)))
    return Compound(out)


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
    """Offsets in mm for the exploded view: walls out along their thin axis, the insides up, ribs down."""
    off = {"side right": (0, -160, 0), "side left": (0, 160, 0), "end back": (160, 0, 0),
           "bottom": (0, 0, 0), "afzetbalk": (0, 0, 140), "poortenbalk": (0, 0, 140)}
    off |= {k: (0, 0, -110) for k in p if k.startswith("rib")}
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
    print("machined collisions:", collisions(p, {k: machined(v) for k, v in p.items()}))
    f = field(p)
    print("field cut away:", (f - p["bottom"]).volume, "mm3")
