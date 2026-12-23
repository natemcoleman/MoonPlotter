"""Spanish tile designs for Tiles mode: Alhambra geometry, Gaudi broken-tile mosaic, stained glass. No Qt.

Four patterns, drawn in paper mm (like City mode):
- 'star':   woven bands round eight-pointed stars (polygons-in-contact on octagons and squares);
- 'birds':  the Nasrid 'pajarita' swirl - triangles whose half sides are 60 degree arcs;
- 'mosaic': a flower of broken tile pieces (trencadis);
- 'glass':  a round stained-glass window, cool colours on the left to warm on the right.
They are original designs in these styles, not copies of particular walls or windows.

Every coloured shape has a role ('petals', 'lead'...) and every role has a pen. Solid fill draws the
outline half a pen width inside the shape, then hatches the inside with lines that overlap each other and
the outline, then dabs whatever would still show paper if the pen wrote thinner than its nominal width.
"""
import math
from collections import defaultdict

import numpy as np
from shapely import STRtree, affinity, set_precision
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import polygonize, unary_union
from shapely.prepared import prep

MARGIN_MM = 4.0                   # paper kept clear around the design
FILLS = [('solid', "Solid"), ('light', "Light hatching (less ink)"), ('none', "Outlines only")]

# Fill geometry, in pen widths. END_W + SOLID_W must not exceed 1, or a sliver of paper can show between
# the outline and the outermost hatch line.
SOLID_W = 0.786                   # solid hatch spacing (0.55 mm for a 0.7 mm pen)
END_W = 0.214                     # hatch runs to this far from the outline's centre line
LIGHT_W = 2.5                     # light hatch spacing
THIN_PEN = 6.0 / 7.0              # solid fill stays closed down to this share of the pen's width
DAB_MM = 0.05                     # length of a single touch-up dot
MIN_GAP_MM2 = 0.004               # smaller gaps than this are not worth a touch-up

# pattern -> label, size setting (label, min, max, default mm), has a random layout, roles (key, label, pen)
PATTERNS = {
    'star': {'label': "Alhambra star", 'size': ("Star spacing", 20.0, 80.0, 35.5), 'random': False, 'roles': [
        ('centre', "Star centres", 'pen_1'), ('points', "Star points", 'orange_07'),
        ('tile_a', "Large tiles 1", 'green_07'), ('tile_b', "Large tiles 2", 'blue_07'),
        ('small', "Small stars", 'blue_07'), ('line', "Band outlines", 'base')]},
    'birds': {'label': "Alhambra birds", 'size': ("Bird size", 15.0, 80.0, 28.4), 'random': False, 'roles': [
        ('bird_1', "Birds 1", 'blue_07'), ('bird_2', "Birds 2", 'green_07'), ('bird_3', "Birds 3", 'orange_07'),
        ('bird_4', "Birds 4", 'pen_1'), ('line', "Border", 'base')]},
    'mosaic': {'label': "Gaud\u00ed mosaic", 'size': ("Piece size", 4.0, 15.0, 5.4), 'random': True, 'roles': [
        ('petals', "Petals", 'orange_07'), ('flecks', "Centre & petal flecks", 'red_07'),
        ('edges', "Petal edges", 'yellow_07'), ('field_1', "Around the flower 1", 'blue_07'),
        ('field_2', "Around the flower 2", 'cyan_07'), ('field_3', "Around the flower 3", 'purple_07'),
        ('ground', "Background", 'green_07'), ('line', "White pieces & border", 'base')]},
    'glass': {'label': "Stained glass", 'size': ("Pane size", 5.0, 20.0, 7.8), 'random': True, 'roles': [
        ('glass_1', "Glass 1 (left, cool)", 'blue_07'), ('glass_2', "Glass 2", 'cyan_07'),
        ('glass_3', "Glass 3", 'green_07'), ('glass_4', "Glass 4", 'yellow_07'),
        ('glass_5', "Glass 5", 'orange_07'), ('glass_6', "Glass 6 (right, warm)", 'red_07'),
        ('hearts', "Medallion centres", 'purple_07'), ('line', "Lead lines", 'pen_1')]},
}


def layer_labels(pattern):
    return {f'tile:{key}': label for key, label, _ in PATTERNS[pattern]['roles']}


def default_pens(pattern):
    return {key: pen for key, _, pen in PATTERNS[pattern]['roles']}


