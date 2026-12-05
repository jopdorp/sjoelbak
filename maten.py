"""Dimensioned drawings to check the sjoelbak by eye: renders/maten_{boven,zijkant,poortjes,vakken}.png. Every line is a
section through the real parts and every value is measured from them, with the official figure in brackets where it
differs. Run: uv run python maten.py (sjoelbak.py runs it too)"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from build123d import GeomType  # noqa: E402

import sjoelbak as s  # noqa: E402
from sjoelbak import X, Y, Z, runs  # noqa: E402

OUT = Path(__file__).parent / "renders"
FS = 17
plt.rcParams.update({"font.size": FS, "font.family": "DejaVu Sans"})


def section(part, axis, at, axes):
    """The faces of part cut by the plane axis = at, as 2D polylines in axes."""
    lo, size = [-100.0] * 3, [s.L + 200] * 3
    lo[axis], size[axis] = at, 0.01
    out = []
    for f in (part & s.panel(*lo, *size)).faces():
        n, c = f.normal_at(), f.center()
        if abs((n.X, n.Y, n.Z)[axis]) > 0.99 and abs((c.X, c.Y, c.Z)[axis] - at) < 1e-3:
            for e in f.edges():
                pts = [e @ (i / 24) for i in range(25)] if e.geom_type != GeomType.LINE else [e @ 0, e @ 1]
                out.append([((v.X, v.Y, v.Z)[axes[0]], (v.X, v.Y, v.Z)[axes[1]]) for v in pts])
    return out


def draw(ax, part, axis, at, axes, colour="black", ls="-", lw=1.8):
    for line in section(part, axis, at, axes):
        ax.plot(*zip(*line), color=colour, ls=ls, lw=lw)


def solid(ax, part, axis, at, axes):
    """The faces of part cut by axis = at, filled white so they hide what lies behind them; their outlines in clip."""
    lo, size = [-100.0] * 3, [s.L + 200] * 3
    lo[axis], size[axis] = at, 0.01
    out = []
    for f in (part & s.panel(*lo, *size)).faces():
        if abs((f.normal_at().X, f.normal_at().Y, f.normal_at().Z)[axis]) > 0.99 and abs((f.center().X, f.center().Y, f.center().Z)[axis] - at) < 1e-3:
            pts = [((v.X, v.Y, v.Z)[axes[0]], (v.X, v.Y, v.Z)[axes[1]]) for v in (f.outer_wire() @ (i / 400) for i in range(401))]
            out += ax.fill(*zip(*pts), facecolor="white", edgecolor="black", lw=1.8, zorder=3)
    return out


def dim(ax, a, b, off, text, side=None):
    """A dimension between points a and b, its line off away from them; vertical when a and b differ in their second
    coordinate only."""
    (x0, y0), (x1, y1) = a, b
    vertical = abs(x1 - x0) < 1e-6
    if vertical:
        x = (x0 if off < 0 else max(x0, x1)) + off
        ends, mid = [(x, y0), (x, y1)], (x, (y0 + y1) / 2)
        ax.plot([x0, x], [y0, y0], [x1, x], [y1, y1], color="#888", lw=0.8)
    else:
        y = (min(y0, y1) if off < 0 else max(y0, y1)) + off
        ends, mid = [(x0, y), (x1, y)], ((x0 + x1) / 2, y)
        ax.plot([x0, x0], [y0, y], [x1, x1], [y1, y], color="#888", lw=0.8)
    ax.annotate("", ends[0], ends[1], arrowprops=dict(arrowstyle="<|-|>", lw=1.2, color="#c0392b", shrinkA=0, shrinkB=0,
                                                       mutation_scale=14))
    side = side or ("left" if vertical else "above")
    if side == "s":  # under a thin wall, clear of its lines
        mid = (mid[0], min(y0, y1) - 3)
    elif vertical:  # written level, so it reads on a phone
        side = {"left": "w", "right": "e"}[side]
    elif side in ("w", "e"):  # past the end, for a dimension too short to write over
        mid = ends[0] if side == "w" else ends[1]
    ha, va, rot = {"w": ("right", "center", 0), "e": ("left", "center", 0), "s": ("left", "top", 0), "left": ("right", "center", 90), "right": ("left", "center", 90), "above": ("center", "bottom", 0),
                   "below": ("center", "top", 0)}[side]
    ax.text(*mid, f" {text} ", ha=ha, va=va, rotation=rot, color="#c0392b", fontsize=FS,
            bbox=dict(fc="white", ec="none", pad=0.5, alpha=0.85))


def write(p: dict | None = None) -> None:
    p = p or s.build()
    official = {r[0]: r for r in s.wedstrijdmaten(p)}
    b = {k: v.bounding_box() for k, v in p.items()}
    sr, sl, pb, eb, af, bt, lid = (b[k] for k in ("side right", "side left", "poortenbalk", "end back", "afzetbalk", "bottom", "lid"))
    tw = [b[f"tussenwand {i}"] for i in (1, 2, 3)]
    field = bt.max.Z

    def lab(v, what=None):
        r = official.get(what)
        return f"{round(v, 1):g}" + (f" (officieel {r[1]:g})" if r and r[4] == "AFWIJKING" else "")

    def top(part, x, y):
        return runs(p[part], Z, (x, y, 0))[-1][1]

    lip = top("side right", 50, 6)
    curve = [e.bounding_box() for e in p["side right"].edges() if e.geom_type == GeomType.BSPLINE]
    s0, s1 = min(c.min.X for c in curve), max(c.max.X for c in curve)
    xp = pb.min.X + s.T / 2
    segs = runs(p["poortenbalk"], Y, (xp, 0, field + 1))
    gaps = [(a[1], c[0]) for a, c in zip(segs, segs[1:])]
    gate_top = runs(p["poortenbalk"], Z, (xp, sum(gaps[0]) / 2, 0))[0][0]
    slot = runs(p["end back"], Z, (eb.max.X - 2, s.W / 2, 0))
    groove = (runs(p["tussenwand 1"], Y, (1800, 0, slot[0][1] + 2))[0][1], runs(p["tussenwand 3"], Y, (1800, 0, slot[0][1] + 2))[-1][0])

    # top view
    fig = plt.figure(figsize=(24, 19))
    whole, back, front = fig.add_subplot(2, 1, 1), fig.add_subplot(2, 2, 3), fig.add_subplot(2, 2, 4)
    levels = {"side right": s.LIP - 1, "side left": s.LIP - 1, "afzetbalk": s.H + 3, "poortenbalk": gate_top + 2, "end back": 30,
              **{f"tussenwand {i}": field + 3 for i in (1, 2, 3)}}
    for ax in (whole, back, front):
        for k, z in levels.items():
            draw(ax, p[k], Z, z, (X, Y))
        draw(ax, p["lid"], Z, lid.center().Z, (X, Y), "#2471a3", "--", 1.2)
        ax.set_aspect("equal")
        ax.axis("off")
    dim(whole, (sr.min.X, sr.min.Y), (sr.max.X, sr.min.Y), -45, f"lengte {lab(sr.size.X)}")
    dim(whole, (sr.max.X, sr.min.Y), (sr.max.X, sl.max.Y), 40, f"{lab(sl.max.Y - sr.min.Y)} buiten", "right")
    dim(whole, (af.min.X, sr.max.Y), (af.min.X, sl.min.Y), -40, f"{lab(sl.min.Y - sr.max.Y)} binnen")
    dim(whole, (0, sl.max.Y), (af.min.X, sl.max.Y), 30, f"{lab(af.min.X)} vanaf ingang")
    dim(whole, (af.min.X, sl.max.Y), (s.L, sl.max.Y), 30, f"{lab(s.L - af.min.X)} tot achterkant")
    dim(whole, (pb.min.X, sr.min.Y), (s.L, sr.min.Y), -100, f"poortenbalk tot achterkant {lab(s.L - pb.min.X)}")
    whole.set_xlim(-120, s.L + 160)
    whole.set_ylim(-170, s.W + 90)
    whole.set_title("Bovenaanzicht (stippel: deksel)", fontsize=FS + 4)
    dim(back, (pb.max.X, tw[1].max.Y), (eb.min.X, tw[1].max.Y), 18, f"vak {lab(eb.min.X - pb.max.X)}")
    dim(back, (pb.min.X, sr.min.Y), (pb.max.X, sr.min.Y), -25, f"poortenbalk {lab(pb.size.X, 'poortenbalk dikte')}", "e")
    dim(back, (eb.min.X, sr.min.Y), (eb.max.X, sr.min.Y), -60, f"achterwand {lab(eb.size.X, 'achterwand dikte')}", "w")
    dim(back, (s.L - 180, sr.min.Y), (s.L - 180, sr.max.Y), 0, f"zijwand {lab(sr.size.Y)}", "s")
    dim(back, (1700, tw[0].min.Y), (1700, tw[0].max.Y), 0, f"tussenwand {lab(tw[0].size.Y)}", "s")
    back.set_xlim(pb.min.X - 60, s.L + 60)
    back.set_ylim(-90, s.W + 20)
    back.set_title("Achterkant: poortenbalk, vakken, achterwand", fontsize=FS + 2)
    dim(front, (af.min.X, sr.min.Y), (af.max.X, sr.min.Y), -30, f"afzetbalk {lab(af.size.X)}")
    dim(front, (s0, sl.max.Y), (s1, sl.max.Y), 30, f"S-bocht {lab(s1 - s0)}")
    dim(front, (40, sr.min.Y), (40, sr.max.Y), 0, f"zijwand {lab(sr.size.Y)}", "s")
    front.set_xlim(-20, af.max.X + 60)
    front.set_ylim(-90, s.W + 90)
    front.set_title("Ingang: S-bocht en afzetbalk", fontsize=FS + 2)
    fig.tight_layout()
    fig.savefig(OUT / "maten_boven.png", dpi=100)
    plt.close(fig)

    # side elevation and a cross-section through the afzetbalk
    fig, (front, back, cross) = plt.subplots(3, 1, figsize=(24, 22), gridspec_kw={"height_ratios": [1, 1, 1.4]})
    y_vak = sum(gaps[1]) / 2
    for ax in (front, back):
        draw(ax, p["side right"], Y, 6, (X, Z), "#999", lw=1.4)
        for k in ("bottom", "afzetbalk", "poortenbalk", "end back", "lid"):
            draw(ax, p[k], Y, y_vak, (X, Z))
        ax.set_aspect("equal")
        ax.axis("off")
    af_low = runs(p["afzetbalk"], Z, (af.center().X, y_vak, 0))[0][0]
    dim(front, (20, field), (20, lip), -15, f"lip {lab(lip - field)} boven veld", "left")
    dim(front, (s0, sr.max.Z), (s1, sr.max.Z), 25, f"S-bocht {lab(s1 - s0)}")
    dim(front, (af.max.X + 30, field), (af.max.X + 30, af_low), 0, f"{lab(af_low - field)} onder afzetbalk", "right")
    dim(front, (af.max.X + 160, 0), (af.max.X + 160, sr.max.Z), 0, f"zijwand {lab(sr.size.Z)}", "right")
    dim(front, (af.max.X + 260, field), (af.max.X + 260, sr.max.Z), 0, f"{lab(sr.max.Z - field)} boven veld", "right")
    front.set_xlim(-160, af.max.X + 360)
    front.set_ylim(-25, 110)
    front.set_title("Zijaanzicht ingang (grijs: zijwand, zwart: doorsnede door vak 2)", fontsize=FS + 1)
    dim(back, (pb.min.X - 25, field), (pb.min.X - 25, pb.max.Z), 0, f"poortenbalk {lab(pb.max.Z - field)} boven veld", "left")
    dim(back, (pb.max.X + 25, sr.max.Z), (pb.max.X + 25, pb.max.Z), 0, f"{lab(pb.max.Z - sr.max.Z)} boven zijwand", "right")
    dim(back, (pb.min.X, pb.max.Z), (pb.max.X, pb.max.Z), 12, lab(pb.size.X, "poortenbalk dikte"))
    dim(back, (eb.min.X, eb.max.Z), (eb.max.X, eb.max.Z), 12, lab(eb.size.X, "achterwand dikte"))
    dim(back, (s.L + 25, 0), (s.L + 25, eb.max.Z), 0, f"achterwand {lab(eb.size.Z)}", "right")
    back.set_xlim(pb.min.X - 180, s.L + 160)
    back.set_ylim(-25, 110)
    back.set_title("Zijaanzicht achterkant, doorsnede door vak 2", fontsize=FS + 1)
    x_cut = af.center().X
    for k in ("side right", "bottom", "afzetbalk"):
        draw(cross, p[k], X, x_cut, (Y, Z))
    rabbet = runs(p["side right"], Y, (x_cut, 0, 3))[0]
    dim(cross, (sr.min.Y, 0), (sr.min.Y, sr.max.Z), -12, f"zijwand {lab(sr.size.Z)}")
    dim(cross, (sr.min.Y, sr.max.Z), (sr.max.Y, sr.max.Z), 30, f"{lab(sr.size.Y)}")
    dim(cross, (rabbet[0], 0), (rabbet[1], 0), -12, f"{lab(rabbet[1] - rabbet[0])} onder sponning", "below")
    dim(cross, (60, 0), (60, field), 0, f"bodem {lab(bt.size.Z, 'bodem dikte')}", "right")
    dim(cross, (110, field), (110, af_low), 0, f"{lab(af_low - field)} vrij", "right")
    dim(cross, (150, af.min.Z), (150, af.max.Z), 0, f"afzetbalk {lab(af.size.Z, 'afzetbalk dikte')}", "right")
    dim(cross, (af.min.Y, sr.max.Z), (af.min.Y, af.min.Z), -25, f"sleuf {lab(sr.max.Z - af_low)}")
    cross.set_xlim(-90, 260)
    cross.set_ylim(-25, 95)
    cross.set_aspect("equal")
    cross.axis("off")
    cross.set_title("Dwarsdoorsnede door de afzetbalk, rechterkant", fontsize=FS + 2)
    fig.tight_layout()
    fig.savefig(OUT / "maten_zijkant.png", dpi=100)
    plt.close(fig)

    # front view of the poortenbalk, as the player sees it
    fig, ax = plt.subplots(figsize=(24, 9))
    draw(ax, p["poortenbalk"], X, pb.min.X + 3, (Y, Z))
    for k in ("bottom", "side right", "side left"):
        for patch in solid(ax, p[k], X, pb.min.X - 1, (Y, Z)):
            for line in section(p["poortenbalk"], X, pb.min.X + 3, (Y, Z)):  # the housed ends, hidden behind the sides
                ax.plot(*zip(*line), color="black", ls="--", lw=1.2, zorder=4, clip_path=patch)
    digits = [line for line in section(p["poortenbalk"], X, pb.min.X + 0.3, (Y, Z))
              if all(gate_top + 1 < z < pb.max.Z - 1 and gaps[0][0] < y < gaps[-1][1] for y, z in line)]
    d0, d1 = min(z for line in digits for _, z in line), max(z for line in digits for _, z in line)
    for line in digits:
        ax.plot(*zip(*line), color="#2471a3", lw=1.4)
    for i, (g0, g1) in enumerate(gaps):
        dim(ax, (g0, field), (g1, field), -field - 14, lab(g1 - g0), "below")
    for (_, a), (c, _) in zip(gaps, gaps[1:]):
        dim(ax, (a, gate_top), (c, gate_top), 8, lab(c - a))
    dim(ax, (sr.max.Y, field), (gaps[0][0], field), -field - 40, f"{lab(gaps[0][0] - sr.max.Y)} vanaf zijwand", "below")
    dim(ax, (gaps[-1][1], field), (sl.min.Y, field), -field - 40, f"{lab(sl.min.Y - gaps[-1][1])} vanaf zijwand", "below")
    dim(ax, (sr.min.Y, 0), (sr.max.Y, 0), -66, f"zijwand {lab(sr.size.Y)}", "below")
    dim(ax, (sl.min.Y, 0), (sl.max.Y, 0), -66, f"zijwand {lab(sl.size.Y)}", "below")
    dim(ax, (sr.min.Y, 0), (sl.max.Y, 0), -92, f"buiten {lab(sl.max.Y - sr.min.Y)}", "below")
    dim(ax, (sr.max.Y, pb.max.Z), (sl.min.Y, pb.max.Z), 25, f"binnen {lab(sl.min.Y - sr.max.Y)}")
    dim(ax, (gaps[0][1] - 8, field), (gaps[0][1] - 8, gate_top), 0, lab(gate_top - field), "right")
    dim(ax, (sl.max.Y + 15, field), (sl.max.Y + 15, pb.max.Z), 0, f"{lab(pb.size.Z)} boven veld", "left")
    stroke = p["poortenbalk"].engrave[0] @ 0
    depth = runs(p["poortenbalk"], X, (0, stroke.Y, stroke.Z))[0][0] - pb.min.X
    dim(ax, (sr.min.Y - 15, d0), (sr.min.Y - 15, d1), 0, f"cijfers {lab(d1 - d0)}, {lab(depth)} diep", "right")
    radius = max(e.radius for e in p["poortenbalk"].edges() if e.geom_type == GeomType.CIRCLE and e.bounding_box().max.Z > pb.max.Z - 1e-3)
    ax.text(pb.min.Y + 4, pb.max.Z + 4, f"R{radius:g}", color="#c0392b", fontsize=FS, ha="right")
    ax.set_aspect("equal")
    ax.invert_xaxis()
    ax.axis("off")
    ax.set_xlim(s.W + 110, -110)
    ax.set_ylim(-125, pb.max.Z + 40)
    ax.set_title("Poortenbalk van voren, zoals de speler hem ziet", fontsize=FS + 4)
    fig.tight_layout()
    fig.savefig(OUT / "maten_poortjes.png", dpi=100)
    plt.close(fig)

    # the vakken from the back, the back wall's slot, the lid in plan
    discs, per_vak, free = s.storage(p)
    fig = plt.figure(figsize=(24, 19))
    grid = fig.add_gridspec(2, 2, height_ratios=[1.3, 1])
    cut, wall, plan = fig.add_subplot(grid[0, :]), fig.add_subplot(grid[1, 0]), fig.add_subplot(grid[1, 1])
    x_cut = 1800
    for k in ("side right", "side left", "bottom", "tussenwand 1", "tussenwand 2", "tussenwand 3", "lid"):
        draw(cut, p[k], X, x_cut, (Y, Z))
    for d in discs.values():
        draw(cut, d, X, x_cut, (Y, Z), "#2471a3", lw=1.2)
    h = {i: top(f"tussenwand {i}", x_cut, tw[i - 1].center().Y) for i in (1, 2, 3)}
    rear, fore = top("tussenwand 1", eb.min.X - 1, tw[0].center().Y), top("tussenwand 1", pb.max.X + 1, tw[0].center().Y)
    dim(cut, (tw[2].min.Y, h[3]), (tw[2].max.Y, h[3]), 6, lab(tw[2].size.Y), "e")
    dim(cut, (groove[0], lid.max.Z), (groove[1], lid.max.Z), 20, f"groeven {lab(groove[1] - groove[0])} uit elkaar")
    dim(cut, (tw[2].min.Y, lid.min.Z + 2), (groove[1], lid.min.Z + 2), 0, f"groef {lab(groove[1] - tw[2].min.Y)}", "e")
    cut.text(s.W / 2, -12, f"Buitenste tussenwanden {lab(rear - field)} boven het veld bij de achterwand, {lab(fore - field)} bij de "
             f"poortenbalk. Middelste {lab(h[2] - field)}.", ha="center", va="top", fontsize=FS)
    dim(cut, (tw[2].max.Y + 15, field), (tw[2].max.Y + 15, field + s.LAYERS * s.SCHIJF_T), 0,
        f"{s.LAYERS} x {s.SCHIJF_T:g} schijven, {lab(free)} vrij", "right")
    cut.set_xlim(-20, s.W + 190)
    cut.set_ylim(-25, sr.max.Z + 30)
    cut.set_aspect("equal")
    cut.axis("off")
    cut.set_title(f"Doorsnede door de vakken van achteren, x = {x_cut}: {len(discs)} schijven, {per_vak[0]} per vak per laag",
                  fontsize=FS + 3)
    draw(wall, p["end back"], X, eb.max.X - 2, (Y, Z))
    for k in ("side right", "side left"):  # their housings run out at the back, so the wall's ends show
        draw(wall, p[k], X, eb.max.X - 2, (Y, Z))
    draw(wall, p["bottom"], X, eb.center().X, (Y, Z), ls="--", lw=1.2)
    sy = runs(p["end back"], Y, (eb.max.X - 2, 0, slot[0][1] + 2))
    dim(wall, (sy[0][1], slot[0][1]), (sy[0][1], slot[1][0]), -10, f"sleuf {lab(slot[1][0] - slot[0][1])}")
    dim(wall, (sy[1][0] + 10, field), (sy[1][0] + 10, slot[0][1]), 0, f"{lab(slot[0][1] - field)} boven veld", "right")
    dim(wall, (sy[1][0] + 10, slot[1][0]), (sy[1][0] + 10, eb.max.Z), 0, f"{lab(eb.max.Z - slot[1][0])} hout", "right")
    dim(wall, (sy[0][1], slot[1][0]), (sy[1][0], slot[1][0]), 25, f"{lab(sy[1][0] - sy[0][1])} breed")
    wall.set_xlim(-20, s.W + 130)
    wall.set_ylim(-20, eb.max.Z + 50)
    wall.set_aspect("equal")
    wall.axis("off")
    wall.set_title("Achterwand van achteren: sleuf voor het deksel", fontsize=FS + 2)
    draw(plan, p["lid"], Z, lid.center().Z, (X, Y))
    hole = runs(p["lid"], X, (0, lid.center().Y, lid.center().Z))
    dim(plan, (lid.min.X, lid.min.Y), (lid.max.X, lid.min.Y), -20, f"deksel {lab(lid.size.X)}", "below")
    dim(plan, (lid.min.X, lid.min.Y), (lid.min.X, lid.max.Y), -20, lab(lid.size.Y))
    dim(plan, (hole[0][1], lid.max.Y), (hole[1][0], lid.max.Y), 20, f"gat {lab(hole[1][0] - hole[0][1])}")
    dim(plan, ((hole[0][1] + hole[1][0]) / 2, lid.center().Y), (lid.max.X, lid.center().Y), -30,
        f"{lab(lid.max.X - (hole[0][1] + hole[1][0]) / 2)} van achter", "below")
    plan.set_xlim(lid.min.X - 70, lid.max.X + 70)
    plan.set_ylim(lid.min.Y - 70, lid.max.Y + 70)
    plan.set_aspect("equal")
    plan.axis("off")
    plan.set_title(f"Deksel van boven, {s.LID_T:g} mm", fontsize=FS + 2)
    fig.tight_layout()
    fig.savefig(OUT / "maten_vakken.png", dpi=100)
    plt.close(fig)


if __name__ == "__main__":
    write()
