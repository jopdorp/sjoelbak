"""Sjoelbak from one 620 x 2500 sheet of 12 mm birch plywood (CP/CP), to the ANS Spelreglement 2026.09 figures 1 and 2
(https://sjoelsport.nl/wp-content/uploads/2026/09/Spelreglement-ANS-versie-2026.09.pdf).

x runs from the player's end to the back wall, y across from the player's right, z up from the floor. Box joints at
the four corners; bottom, ribs, afzetbalk and poortenbalk tab through the sides and end walls, the tussenwanden through
the poortenbalk and back wall. Joint corners get T-bones (joints.slot); where a tab leaves the bottom the relief goes
into the tab, so the playing field is never cut.
Run: uv run python sjoelbak.py  -> out/sjoelbak.step, out/stl/, out/explode.json, out/dxf/, verification
"""
import json
from pathlib import Path

from build123d import Align, Box, Compound, Cylinder, Part, Plane, Pos, Rot, Text, export_step, export_stl, extrude, offset, Kind

T = 12.0  # birch ply, every part
L, W = 2000.0, 410.0  # outside, ANS fig. 1 and 2
RIB_H = 18.0
FIELD_Z = RIB_H + T  # top of the playing field above the floor
H = 86.0  # sides and end walls, the most two 2000 mm sides beside the 410 bottom leave on a 620 sheet
GATE_W, GATE_H, POST, END_POST = 60.0, 17.0, 34.0, 22.0  # ANS fig. 2
BAR_X = L - 390  # front face of the poortenbalk, ANS fig. 1
AFZET_X, AFZET_CLEAR = L - 1570, 25.0  # front face of the afzetbalk, ANS fig. 1; clearance under it assumed
RIBS = 5
SCORES = (2, 3, 4, 1)  # left to right as the player sees them, ANS 2.3
DIGIT, DIGIT_DEPTH = 34.0, 2.0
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
    """Cuts the box lo..hi through p, grown by grow across p's face, with a T-bone at each inside corner that reaches
    past the box along `along` (keukenkast joints.pocket, without its cover test: bones may show outside here)."""
    a = thin(p)
    v = 3 - a - along
    bb = p.bounding_box()
    pmin, pmax = tuple(bb.min), tuple(bb.max)
    lo, hi = list(lo), list(hi)
    for i in (along, v):
        lo[i], hi[i] = lo[i] - grow, hi[i] + grow
    lo[a], hi[a] = pmin[a] - 1, pmax[a] + 1
    cut, r = _box([l - (l <= m + 1e-6) for l, m in zip(lo, pmin)], [h + (h >= m - 1e-6) for h, m in zip(hi, pmax)]), DOGBONE_D / 2
    for cu in (lo[along], hi[along]):
        for cv, sv in ((lo[v], 1), (hi[v], -1)):
            if pmin[along] + 1e-6 < cu < pmax[along] - 1e-6 and pmin[v] + 1e-6 < cv < pmax[v] - 1e-6:
                c = [0.0] * 3
                c[along], c[v], c[a] = cu, cv + sv * r, pmin[a] - 1
                cut += Pos(*c) * (Rot(0, 90, 0), Rot(-90, 0, 0), Rot())[a] * Cylinder(r, pmax[a] - pmin[a] + 2, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return p - cut


def tabs(parts: dict, tab: str, mate: str, k: int, spans: list[tuple[float, float]]) -> None:
    """Tabs of `tab` along axis k over spans, through `mate`. The rest of their overlap is cut from `tab`, its bones
    reaching into the tabs along the joint, so nothing is taken from the tab part's body; the slots in `mate` are grown
    by the clearance and boned along their longer side."""
    lo, hi = _overlap(parts[tab], parts[mate])
    m = thin(parts[mate])
    along = 3 - thin(parts[tab]) - m
    edges = [lo[k], *(e for s in spans for e in s), hi[k]]
    for g0, g1 in zip(edges[::2], edges[1::2]):
        if g1 - g0 > 1e-6:
            parts[tab] = slot(parts[tab], *_span(lo, hi, k, g0, g1), along)
    for s0, s1 in spans:
        slo, shi = _span(lo, hi, k, s0, s1)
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


def build() -> dict[str, Part]:
    span = L - 2 * T
    rib_x = [T + span * (i + 1) / (RIBS + 1) for i in range(RIBS)]
    walls = [(g1 + g2) / 2 for (_, g1), (g2, _) in zip(gates(), gates()[1:])]  # tussenwanden on the post centres
    p = {"side right": panel(0, 0, 0, L, T, H), "side left": panel(0, W - T, 0, L, T, H),
         "end front": panel(0, 0, 0, T, W, H), "end back": panel(L - T, 0, 0, T, W, H),
         "bottom": panel(0, 0, RIB_H, L, W, T),
         **{f"rib {i + 1}": panel(x - T / 2, 0, 0, T, W, RIB_H) for i, x in enumerate(rib_x)},
         "afzetbalk": panel(AFZET_X, 0, FIELD_Z + AFZET_CLEAR, T, W, H - FIELD_Z - AFZET_CLEAR),
         "poortenbalk": panel(BAR_X, 0, FIELD_Z, T, W, H - FIELD_Z),
         **{f"tussenwand {i + 1}": panel(BAR_X, y - T / 2, FIELD_Z, L - BAR_X, T, H - FIELD_Z) for i, y in enumerate(walls)}}
    for side in ("side right", "side left"):
        for end in ("end front", "end back"):
            box_joint(p, side, end)
        mids = [T + span * (i + 0.5) / (RIBS + 1) for i in range(RIBS + 1)]  # between the ribs, so slots don't stack
        tabs(p, "bottom", side, X, [(c - 40, c + 40) for c in mids])
        for i in range(RIBS):
            tabs(p, f"rib {i + 1}", side, Z, [(4, RIB_H)])
        tabs(p, "afzetbalk", side, Z, [(FIELD_Z + AFZET_CLEAR + 6, H - 6)])
        tabs(p, "poortenbalk", side, Z, [(FIELD_Z + 20, H - 12)])
    for end in ("end front", "end back"):
        tabs(p, "bottom", end, Y, [(W / 4 - 50, W / 4 + 50), (3 * W / 4 - 50, 3 * W / 4 + 50)])
    for i in range(len(walls)):
        for host in ("poortenbalk", "end back"):
            tabs(p, f"tussenwand {i + 1}", host, Z, [(FIELD_Z + 6, H - 6)])
    for y0, y1 in gates():
        p["poortenbalk"] -= panel(BAR_X - 1, y0, FIELD_Z - 1, T + 2, y1 - y0, GATE_H + 1)
    face = Plane(origin=(BAR_X, 0, 0), x_dir=(0, -1, 0), z_dir=(-1, 0, 0))  # the front, as the player reads it
    for (y0, y1), score in zip(reversed(gates()), SCORES):
        z = (FIELD_Z + GATE_H + H) / 2
        digit = Pos(BAR_X, (y0 + y1) / 2, z) * (Plane(origin=(0, 0, 0), x_dir=face.x_dir, z_dir=face.z_dir) *
                                                Text(str(score), DIGIT, font_path=FONT, align=(Align.CENTER, Align.CENTER)))
        p["poortenbalk"] -= extrude(digit, amount=-DIGIT_DEPTH)
    for k, part in p.items():
        part.label = k
    return p


def field(p: dict) -> Part:
    """The playing field: the bottom between the inner faces of the sides and end walls, full thickness."""
    return panel(T, T, RIB_H, L - 2 * T, W - 2 * T, T)


def machined(part: Part) -> Part:
    """What a 6 mm bit leaves of a through-cut part: its mid-thickness section closed by the bit radius, extruded back."""
    a, bb = thin(part), part.bounding_box()
    lo, hi = list(bb.min), list(bb.max)
    lo[a] = hi[a] = (lo[a] + hi[a]) / 2
    lo[a], hi[a] = lo[a] - 0.01, hi[a] + 0.01
    sec = (part & _box(lo, hi)).faces().filter_by(lambda f: abs(tuple(f.normal_at())[a]) > 0.99)
    sec = [f for f in sec if abs(tuple(f.center())[a] - lo[a]) < 1e-3]
    closed = [offset(offset(f, BIT_R, kind=Kind.ARC), -BIT_R, kind=Kind.ARC) for f in sec]
    n = [0, 0, 0]
    n[a] = 1
    t = tuple(bb.size)[a]
    return Compound([Pos(*[c * (tuple(bb.min)[a] - lo[a]) for c in n]) * extrude(f, amount=t, dir=tuple(n)) for f in closed])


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
    off = {"side right": (0, -160, 0), "side left": (0, 160, 0), "end front": (-160, 0, 0), "end back": (160, 0, 0),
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
    print("field uncut:", round((p["bottom"] & f).volume, 3), "of", round(f.volume, 3))
