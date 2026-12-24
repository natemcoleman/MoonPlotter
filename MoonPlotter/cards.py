"""Several cards on the bed at once (no Qt - unit-testable): the same artwork repeated on a grid of precut
cards, plus a 3D-printable jig that holds the cards on that grid and a G-code sheet for placing the jig.

Coordinates are plot mm: (0, 0) is the bottom-left corner of the first card, which is the plot origin. The
grid only depends on the numbers passed in, so a bigger bed needs nothing here but its BED_MM in config.py.
"""
import numpy as np

import exporter
from config import CUTTER_CORNER_LOOP_MM, TRAVEL_FEED

DEFAULT_GAP_MM = 3.0            # between cards: the jig's divider sits in it
DEFAULT_MARGIN_MM = 3.0         # nothing is drawn this close to a card's edge, so the pen stays off the jig
MAX_PER_SIDE = 12

# Jig. It is thinner than the pen-up height on purpose: the pen passes over the dividers between cards.
JIG_HEIGHT_MM = 0.8
JIG_WALL_MM = 10.0              # width of the left and front rails (they lie outside the plot origin)
JIG_CLEARANCE_MM = 0.6          # play between a card and the divider beyond it, for cards cut slightly large
JIG_MIN_GAP_MM = 2.0            # smallest gap that leaves a printable divider
JIG_COVER = 0.5                 # the rails run this far along the last card, so it lifts out easily
JIG_RELIEF_MM = 1.2             # notch in each inside corner: a rounded printed corner would push the card out


# ---------------------------------------------------------------- layout
def offsets(cols, rows, w, h, gap):
    """Bottom-left corner of every card, in plotting order: row by row from the front, alternate rows
    right to left, so the pen never crosses the whole bed between two cards."""
    out = []
    for r in range(int(rows)):
        cs = range(int(cols)) if r % 2 == 0 else reversed(range(int(cols)))
        out += [(c * (w + gap), r * (h + gap)) for c in cs]
    return out


def footprint(cols, rows, w, h, gap):
    """(width, height) of the whole grid of cards, mm."""
    return cols * w + (cols - 1) * gap, rows * h + (rows - 1) * gap


def fits(cols, rows, w, h, gap, margin, area=None):
    """True if every pen move stays in reach. The outer card edges may lie up to `margin` past the reach,
    because nothing is drawn there."""
    ax, ay = area or exporter.max_plot_area()
    fw, fh = footprint(cols, rows, w, h, gap)
    return fw - margin <= ax + 1e-6 and fh - margin <= ay + 1e-6


def best_grid(w, h, gap, margin, area=None):
    """(cols, rows) of the largest grid that fits, or (0, 0) if not even one card does."""
    def most(size, reach):
        return max(0, min(MAX_PER_SIDE, int(np.floor((reach + margin + gap + 1e-6) / (size + gap)))))
    ax, ay = area or exporter.max_plot_area()
    cols, rows = most(w, ax), most(h, ay)
    return (cols, rows) if cols and rows else (0, 0)


def min_cut_gap():
    """Smallest gap for cutting the cards out: the knife's corner loops must not reach the next card."""
    return 2.0 * CUTTER_CORNER_LOOP_MM


# ---------------------------------------------------------------- G-code
def turn_body(lines, h):
    """The same moves for a card laid a quarter turn anticlockwise: (x, y) -> (h - y, x), where h is the height
    of the unturned card. vpype and the cut-out always write X and Y together; a lone one is an error."""
    out = []
    for line in lines:
        code = line.split(';')[0].split()
        xy = {p[0]: float(p[1:]) for p in code[1:] if p[0] in 'XY'}
        if not code or code[0] not in ('G0', 'G00', 'G1', 'G01') or not xy:
            out.append(line)
            continue
        if len(xy) != 2:
            raise ValueError(f"Can't turn a move without both X and Y: {line}")
        rest = [p for p in code[1:] if p[0] not in 'XY']
        out.append(" ".join([code[0], f"X{h - xy['Y']:.4f}", f"Y{xy['X']:.4f}"] + rest))
    return out


def shift_body(lines, dx, dy):
    """The same moves with every X and Y shifted. Z, feeds, dwells and comments are left alone."""
    out = []
    for line in lines:
        code = line.split(';')[0].split()
        if not code or code[0] not in ('G0', 'G00', 'G1', 'G01') or not any(p[0] in 'XY' for p in code[1:]):
            out.append(line)
            continue
        words = [f"{p[0]}{float(p[1:]) + (dx if p[0] == 'X' else dy):.4f}" if p[0] in 'XY' else p for p in code]
        out.append(" ".join(words))
    return out


def repeat_body(body, offs):
    """One pen's G-code body drawn on every card. Each copy starts with its own pen lift (see
    exporter.wrap_vpype_body), so the pen is up while it moves to the next card."""
    out = []
    for i, (dx, dy) in enumerate(offs, start=1):
        out.append(f"; --- CARD {i} OF {len(offs)} ---")
        out += shift_body(body, dx, dy)
    return out