# --- geometry helpers ---
def _polys(g):
    if g.is_empty:
        return []
    if g.geom_type == 'Polygon':
        return [g]
    return [q for h in getattr(g, 'geoms', []) for q in _polys(h)]


def _lines(g):
    if g.is_empty:
        return []
    if g.geom_type in ('LineString', 'LinearRing'):
        return [np.asarray(g.coords)]
    return [q for h in getattr(g, 'geoms', []) for q in _lines(h)]


def _unit(deg_or_rad):
    return np.array([math.cos(deg_or_rad), math.sin(deg_or_rad)])


def _length(l):
    return float(np.hypot(*np.diff(l, axis=0).T).sum())


def ink(lines, width):
    """The area a pen of this width covers."""
    return unary_union([LineString(l).buffer(width / 2.0, 8) for l in lines])


# --- filling ---
def _hatch(region, angle, spacing):
    """Hatch lines at most `spacing` apart over the whole region, joined into zigzags wherever the link from one
    line to the next stays inside it."""
    c = region.centroid
    r = affinity.rotate(region, -angle, origin=c)
    x0, y0, x1, y1 = r.bounds
    inside = prep(r.buffer(0.08))
    n = max(1, int(math.ceil((y1 - y0) / spacing - 1e-9)))
    chains, live = [], []
    for k in range(n + 1):
        y = y0 + 1e-3 + (y1 - y0 - 2e-3) * k / n
        nxt = []
        for l in _lines(r.intersection(LineString([(x0 - 1, y), (x1 + 1, y)]))):
            l = l[np.argsort(l[:, 0])]
            for ch in live:
                e = ch[-1]
                m = l if abs(l[0, 0] - e[0]) < abs(l[-1, 0] - e[0]) else l[::-1]
                if np.hypot(*(m[0] - e)) < 4 * spacing and inside.contains(LineString([e, m[0]])):
                    ch += [m[0], m[-1]]
                    live = [z for z in live if z is not ch]
                    nxt.append(ch)
                    break
            else:
                ch = [l[0], l[-1]]
                chains.append(ch)
                nxt.append(ch)
        live = nxt
    t = math.radians(angle)
    rot = np.array([[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]])
    o = np.array([c.x, c.y])
    return [(np.array(ch) - o) @ rot.T + o for ch in chains if _length(np.array(ch)) > 0.05]


def _touch_up(p, lines, width):
    """Short strokes over the gaps that a pen writing at THIN_PEN of its width would leave. Their centre line
    stays inside p, so no ink goes over the shape's edge."""
    out = []
    want = p.buffer(width * THIN_PEN / 2.0 - 0.02)
    for h in _polys(want.difference(ink(lines, width * THIN_PEN))):
        if h.area < MIN_GAP_MM2:
            continue
        b = np.asarray(h.minimum_rotated_rectangle.exterior.coords)
        e = np.hypot(*np.diff(b[:3], axis=0).T)
        ends = (b[0] + b[1], b[2] + b[3]) if e[0] < e[1] else (b[1] + b[2], b[3] + b[0])
        pts = []
        for q in ends:
            q = Point(q / 2.0)
            if not p.covers(q):
                q = p.exterior.interpolate(p.exterior.project(q))
            pts.append(np.array([q.x, q.y]))
        if np.hypot(*(pts[1] - pts[0])) < DAB_MM:
            pts[1] = pts[0] + [DAB_MM, 0.0]
        out.append(np.array(pts))
    return out


def reachable(shape, width):
    """Where the centre of a pen of this width can go without its ink leaving the shape."""
    return [p for p in _polys(shape.buffer(-width / 2.0, join_style=2)) if p.area >= 0.01]


def fill_shape(shape, width, angle=45.0, style='solid'):
    """Strokes that draw a shape with a pen of this width: outline and, unless style is 'none', its fill."""
    out = []
    for p in reachable(shape, width):
        mine = [np.asarray(r.coords) for r in (p.exterior, *p.interiors)]
        if style != 'none':
            spacing = width * (SOLID_W if style == 'solid' else LIGHT_W)
            inset = width * (END_W if style == 'solid' else 1.0)
            for q in _polys(p.buffer(-inset, join_style=2)):
                mine += _hatch(q, angle, spacing)
            if style == 'solid':
                mine += _touch_up(p, mine, width)
        out += mine
    return out


class _Canvas:
    """Collects strokes per role. Repeated tiles are filled once and then copied."""

    def __init__(self, opts):
        self.style = opts['fill']
        self.widths = opts['widths']
        self.strokes = defaultdict(list)
        self.shapes = []                          # (role, polygon) for the overview picture
        self._cache = {}

    def line(self, pts, role='line'):
        if len(pts) >= 2:
            self.strokes[role].append(np.asarray(pts, float))

    def fill(self, role, shape, angle=45.0):
        for p in _polys(shape):
            o = np.array(p.bounds[:2])
            rel = affinity.translate(p, -o[0], -o[1])
            key = (role, round(angle, 3), tuple(np.round(np.asarray(rel.exterior.coords), 3).ravel().tolist()),
                   len(p.interiors))
            if key not in self._cache:
                self._cache[key] = fill_shape(rel, self.widths[role], angle, self.style)
            if self._cache[key]:                  # (a sliver too narrow for the pen draws nothing)
                self.shapes.append((role, p))
                self.strokes[role] += [l + o for l in self._cache[key]]


# --- Alhambra star ---
def _star_net(nx, ny, pitch):
    """Centre lines of the bands: in every octagon each edge midpoint is joined to the third one round, and
    the bands carry on into the small squares between the octagons, where they meet in a four-pointed star."""
    segs = []
    ap = pitch / 2.0
    half = pitch * math.sqrt(2) / 2.0 - ap                       # half the width of the small square
    t = math.radians(22.5)
    reach = half / (math.cos(t) + math.sin(t))
    for i in range(-1, nx + 1):
        for j in range(-1, ny + 1):
            c = np.array([(i + 0.5) * pitch, (j + 0.5) * pitch])
            mid = [c + ap * _unit(k * math.pi / 4) for k in range(8)]
            segs += [(mid[k], mid[(k + 3) % 8]) for k in range(8)]
            q = c + ap
            for k in range(4):
                b = math.pi / 4 + k * math.pi / 2
                m = q + half * _unit(b)
                segs += [(m, m + reach * _unit(b + math.pi + s * t)) for s in (1, -1)]
    return set_precision(unary_union([LineString(s) for s in segs]), 1e-3)


def _join_straight(lines):
    """Joins strokes end to end where the line carries straight on (or simply bends), so a band edge that passes
    over another band is one stroke. A band edge that stops at another band ends there."""
    key = lambda p: (int(round(p[0] * 200)), int(round(p[1] * 200)))
    ends = defaultdict(list)
    for i, l in enumerate(lines):
        ends[key(l[0])].append((i, 0))
        ends[key(l[-1])].append((i, 1))

    def leaving(i, e):
        l = lines[i] if e == 0 else lines[i][::-1]
        d = l[1] - l[0]
        return d / max(np.hypot(*d), 1e-12)

    link = {}
    for v in ends.values():
        if len(v) == 2:
            link[v[0]], link[v[1]] = v[1], v[0]
            continue
        free = list(v)
        while len(free) >= 2:
            pairs = [(float(np.dot(leaving(*a), leaving(*b))), a, b) for n, a in enumerate(free) for b in free[n + 1:]]
            d, a, b = min(pairs, key=lambda x: x[0])
            if d > -0.99:
                break
            link[a], link[b] = b, a
            free.remove(a)
            free.remove(b)
    used, out = set(), []
    starts = [(i, e) for i in range(len(lines)) for e in (0, 1) if (i, e) not in link]
    for i, e in starts + [(i, 0) for i in range(len(lines))]:
        if i in used:
            continue
        parts = []
        while i not in used:
            used.add(i)
            l = lines[i] if e == 0 else lines[i][::-1]
            parts.append(l if not parts else l[1:])
            nxt = link.get((i, 1 - e))
            if nxt is None:
                break
            i, e = nxt
        out.append(np.concatenate(parts))
    return out