def alignment_gcode(offs, w, h, feed, lift_mm=None):
    """Draws an L along the left and front edge of every card position. Plot it on a sheet taped to the bed,
    then lay the jig's inside edges on the lines."""
    moves = []
    lx, ly = min(30.0, w / 2.0), min(30.0, h / 2.0)
    for x, y in offs:
        moves += [f"G0 X{x + lx:.4f} Y{y:.4f}", f"G1 X{x:.4f} Y{y:.4f}", f"G1 X{x:.4f} Y{y + ly:.4f}"]
    return (exporter.header("CARD JIG ALIGNMENT", lift_mm=lift_mm)
            + exporter.wrap_vpype_body(moves, feed, TRAVEL_FEED, lift_mm=lift_mm)
            + exporter.footer("Lay the jig on lines"))


# ---------------------------------------------------------------- jig
def jig_rects(cols, rows, w, h, gap):
    """(solid, empty) rectangles (x0, y0, x1, y1) of the jig's outline: a rail or divider along the left and
    front edge of every card, open at the right and back. `empty` are the corner notches."""
    if (cols > 1 or rows > 1) and gap < JIG_MIN_GAP_MM - 1e-9:
        raise ValueError(f"The jig needs a gap of at least {JIG_MIN_GAP_MM:g} mm between cards.")
    right = (cols - 1) * (w + gap) + JIG_COVER * w
    top = (rows - 1) * (h + gap) + JIG_COVER * h
    rib = gap - JIG_CLEARANCE_MM
    solid, empty = [], []
    for c in range(cols):
        x = c * (w + gap)
        solid.append((x - (JIG_WALL_MM if c == 0 else rib), -JIG_WALL_MM, x, top))
    for r in range(rows):
        y = r * (h + gap)
        solid.append((-JIG_WALL_MM, y - (JIG_WALL_MM if r == 0 else rib), right, y))
    n = JIG_RELIEF_MM
    for c in range(cols):
        for r in range(rows):
            x, y = c * (w + gap), r * (h + gap)
            # into the thick rail where there is one, so a divider never loses its joint
            empty.append((x - n, y, x, y + n) if c == 0 else (x, y - n, x + n, y))
    return solid, empty


def jig_size(cols, rows, w, h, gap):
    """(width, depth, height) of the jig, mm."""
    solid, _ = jig_rects(cols, rows, w, h, gap)
    a = np.array(solid)
    return float(a[:, 2].max() - a[:, 0].min()), float(a[:, 3].max() - a[:, 1].min()), JIG_HEIGHT_MM


def jig_triangles(cols, rows, w, h, gap):
    """(n, 3, 3) triangles of the jig as one closed solid, its front-left corner at (0, 0, 0)."""
    solid, empty = jig_rects(cols, rows, w, h, gap)
    rects = np.array(solid + empty)
    xs = np.unique(np.round(rects[:, [0, 2]], 6))
    ys = np.unique(np.round(rects[:, [1, 3]], 6))
    xm, ym = (xs[:-1] + xs[1:]) / 2.0, (ys[:-1] + ys[1:]) / 2.0

    def covered(rs):
        m = np.zeros((len(xm), len(ym)), bool)
        for x0, y0, x1, y1 in rs:
            m |= ((xm > x0) & (xm < x1))[:, None] & ((ym > y0) & (ym < y1))[None, :]
        return m
    # one shared grid of cells: neighbouring faces meet corner to corner, so the mesh has no cracks
    cells = np.pad(covered(solid) & ~covered(empty), 1)
    X, Y, H = xs - xs[0], ys - ys[0], JIG_HEIGHT_MM
    tris = []

    def quad(a, b, c, d):                      # corners anticlockwise seen from outside
        tris.extend([(a, b, c), (a, c, d)])
    for i in range(len(xm)):
        for j in range(len(ym)):
            if not cells[i + 1, j + 1]:
                continue
            x0, x1, y0, y1 = X[i], X[i + 1], Y[j], Y[j + 1]
            quad((x0, y0, H), (x1, y0, H), (x1, y1, H), (x0, y1, H))
            quad((x0, y0, 0), (x0, y1, 0), (x1, y1, 0), (x1, y0, 0))
            if not cells[i, j + 1]:
                quad((x0, y0, 0), (x0, y0, H), (x0, y1, H), (x0, y1, 0))
            if not cells[i + 2, j + 1]:
                quad((x1, y0, 0), (x1, y1, 0), (x1, y1, H), (x1, y0, H))
            if not cells[i + 1, j]:
                quad((x0, y0, 0), (x1, y0, 0), (x1, y0, H), (x0, y0, H))
            if not cells[i + 1, j + 2]:
                quad((x0, y1, 0), (x0, y1, H), (x1, y1, H), (x1, y1, 0))
    return np.array(tris, dtype=float)


def jig_stl(cols, rows, w, h, gap):
    """The jig as a binary STL (bytes), in mm."""
    t = jig_triangles(cols, rows, w, h, gap)
    nrm = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
    rec = np.zeros(len(t), dtype=[('v', '<f4', (12,)), ('a', '<u2')])
    rec['v'] = np.hstack([nrm, t.reshape(-1, 9)])
    head = f"MoonPlotter card jig {cols}x{rows}, cards {w:g} x {h:g} mm".encode()[:80].ljust(80, b' ')
    return head + np.uint32(len(t)).tobytes() + rec.tobytes()