def _draw_star(cv, W, H, opts):
    nx = max(1, int(round(W / opts['size'])))
    unit = 100.0                                                # worked out at 100 per star, then scaled to the page
    k = W / nx / unit
    ny = int(math.ceil(H / (unit * k))) + 1
    y_off = (H / k - ny * unit) / 2.0                           # rows centred on the page
    band = 0.0563 * unit
    page = box(0, 0, W, H)
    to_page = lambda g: affinity.affine_transform(g, [k, 0, 0, k, 0, y_off * k])
    faces = list(polygonize(_star_net(nx, ny, unit)))
    r = lambda p: (round(p[0], 3), round(p[1], 3))
    edges = defaultdict(list)
    for i, f in enumerate(faces):
        co = [r(p) for p in f.exterior.coords]
        for u, v in zip(co, co[1:]):
            edges[frozenset((u, v))].append(i)
    near = defaultdict(list)
    for v in edges.values():
        if len(v) == 2:
            near[v[0]].append(v[1])
            near[v[1]].append(v[0])
    # Two-colour the faces like a chessboard: 'over' on every crossing follows from it, and alternates along a band
    colour = {}
    for s in range(len(faces)):
        if s in colour:
            continue
        colour[s] = 0
        todo = [s]
        while todo:
            u = todo.pop()
            for v in near[u]:
                if v not in colour:
                    colour[v] = 1 - colour[u]
                    todo.append(v)
    nodes = defaultdict(list)
    for e in edges:
        u, v = tuple(e)
        nodes[u].append(math.atan2(v[1] - u[1], v[0] - u[0]))
        nodes[v].append(math.atan2(u[1] - v[1], u[0] - v[0]))
    tree = STRtree(faces)
    outline = []
    for p, angles in nodes.items():
        if len(angles) != 4:
            continue
        d = [_unit(a) for a in sorted(angles)]
        corner = []
        for m in range(4):
            a, b = d[m], d[(m + 1) % 4]
            corner.append(np.array(p) + (band / 2) / abs(a[0] * b[1] - a[1] * b[0]) * (a + b))
        probe = Point(np.array(p) + 0.1 * (d[0] + d[1]))
        hit = [i for i in tree.query(probe) if faces[i].contains(probe)]
        if hit:
            o = colour[hit[0]]
            outline += [np.array([corner[o], corner[o + 1]]), np.array([corner[o + 2], corner[(o + 3) % 4]])]
    kinds = {'centre': 0.1216, 'points': 0.0302, 'large': 0.1341, 'small': 0.0500, 'chip': 0.0063}
    fills = []
    for f in faces:
        g = f.buffer(-band / 2, join_style=2, mitre_limit=20)
        if g.is_empty:
            continue
        for q in _polys(g):
            co = np.asarray(q.exterior.coords)
            outline += [co[i:i + 2] for i in range(len(co) - 1)]
        kind = min(kinds, key=lambda n: abs(kinds[n] - f.area / unit ** 2))
        c = f.centroid
        if kind == 'large':
            kind = 'tile_b' if abs((c.x / unit) % 1.0 - 0.5) < 0.25 else 'tile_a'
        fills.append(({'chip': 'points'}.get(kind, kind), g))
    for l in _join_straight(outline):
        for part in _lines(to_page(LineString(l)).intersection(page)):
            cv.line(part)
    for role, g in fills:
        g = to_page(g).intersection(page)                        # the colour runs in under the outline
        cv.fill(role, g, -45.0 if role == 'tile_b' else 45.0)
    return W / nx


# --- Alhambra birds ---
def _arc(p, q, side):
    """60 degree arc from p to q, bulging to the left (side 1) or right (-1)."""
    v = q - p
    R = float(np.hypot(*v))
    c = (p + q) / 2 - side * np.array([-v[1], v[0]]) * math.sqrt(3) / 2
    a0, a1 = math.atan2(*(p - c)[::-1]), math.atan2(*(q - c)[::-1])
    da = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
    n = max(8, int(math.ceil(R * abs(da) / 0.8)))
    return [c + R * _unit(a0 + da * t) for t in np.linspace(0, 1, n + 1)]


def bird(tri):
    """The pajarita: every side of the triangle curves out along one half and in along the other, so the same
    outline fits against its neighbours."""
    pts = []
    for k in range(3):
        a, b = np.asarray(tri[k], float), np.asarray(tri[(k + 1) % 3], float)
        m = (a + b) / 2
        pts += _arc(a, m, 1)[:-1] + _arc(m, b, -1)[:-1]
    return Polygon(pts)


def _star6(c, r):
    return Polygon([np.asarray(c) + (r if k % 2 == 0 else r / math.sqrt(3)) * _unit(math.pi / 2 + k * math.pi / 6)
                    for k in range(12)])


def _draw_birds(cv, W, H, opts):
    nx = max(1, int(round(W / opts['size'])))
    L = W / nx
    rise = L * math.sqrt(3) / 2
    gap = 0.0123 * L + 0.35                                      # keeps neighbouring wet colours apart
    page = box(0, 0, W, H).buffer(-0.4)
    birds, stars = ['bird_1', 'bird_2', 'bird_3', 'bird_4'], ['bird_1', 'bird_2', 'bird_3']
    angles = {'bird_1': 0.0, 'bird_2': 60.0, 'bird_3': 120.0, 'bird_4': 90.0}
    rows = int(math.ceil(H / rise))
    y_off = (H - rows * rise) / 2.0
    for j in range(-1, rows + 1):
        for i in range(-2, nx + 2):
            o = np.array([(i + (j % 2) / 2.0) * L, y_off + j * rise])
            up = [o, o + [L, 0], o + [L / 2, rise]]
            t = bird(up)
            g = t.buffer(-gap / 2).difference(_star6(np.mean(up, axis=0), 0.15 * L).buffer(gap / 2)).intersection(page)
            if g.area > 0.12 * t.area:                           # no slivers along the edge
                role = birds[(i - j // 2 + 2 * j) % 4]
                cv.fill(role, g, angles[role])
            down = [o + [L, 0], o + [1.5 * L, rise], o + [L / 2, rise]]
            s = _star6(np.mean(down, axis=0), 0.15 * L)
            g = s.intersection(page)
            if g.area > 0.3 * s.area:
                cv.fill(stars[(i + j) % 3], g, 0.0)
    return L


# --- broken pieces (mosaic and glass) ---
def _pieces(W, H, size, rng, relax):
    """About W*H/size^2 irregular convex pieces that cover the page (relaxed Voronoi cells)."""
    from scipy.spatial import Voronoi
    p = rng.random((max(12, int(round(W * H / size ** 2))), 2)) * [W, H]

    def cells(p):
        x, y = p.T
        q = np.vstack([p, np.column_stack([-x, y]), np.column_stack([2 * W - x, y]),
                       np.column_stack([x, -y]), np.column_stack([x, 2 * H - y])])      # mirrored: straight page edges
        v = Voronoi(q)
        return [Polygon(v.vertices[v.regions[v.point_region[i]]]) for i in range(len(p))]
    for _ in range(relax):
        p = np.array([c.centroid.coords[0] for c in cells(p)])
    return cells(p)


def _draw_mosaic(cv, W, H, opts):
    rng = np.random.default_rng(opts['seed'])
    c = np.array([W / 2, H / 2])
    k = min(W, H) / 142.0
    page = box(0, 0, W, H).buffer(-0.4)

    def flower(r, amp):
        t = np.linspace(0, 2 * np.pi, 240, endpoint=False)
        R = (r + amp * np.cos(8 * t)) * k
        return Polygon(np.column_stack([c[0] + R * np.cos(t), c[1] + R * np.sin(t)]))
    rings = [(flower(8, 0), ['flecks']), (flower(15, 0), ['edges']), (flower(33, 9), ['petals', 'petals', 'flecks']),
             (flower(45, 9), ['edges']), (flower(64, 3.5), ['field_1', 'field_1', 'field_2', 'field_3']),
             (page, ['ground', 'ground', 'line'])]
    cells = _pieces(W, H, opts['size'], rng, 2)
    inner = None
    for shape, roles in rings:
        region = shape if inner is None else shape.difference(inner)
        inner = shape if inner is None else inner.union(shape)
        area = prep(region)
        for v in cells:
            if not area.intersects(v):
                continue
            for q in _polys(v.intersection(region)):
                for z in _polys(q.buffer(-0.5, join_style=2)):   # 1 mm of paper between pieces, like grout
                    if z.area < 2.0:
                        continue
                    z = z.simplify(0.35)
                    role = roles[rng.integers(len(roles))]
                    if role == 'line':
                        cv.line(z.exterior.coords)
                    else:
                        cv.fill(role, z, float(rng.integers(180)))
    return opts['size']


def _draw_glass(cv, W, H, opts):
    rng = np.random.default_rng(opts['seed'])
    c = np.array([W / 2, H / 2])
    R = min(W, H) / 2 - 1.0
    k = R / 70.0
    w = cv.widths['line']
    lead = 1.15 * w                                             # the two pen lines along a lead just overlap
    disc = lambda p, r: Point(p).buffer(r, 48)
    ring = lambda n, d, r, a0: [disc(c + d * k * _unit(a0 + 2 * math.pi * m / n), r * k) for m in range(n)]
    medallions = [disc(c, 13 * k)] + ring(8, 30, 10.5, 0.0) + ring(12, 53.5, 12.5, math.pi / 12)
    rose = disc(c, R)
    web = rose.difference(unary_union(medallions))
    warm = ['glass_1', 'glass_1', 'glass_2', 'glass_3', 'glass_4', 'glass_5', 'glass_5', 'glass_6']

    def glass(p):
        t = ((p[0] - c[0]) / (2 * R)) * 1.15 + 0.5 + rng.normal(0, 0.09)
        return warm[int(np.clip(t, 0, 0.999) * 8)]

    def pane(shape, role):
        for z in _polys(shape.buffer(-lead / 2)):
            if z.area >= 2.5:                                    # slivers are closed up with lead below
                cv.line(z.simplify(0.04).exterior.coords)
                cv.fill(role, z.buffer(-min(0.1, w / 4)), float(rng.integers(180)))

    area = prep(web)
    for v in _pieces(W, H, opts['size'], rng, 1):
        if area.intersects(v):
            for q in _polys(v.intersection(web)):
                pane(q, glass(q.centroid.coords[0]))
    for i, m in enumerate(medallions):
        p = np.array(m.centroid.coords[0])
        r = m.bounds[2] - p[0]
        core = disc(p, 0.42 * r)
        pane(core, 'glass_4' if i == 0 else ('glass_6' if p[0] < c[0] - 1 else 'hearts') if i < 9 else glass(p))
        n = 8 if i == 0 else 6
        rot = rng.random() * 2
        for s in range(n):
            a, b = rot + 2 * math.pi * s / n, rot + 2 * math.pi * (s + 1) / n
            wedge = Polygon([p, p + 2 * r * _unit(a), p + 2.4 * r * _unit((a + b) / 2), p + 2 * r * _unit(b)])
            pane(m.difference(core).intersection(wedge), glass(p + 0.7 * r * _unit((a + b) / 2)))
    cv.line(rose.exterior.coords)
    if cv.style != 'none':
        # where several leads meet there is a patch wider than the two lines: fill it with lead
        ink_all = unary_union([z for _, z in cv.shapes] + [ink(cv.strokes['line'], w)])
        inside = rose.buffer(-0.02)
        for h in _polys(rose.difference(ink_all)):
            if h.buffer(-0.03).is_empty:
                continue
            for q in _polys(h.buffer(0.45 * w).intersection(inside)):
                got = fill_shape(q, w, 0.0, 'solid')
                if not got:
                    x = np.array(h.representative_point().coords[0])
                    got = [np.array([x, x + [DAB_MM, 0.0]])]
                for l in got:
                    cv.line(l)
    corner = 10.5 * k                                            # a roundel in each corner the circle leaves free
    for x in (corner, W - corner):
        for y in (corner, H - corner):
            pane(disc((x, y), 9 * k), glass((x, y)))
    return opts['size']


_DRAW = {'star': _draw_star, 'birds': _draw_birds, 'mosaic': _draw_mosaic, 'glass': _draw_glass}


def build_tiles(opts, pw, ph):
    """opts: pattern, size (mm), seed, fill ('solid' / 'light' / 'none'), border (bool), margin (mm),
    pens {role: pen id}, widths {role: line width in mm}.
    Returns (segments in paper mm, info {n_strokes, ink_m, size_mm, shapes [(role, polygon)]})."""
    m = min(float(opts.get('margin', MARGIN_MM)), 0.25 * min(pw, ph))
    W, H = pw - 2 * m, ph - 2 * m
    cv = _Canvas(opts)
    size = _DRAW[opts['pattern']](cv, W, H, opts)
    if opts.get('border', True):
        cv.line([(0, 0), (W, 0), (W, H), (0, H), (0, 0)])
    shift = np.array([m, m - ph / 2.0])
    segs = []
    for role, _, default in PATTERNS[opts['pattern']]['roles']:
        pen = opts['pens'].get(role) or default
        segs += [{'type': 'border', 'layer': f'tile:{role}', 'seg': l + shift, 'level': 0, 'pen_id': pen}
                 for l in cv.strokes.get(role, [])]
    return segs, {'n_strokes': len(segs), 'ink_m': sum(_length(s['seg']) for s in segs) / 1000.0, 'size_mm': size,
                  'shapes': [(role, affinity.translate(p, *shift)) for role, p in cv.shapes]}
