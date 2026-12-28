"""Watercolor templates: pencil outlines of flat color areas under inked contours and names, for painting a relief map by hand.

The map is split into up to eight paints: forest and rock, each in full light, shade and deep shade, plus water
and glaciers. The light comes from the north-west, as on printed relief maps. Everything is worked out in paper
millimetres on a fine grid; each border between two areas is drawn once. The brown contour lines come from
contour_engine and are only trimmed here (to the frame, around the lettering, and on cliffs where they would
merge into a blot).

Data for the selected area (downloaded on first use, then offline):
  elevation    USGS 3DEP 10 m in the USA, otherwise Copernicus 30 m, through regions.py
  land cover   ESA WorldCover 2021, 10 m (forest or bare rock)       -> CACHE_DIR/<place>.npz
  features     OpenStreetMap: lakes, rivers, glaciers, named peaks   -> CACHE_DIR/<place>.json

No Qt in this file.
"""
import json
import os
import time
import urllib.parse

import numpy as np
from scipy import ndimage as nd

from decorations import PaperFrame, TEXT_SCALES, vector_text, min_cap_for_pen, _nice, _scale_bar_for

CACHE_DIR = "watercolor"
WORLDCOVER_URL = ("https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
                  "ESA_WorldCover_10m_2021_v200_{tile}_Map.tif")
MAX_WIDTH_KM = 40.0           # widest area offered: the data and the shapes are made for close-ups
FETCH_PAD = 0.15              # extra border downloaded around the selection, so small moves need no new download
FINE_DEM_DEG = 1.5e-4         # elevation at least this fine (~15 m) is never replaced

WATER, FOREST, FOREST_SHADE, FOREST_DEEP, ROCK, ROCK_SHADE, ROCK_DEEP, GLACIER = range(1, 9)
# The paint set the templates are planned for (Emily Lex Studio, 18 colors): name -> color of a strong wash.
# Read off a photo of the swatches on the box (converted from the phone's wide color range), so close, not exact.
PAINTS = {
    'white': '#F8F2DE', 'lemon yellow': '#EEDB1E', 'yellow middle': '#F2C21C', 'orange yellow': '#E9A01E',
    'yellow ochre': '#C4862F', 'scarlet': '#DC4A44', 'vermillion hue': '#E0501E', 'rose': '#E2689A',
    'violet': '#6F5FA4', 'cerulean blue': '#93C4E6', 'ultramarine': '#5F82C0', 'prussian blue': '#47619F',
    'yellow green': '#85AE1E', 'permanent green': '#649626', 'green deep': '#4C763B', "hooker's green": '#4B9056',
    'burnt umber': '#84604A', 'lamp black': '#4B565D'}
ZONES = {WATER: "Water", FOREST: "Forest", FOREST_SHADE: "Forest shade", FOREST_DEEP: "Forest deep shade",
         ROCK: "Rock", ROCK_SHADE: "Rock shade", ROCK_DEEP: "Rock deep shade", GLACIER: "Glacier"}
# zone -> (paint, second paint or None, strength). Two paints are mixed 3 parts to 1. Strength 1 is a strong wash.
MIXES = {WATER: ('cerulean blue', None, 0.95),
         FOREST: ('permanent green', 'green deep', 0.27),
         FOREST_SHADE: ('green deep', 'yellow ochre', 0.45),
         FOREST_DEEP: ('green deep', 'burnt umber', 0.65),
         ROCK: ('burnt umber', None, 0.07),
         ROCK_SHADE: ('burnt umber', 'ultramarine', 0.30),
         ROCK_DEEP: ('lamp black', 'burnt umber', 0.40),
         GLACIER: ('cerulean blue', None, 0.30)}
# How the washes are varied in the preview, as a painter would: zones that run into each other while wet, and a
# touch of another paint at either end. name: (zones from light to dark, (paint, amount) at the light end,
# (paint, amount) at the dark end, the words for both ends)
WASHES = {'forest': ((FOREST, FOREST_SHADE, FOREST_DEEP), ('lemon yellow', 0.12), ('ultramarine', 0.25), "sun to shade"),
          'rock': ((ROCK, ROCK_SHADE, ROCK_DEEP), ('yellow ochre', 0.06), ('violet', 0.14), "sun to shade"),
          'glacier': ((GLACIER,), ('white', 0.0), ('ultramarine', 0.25), "sun to shade"),
          'water': ((WATER,), ('white', 0.0), ('ultramarine', 0.45), "shore to middle")}
OUTLINE_LAYER, LABEL_LAYER = 'wc_outlines', 'wc_labels'
LAYERS = (OUTLINE_LAYER, LABEL_LAYER)
LAYER_LABELS = {OUTLINE_LAYER: 'Watercolor outlines', LABEL_LAYER: 'Title, names & frame'}

SHADE_BELOW, DEEP_BELOW = 0.60, 0.30      # hillshade limits (flat ground is 0.71)
MIN_WATER_MM2 = 1.2
WATER_MAX_SLOPE_DEG = 8.0     # land cover can mistake a dark cliff for water; real lakes are flat
CONTOUR_GAP_MM = 1.0          # where contours would come closer than this, every other one is left out (then every
                              # fourth, eighth), so that steep ground isn't solid ink and its paint still shows
CLIFF_SLOPE = (0.95, 1.35)    # rise over run where land-cover forest turns into rock wall (about 43 to 53 degrees)
CONTOUR_LINES_FACTOR = 1.75   # more contour lines than a plain map: they carry the shape of the ground
GRID_PX_PER_MM, MAX_GRID_PX = 6.0, 2200


class AreaTooBig(ValueError):
    pass


# ---------------------------------------------------------------------------------------------
# Data: elevation, land cover, OpenStreetMap
# ---------------------------------------------------------------------------------------------
def width_km(extent):
    x0, x1, y0, y1 = extent
    return (x1 - x0) * 111.32 * np.cos(np.radians((y0 + y1) / 2.0))


def check_area(extent):
    x0, x1, y0, y1 = extent
    w = max(width_km(extent), (y1 - y0) * 111.13)
    if w > MAX_WIDTH_KM:
        raise AreaTooBig(f"Watercolor templates are for close-ups. This selection is {w / 1.609344:,.0f} miles across; "
                         f"choose one under {MAX_WIDTH_KM / 1.609344:.0f} miles (3 to 5 works best).")
    if x0 < -180 or x1 > 180 or y0 < -60 or y1 > 82:
        raise ValueError("There is no land cover data for this area.")


def padded(extent, pad=FETCH_PAD):
    x0, x1, y0, y1 = extent
    dx, dy = (x1 - x0) * pad, (y1 - y0) * pad
    return [max(-180.0, x0 - dx), min(180.0, x1 + dx), max(-60.0, y0 - dy), min(82.0, y1 + dy)]


def _covers(outer, inner, tol=1e-7):
    return (outer[0] <= inner[0] + tol and outer[1] >= inner[1] - tol
            and outer[2] <= inner[2] + tol and outer[3] >= inner[3] - tol)


def place_name(extent):
    lat, lon = (extent[2] + extent[3]) / 2.0, (extent[0] + extent[1]) / 2.0
    return (f"{abs(lat):.3f}{'N' if lat >= 0 else 'S'}_{abs(lon):.3f}{'E' if lon >= 0 else 'W'}"
            f"_{width_km(extent):.1f}km").replace('.', 'p')


def _cached(extent, ext):
    """Smallest cached file with this extension that covers the area: (path, bounds) or None."""
    best = None
    if os.path.isdir(CACHE_DIR):
        for fn in os.listdir(CACHE_DIR):
            if not fn.endswith(ext):
                continue
            path = os.path.join(CACHE_DIR, fn)
            try:
                if ext == '.npz':
                    with np.load(path) as z:
                        b = z['extent'].tolist()
                else:
                    with open(path, encoding='utf-8') as f:
                        b = json.load(f)['extent']
            except Exception:
                continue
            area = (b[1] - b[0]) * (b[3] - b[2])
            if _covers(b, extent) and (best is None or area < best[2]):
                best = (path, b, area)
    return best[:2] if best else None


def ensure_elevation(extent, progress=lambda m: None):
    """Makes sure a regional elevation file about as sharp as the plot covers the area.
    Returns (region or None, note)."""
    import regions
    have = regions.best_region('Earth', 'dem', extent, min_coverage=0.999)
    if have and have.get('res_deg', 1.0) <= FINE_DEM_DEG:
        return have, ""
    ext, name = padded(extent), "watercolor_" + place_name(extent)
    errors = []
    kinds = (['3dep13'] if regions.in_usa(extent) else []) + ([] if have else ['copernicus30'])
    for kind in kinds:
        src = next(s for s in regions.REMOTE_SOURCES['Earth'] if s.get('tiles') == kind)
        try:
            progress(f"Downloading elevation ({'10 m, USGS' if kind == '3dep13' else '30 m, Copernicus'})...")
            regions.fetch_region(src, 'Earth', ext, f"{name}_{kind}", progress=progress)
            have = regions.best_region('Earth', 'dem', extent, min_coverage=0.999)
            if have:
                return have, ""
        except Exception as e:
            errors.append(str(e).splitlines()[0][:120])
    return have, (f"Sharper elevation was not downloaded ({errors[-1]})." if errors else "")


def worldcover_tiles(extent):
    """3 x 3 degree tiles, named by their south-west corner."""
    x0, x1, y0, y1 = extent
    for la in range(int(np.floor(y0 / 3) * 3), int(np.ceil(y1)), 3):
        for lo in range(int(np.floor(x0 / 3) * 3), int(np.ceil(x1)), 3):
            yield f"{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}", la, lo


def land_cover(extent, progress=lambda m: None):
    """(class array, [lon0, lon1, lat0, lat1]) from ESA WorldCover; cached."""
    hit = _cached(extent, '.npz')
    if hit:
        with np.load(hit[0]) as z:
            return z['cover'], z['extent'].tolist()
    import rasterio
    from rasterio.windows import Window
    ext = padded(extent)
    res = 1.0 / 12000.0
    w, h = int(round((ext[1] - ext[0]) / res)), int(round((ext[3] - ext[2]) / res))
    ext = [ext[0], ext[0] + w * res, ext[3] - h * res, ext[3]]
    out = np.zeros((h, w), np.uint8)
    found, last = 0, None
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', GDAL_HTTP_MAX_RETRY='3',
                      CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif'):
        for tile, la, lo in worldcover_tiles(ext):
            progress(f"Downloading land cover ({tile})...")
            try:
                with rasterio.open("/vsicurl/" + WORLDCOVER_URL.format(tile=tile)) as src:
                    # rows / columns of the tile's corner in the output grid
                    r, c = int(round((ext[3] - src.bounds.top) / res)), int(round((src.bounds.left - ext[0]) / res))
                    r0, c0 = max(0, r), max(0, c)
                    r1, c1 = min(h, r + src.height), min(w, c + src.width)
                    if r1 > r0 and c1 > c0:
                        out[r0:r1, c0:c1] = src.read(1, window=Window(c0 - c, r0 - r, c1 - c0, r1 - r0))
                        found += 1
            except Exception as e:                       # tiles that are all ocean do not exist
                last = e
    if not found:
        raise IOError(f"The land cover map could not be downloaded ({last}). Check the internet connection.")
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, place_name(extent) + '.npz')
    with open(path + '.part', 'wb') as f:
        np.savez_compressed(f, cover=out, extent=np.array(ext))
    os.replace(path + '.part', path)
    return out, ext


def overpass_query(extent):
    b = f"({extent[2]:.5f},{extent[0]:.5f},{extent[3]:.5f},{extent[1]:.5f})"
    return ('[out:json][timeout:90];('
            f'way["natural"="water"]{b};relation["natural"="water"]{b};'
            f'way["waterway"="riverbank"]{b};relation["waterway"="riverbank"]{b};'
            f'way["waterway"~"^(river|stream|canal)$"]{b};'
            f'way["natural"="glacier"]{b};relation["natural"="glacier"]{b};'
            f'node["natural"~"^(peak|volcano)$"]["name"]{b};'
            ');out geom;')


def _metres(text):
    try:
        t = str(text).lower().replace(',', '.').strip()
        if t.endswith(('ft', "'")):
            return float(t.rstrip("ft' ")) * 0.3048
        return float(t.rstrip('m '))
    except ValueError:
        return None


def parse_features(elements):
    """Overpass elements -> {'water', 'glacier': [{'name', 'rings', 'holes'}], 'rivers': [{'name', 'kind', 'line'}],
    'peaks': [{'name', 'lon', 'lat', 'ele_m', 'known'}]}, all in lon/lat."""
    from shapely.geometry import LineString
    from shapely.ops import polygonize, unary_union
    out = {'water': [], 'glacier': [], 'rivers': [], 'peaks': []}
    seen = set()

    def coords(g):
        return [(p['lon'], p['lat']) for p in g or [] if p]

    def rings(lines):
        lines = [LineString(c) for c in lines if len(c) >= 2]
        return [list(p.exterior.coords) for p in polygonize(unary_union(lines))] if lines else []

    for el in elements:
        key = (el.get('type'), el.get('id'))
        if key in seen and el.get('id') is not None:
            continue
        seen.add(key)
        tags = el.get('tags') or {}
        name = tags.get('name:en') or tags.get('name') or ''
        if el.get('type') == 'node':
            out['peaks'].append({'name': name, 'lon': el['lon'], 'lat': el['lat'], 'ele_m': _metres(tags.get('ele', '')),
                                 'known': bool(tags.get('wikidata') or tags.get('wikipedia'))})
        elif tags.get('waterway') in ('river', 'stream', 'canal'):
            c = coords(el.get('geometry'))
            if len(c) >= 2 and tags.get('intermittent') != 'yes' and tags.get('tunnel') in (None, 'no'):
                out['rivers'].append({'name': name, 'kind': tags['waterway'], 'line': c})
        else:
            kind = 'glacier' if tags.get('natural') == 'glacier' else 'water'
            if tags.get('intermittent') == 'yes':
                continue
            if el['type'] == 'way':
                c = coords(el.get('geometry'))
                outer, inner = ([c] if len(c) >= 4 and c[0] == c[-1] else []), []
            else:
                mem = [m for m in el.get('members') or [] if m.get('type') == 'way']
                outer = rings([coords(m.get('geometry')) for m in mem if m.get('role') != 'inner'])
                inner = rings([coords(m.get('geometry')) for m in mem if m.get('role') == 'inner'])
            if outer:
                out[kind].append({'name': name, 'rings': outer, 'holes': inner})
    return out


def _ask_overpass(query, progress):
    """One small OpenStreetMap query. The map can do without the answer, so this gives up much sooner than the
    city maps do (city_roads._overpass)."""
    from city_roads import EXTRA_OVERPASS_URLS
    from net import fetch_bytes
    from ski import OVERPASS_URLS
    body = urllib.parse.urlencode({'data': query}).encode('ascii')
    main, others = OVERPASS_URLS[0], OVERPASS_URLS[1:] + EXTRA_OVERPASS_URLS
    errors = []
    for base, pause in [(main, 0), (main, 5)] + [(u, 0) for u in others] + [(main, 15)]:
        host = base.split('/')[2]
        if pause:
            progress(f"OpenStreetMap is busy - trying again in {pause} s...")
            time.sleep(pause)
        try:
            return json.loads(fetch_bytes(base, timeout=60 if base == main else 25, data=body)
                              .decode('utf-8')).get('elements', [])
        except Exception as ex:
            errors.append(f"{host}: {str(ex)[:120]}")
            progress(f"OpenStreetMap: {host} did not answer.")
    raise IOError("No OpenStreetMap server answered: " + "; ".join(errors))


_NO_ANSWER = []                       # areas OpenStreetMap did not answer for in this session


def features(extent, progress=lambda m: None, retry=True):
    """Lakes, rivers, glaciers and peaks from OpenStreetMap; cached. Raises IOError if no server answers.
    retry=False: fails at once for an area that already failed, so that moving a slider doesn't wait again."""
    hit = _cached(extent, '.json')
    if hit:
        with open(hit[0], encoding='utf-8') as f:
            return json.load(f)['features']
    if not retry and list(extent) in _NO_ANSWER:
        raise IOError("OpenStreetMap did not answer earlier")
    ext = padded(extent)
    progress("Downloading lakes, rivers and peaks from OpenStreetMap...")
    try:
        feats = parse_features(_ask_overpass(overpass_query(ext), progress))
    except IOError:
        _NO_ANSWER.append(list(extent))
        raise
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, place_name(extent) + '.json')
    with open(path + '.part', 'w', encoding='utf-8') as f:
        json.dump({'extent': ext, 'downloaded': time.strftime("%Y-%m-%d"),
                   'licence': "(c) OpenStreetMap contributors, ODbL 1.0", 'features': feats}, f)
    os.replace(path + '.part', path)
    return feats


# ---------------------------------------------------------------------------------------------
# Page layout (paper mm, origin bottom left)
# ---------------------------------------------------------------------------------------------
def mix_color(mix):
    """Screen color of a (paint, second paint, strength) mix. Paints are transparent, so they multiply."""
    a, b, strength = mix

    def rgb(name):
        h = PAINTS[name].lstrip('#')
        return np.array([int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)])
    c = rgb(a) if not b else rgb(a) ** 0.75 * rgb(b) ** 0.25
    return '#%02X%02X%02X' % tuple(int(round(v * 255)) for v in c ** float(strength))


def mix_lines(mix):
    """How to make the color, one short line each: ['green deep', '+ burnt umber', 'some water']."""
    a, b, strength = mix
    water = "little water" if strength > 0.7 else "some water" if strength > 0.35 else \
        "lots of water" if strength > 0.12 else "almost all water"
    return [a] + ([f"+ {b}"] if b else []) + [water]


def mix_text(mix):
    lines = mix_lines(mix)
    return " ".join(lines[:-1]) + ", " + lines[-1]


class _Furniture:
    """Map furniture for the sheet. It stays off the painting: coordinates run around the outside of the frame,
    and the details, north arrow and scale bar share a strip under the map.
    opts: like decorations.build_decorations, plus 'details' (text)."""

    def __init__(self, opts, k):
        o = self.o = opts or {}
        self.k, self.line_mm = k, float(o.get('line_mm', 0.5))
        self.cap = max(min_cap_for_pen(self.line_mm) * 0.8, 1.7 * k * TEXT_SCALES.get(o.get('text_size', 'Medium'), 1.0))
        self.grid = o.get('graticule', 'Off')
        self.rim = 1.2 * k if o.get('frame') or self.grid != 'Off' else 0.0       # frame to second line / tick ends
        self.above = self.rim + (0.7 + self.cap if self.grid != 'Off' else 0.0)   # room needed over the frame
        tall = max((1.3 * self.cap + 1.4 + self.cap) if o.get('scale_bar') else 0.0,
                   max(5.5 * k, 2.2 * self.cap) if o.get('north_arrow') else 0.0)
        self.height = max(tall, self.cap if o.get('details') else 0.0)
        self.strip = self.rim + (1.5 * k + self.height if self.height else 0.0)   # room needed under the frame

    def draw(self, frame, extent, pw, ph, clear):
        x0, y0, x1, y1 = frame
        o, k, cap, out = self.o, self.k, self.cap, []
        fr = PaperFrame(extent, pw, ph, False, 'Earth')
        if o.get('frame'):
            r = self.rim
            out.append(np.array([[x0 - r, y0 - r], [x1 + r, y0 - r], [x1 + r, y1 + r], [x0 - r, y1 + r],
                                 [x0 - r, y0 - r]]))
        if self.grid != 'Off':
            out += self._coordinates(frame, extent, pw, ph, clear)
        if not self.height:
            return out
        top = y0 - self.rim - 1.5 * k
        mid, right = top - self.height / 2.0, x1
        if o.get('scale_bar'):
            units = {'Kilometres': ['km'], 'Miles + km': ['km', 'mi']}.get(o.get('scale_units'), ['mi'])
            for unit in units:
                length, text = _scale_bar_for(unit, fr.km_per_mm(), (x1 - x0) * 0.2)
                w = max(length, vector_text(text, 0, 0, cap)[1][2])
                a, b, h = right - (w + length) / 2.0, right - (w - length) / 2.0, 0.65 * cap
                y = mid + (2.0 * cap + 1.4) / 2.0 - h
                out += [np.array([[a, y + h], [a, y], [b, y], [b, y + h]]),
                        np.array([[(a + b) / 2.0, y], [(a + b) / 2.0, y + 0.6 * h]])]
                out += vector_text(text, (a + b) / 2.0, y - 1.0 - cap, cap, anchor='center')[0]
                right -= w + 5.0 * k
        if o.get('north_arrow'):
            h = max(5.5 * k, 2.2 * cap)
            t, b = vector_text("N", 0, 0, cap)
            cx = right - (b[2] - b[0]) - 0.8 * k - 0.3 * h
            foot = mid - h / 2.0
            out.append(np.array([[cx, foot + h], [cx - 0.3 * h, foot], [cx, foot + 0.28 * h], [cx + 0.3 * h, foot],
                                 [cx, foot + h], [cx, foot + 0.28 * h]]))
            out += vector_text("N", cx + 0.3 * h + 0.8 * k, mid - cap / 2.0, cap)[0]
            right = cx - 0.3 * h - 4.0 * k
        if o.get('details'):
            text, room = o['details'], right - x0
            size = cap
            width = vector_text(text, 0, 0, size)[1][2]
            if width > room:                             # narrow sheet: smaller letters, then fewer details
                size = max(min_cap_for_pen(self.line_mm) * 0.8, cap * room / width)
                parts = text.split("  \u00b7  ")
                while len(parts) > 1 and vector_text("  \u00b7  ".join(parts), 0, 0, size)[1][2] > room:
                    parts.pop(0)
                text = "  \u00b7  ".join(parts)
            out += vector_text(text, x0, mid - size / 2.0, size)[0]
        return out

    def _coordinates(self, frame, extent, pw, ph, clear):
        x0, y0, x1, y1 = frame
        cap, r, out = self.cap, self.rim, []
        dlon, dlat = (extent[1] - extent[0]) / pw, (extent[3] - extent[2]) / ph
        step = _nice(max((x1 - x0) * dlon, (y1 - y0) * dlat) / 4.0, steps=(1, 2, 2.5, 5))
        digits = max(0, int(np.ceil(-np.log10(step) - 1e-9)) + (1 if f"{step:.6g}".rstrip('0').endswith('25') else 0))

        def ticks(lo, hi):
            return np.arange(np.ceil(lo / step - 1e-9), np.floor(hi / step + 1e-9) + 0.5) * step

        def inner(a, b):
            return _pieces(np.array([a, b]), clear, None, 1.0) if self.grid == 'Full lines' else []
        last = -1e9
        for lon in ticks(extent[0] + x0 * dlon, extent[0] + x1 * dlon):
            x = (lon - extent[0]) / dlon
            out += [np.array([[x, y1], [x, y1 + r]]), np.array([[x, y0], [x, y0 - r]])] + inner([x, y0], [x, y1])
            t, b = vector_text(f"{abs(lon):.{digits}f}\u00b0{'E' if lon >= 0 else 'W'}", x, y1 + r + 0.7, cap,
                               anchor='center')
            if b[0] > last + 1.5 and b[0] > 0.5 and b[2] < pw - 0.5:
                out += t
                last = b[2]
        last = -1e9
        for lat in ticks(extent[2] + y0 * dlat, extent[2] + y1 * dlat):
            y = (lat - extent[2]) / dlat
            out += [np.array([[x0, y], [x0 - r, y]]), np.array([[x1, y], [x1 + r, y]])] + inner([x0, y], [x1, y])
            t, b = vector_text(f"{abs(lat):.{digits}f}\u00b0{'N' if lat >= 0 else 'S'}", 0, 0, cap, anchor='center')
            half = (b[2] - b[0]) / 2.0
            if y - half > last + 1.5 and y - half > 0.5 and y + half < ph - 0.5:       # reads upward, beside the map
                out += [np.column_stack([x0 - r - 0.7 - p[:, 1], y + p[:, 0]]) for p in t]
                last = y + half
        return out


def sheet_scale(pw, ph):
    return float(np.clip(min(pw, ph) / 190.0, 0.62, 1.4))


def page_layout(pw, ph, line_mm=0.5, title=False, above=0.0, below=0.0):
    """The sheet that gets plotted: a title and the map. above, below: mm to leave free around the frame for map
    furniture. Returns {'frame': (x0, y0, x1, y1), 'title': y, 'k'}."""
    k = sheet_scale(pw, ph)
    m = max(3.0, 8.0 * k)
    top = ph - m
    title_y = top - title_cap(line_mm, k)
    if title:
        top = title_y - max(4.0 * k, above + 2.0 * k)
    else:
        top = min(top, ph - 1.5 - above)
    return {'frame': (m, m + below, pw - m, top), 'title': title_y if title else None, 'k': k}


def palette_layout(pw, k, mixes, line_mm=0.5):
    """The palette on the color reference, laid out like a page of a watercolor book: a heading, then boxes with
    their number and paints underneath. It hangs below the sheet, so its y values are negative.
    Returns {'height': mm below the sheet, 'boxes': [(x, y, w, h)], 'heading': y}."""
    small, big, _, _ = caps(line_mm, k)
    m, size, gap, line = max(3.0, 8.0 * k), 13.0 * k, 1.2 * k, 1.75 * small
    n = len(mixes)
    widest = max(vector_text(t, 0, 0, small)[1][2] for x in mixes for t in mix_lines(x)) + 1.0
    cols = int(np.clip((pw - 2 * m + 1.0) // max(widest, size * 1.25), 1, n))
    rows = int(np.ceil(n / cols))
    cols = int(np.ceil(n / rows))                         # 4 + 3 boxes rather than 6 + 1
    cell_h = size + gap + big + max(len(mix_lines(x)) for x in mixes) * line + 2.0 * k
    heading = -2.0 * k - small
    boxes = []
    for i in range(n):
        in_row = min(cols, n - i // cols * cols)
        cx = pw / 2.0 + (i % cols - (in_row - 1) / 2.0) * (pw - 2 * m) / cols
        boxes.append((cx - size / 2.0, heading - 2.5 * k - i // cols * cell_h - size, size, size))
    return {'height': -heading + 2.5 * k + rows * cell_h + 0.5 * m, 'boxes': boxes, 'heading': heading}


def blend_levels(name, used):
    """The range of wash() levels that this map can show, for its bar on the color reference."""
    zones = WASHES[name][0]
    if len(zones) == 1:
        return 0.0, 2.0
    have = [i for i, z in enumerate(zones) if z in used]
    return (-0.5 if have[0] == 0 else float(have[0])), float(have[-1])


def blend_lines(name):
    """How to vary a wash, one short line each."""
    _, (light, l_amount), (dark, d_amount), ends = WASHES[name]
    a, b = ends.split(" to ")
    return [f"{name}: {ends}"] + ([f"+ a touch of {light} in {a}"] if l_amount else []) + \
        ([f"+ a touch of {dark} in {b}"] if d_amount else [])


def blends_layout(pw, k, names, top, line_mm=0.5):
    """Bars under the palette that show how the colors run together. top: y (mm) where the free space starts.
    Returns {'height': mm used, 'boxes': [(x, y, w, h)], 'heading': y}."""
    small, big, _, _ = caps(line_mm, k)
    m, h, gap = max(3.0, 8.0 * k), 8.0 * k, 5.0 * k
    n = len(names)
    widest = max(vector_text(t, 0, 0, small)[1][2] for x in names for t in blend_lines(x))
    cols = int(np.clip((pw - 2 * m + gap) // (widest + gap), 1, n))
    rows = int(np.ceil(n / cols))
    cols = int(np.ceil(n / rows))
    w = (pw - 2 * m - (cols - 1) * gap) / cols
    cell_h = h + 1.2 * k + big + max(len(blend_lines(x)) for x in names) * 1.75 * small + 2.5 * k
    heading = top - small
    lone = [(cols - min(cols, n - i // cols * cols)) * (w + gap) / 2.0 for i in range(n)]      # centers a short row
    boxes = [(m + lone[i] + (i % cols) * (w + gap), heading - 2.5 * k - i // cols * cell_h - h, w, h) for i in range(n)]
    return {'height': small + 2.5 * k + rows * cell_h + 0.4 * m, 'boxes': boxes, 'heading': heading}


def caps(line_mm, k):
    """Capital heights that this pencil can letter: (paint name, box number, place, small)."""
    lo = min_cap_for_pen(line_mm) * 0.8
    return max(lo, 1.6 * k), max(lo, 2.3 * k), max(lo, 2.1 * k), max(lo, 1.6 * k)


def title_cap(line_mm, k):
    return max(min_cap_for_pen(line_mm), 5.0 * k)


def spaced_text(text, cx, y, cap, room):
    """Centered lettering with some air between the letters, narrowed if it is wider than 'room' mm."""
    for air in (0.25, 0.1, 0.0):
        x, out = 0.0, []
        for ch in text:
            t, b = vector_text(ch, 0, 0, cap) if ch.strip() else ([], None)
            if b is None:
                x += 0.6 * cap
                continue
            out += [p + [x - b[0], 0.0] for p in t]
            x += b[2] - b[0] + (0.22 + air) * cap
        width = x - (0.22 + air) * cap
        if width <= room:
            break
    squeeze = min(1.0, room / max(width, 1e-6))
    return [(p - [width / 2.0, 0.0]) * [squeeze, squeeze] + [cx, y] for p in out]


def auto_title(feats, extent):
    """The best-known, highest summit in the middle half of the map, as it is written on maps."""
    cx, cy = (extent[0] + extent[1]) / 2.0, (extent[2] + extent[3]) / 2.0
    near = []
    for p in (feats or {}).get('peaks', []):
        d = max(abs(p['lon'] - cx) / (extent[1] - extent[0]), abs(p['lat'] - cy) / (extent[3] - extent[2]))
        if p['name'] and d < 0.25:
            near.append((not p['known'], -(p['ele_m'] or 0.0), d, p['name']))
    return min(near)[3] if near else ""


# ---------------------------------------------------------------------------------------------
# Color areas
# ---------------------------------------------------------------------------------------------
def merge_small(lab, min_px, fixed=()):
    """Areas smaller than min_px join the neighbour they share the most edge with (smallest first)."""
    for f in (0.2, 0.5, 1.0):
        for _ in range(4):
            changed = False
            for k in np.unique(lab):
                if k in fixed:
                    continue
                cc, n = nd.label(lab == k)
                sizes, boxes = np.bincount(cc.ravel()), nd.find_objects(cc)
                for q in np.nonzero(sizes[1:] < min_px * f)[0] + 1:
                    s = tuple(slice(max(0, a.start - 1), a.stop + 1) for a in boxes[q - 1])
                    me = cc[s] == q
                    around = lab[s][nd.binary_dilation(me) & ~me]
                    free = around[~np.isin(around, fixed)]
                    around = free if len(free) else around
                    if len(around):
                        lab[s][me] = np.bincount(around).argmax()
                        changed = True
            if not changed:
                break
    return lab


def shared_borders(lab, px_per_mm):
    """Every border between two areas once, smoothed, in mm from the top-left corner (y down)."""
    from shapely.geometry import LineString, MultiLineString
    from shapely.ops import linemerge
    edges = [((c + 1, r), (c + 1, r + 1)) for r, c in np.argwhere(lab[:, 1:] != lab[:, :-1]).tolist()]
    edges += [((c, r + 1), (c + 1, r + 1)) for r, c in np.argwhere(lab[1:] != lab[:-1]).tolist()]
    if not edges:
        return []
    merged = linemerge(MultiLineString(edges)) if len(edges) > 1 else LineString(edges[0])
    out, sig = [], 2.2
    for g in getattr(merged, 'geoms', [merged]):
        p = np.asarray(g.coords, dtype=float)
        if len(p) >= 3 and np.allclose(p[0], p[-1]):
            p = nd.gaussian_filter1d(p[:-1], sig, axis=0, mode='wrap')
            p = np.vstack([p, p[:1]])
        elif len(p) >= 3:
            # mirrored through its end points, which therefore stay put: borders still meet
            n = min(len(p) - 1, 9)
            q = np.vstack([2 * p[0] - p[n:0:-1], p, 2 * p[-1] - p[-2:-n - 2:-1]])
            q = nd.gaussian_filter1d(q, sig, axis=0, mode='nearest')[n:n + len(p)]
            q[0], q[-1] = p[0], p[-1]
            p = q
        out.append(np.asarray(LineString(p).simplify(0.12).coords) / px_per_mm)
    return out


def _sample(arr, bounds, lon, lat, order=1):
    """bounds: [lon0, lon1, lat0, lat1] of the array's pixel edges, first row in the north."""
    h, w = arr.shape
    r = (bounds[3] - lat) / (bounds[3] - bounds[2]) * h - 0.5
    c = (lon - bounds[0]) / (bounds[1] - bounds[0]) * w - 0.5
    return nd.map_coordinates(arr, [r, c], order=order, mode='nearest')


def hillshade(d, mpp):
    """Light from the north-west, 45 degrees high. Gentle country is exaggerated so its hills still show."""
    gy, gx = np.gradient(d, mpp)
    slope = np.hypot(gx, gy)
    p80 = float(np.percentile(slope, 80))
    z = float(np.clip(np.tan(np.radians(25.0)) / p80, 1.0, 6.0)) if p80 > 1e-4 else 1.0
    s = np.sqrt(0.5)
    return (z * (-gx * -s + gy * s) * s + s) / np.sqrt(1.0 + (z * slope) ** 2), slope


class _Grid:
    """The map frame as a pixel grid, and conversions between pixels, sheet mm and lon/lat."""

    def __init__(self, extent, pw, ph, frame):
        self.extent, self.pw, self.ph, self.frame = extent, pw, ph, frame
        x0, y0, x1, y1 = frame
        self.ppm = min(GRID_PX_PER_MM, MAX_GRID_PX / max(x1 - x0, y1 - y0))
        self.w, self.h = int(round((x1 - x0) * self.ppm)), int(round((y1 - y0) * self.ppm))
        self.m_per_mm = width_km(extent) * 1000.0 / pw
        self.mpp = self.m_per_mm / self.ppm
        xs = x0 + (np.arange(self.w) + 0.5) / self.ppm
        ys = y1 - (np.arange(self.h) + 0.5) / self.ppm
        lon = extent[0] + xs / pw * (extent[1] - extent[0])
        lat = extent[2] + ys / ph * (extent[3] - extent[2])
        self.lon, self.lat = np.meshgrid(lon, lat)

    def to_mm(self, lonlat):
        p = np.asarray(lonlat, dtype=float)
        e = self.extent
        return np.column_stack([(p[:, 0] - e[0]) / (e[1] - e[0]) * self.pw, (p[:, 1] - e[2]) / (e[3] - e[2]) * self.ph])

    def index(self, mm):
        mm = np.atleast_2d(mm)
        return (np.clip(((self.frame[3] - mm[:, 1]) * self.ppm).astype(int), 0, self.h - 1),
                np.clip(((mm[:, 0] - self.frame[0]) * self.ppm).astype(int), 0, self.w - 1))

    def burn(self, areas):
        """Mask of the grid cells covered by polygons given as {'rings', 'holes'} in lon/lat."""
        from PIL import Image, ImageDraw
        out = np.zeros((self.h, self.w), bool)
        for a in areas:
            im = Image.new('1', (self.w, self.h))
            d = ImageDraw.Draw(im)
            for rs, fill in ((a['rings'], 1), (a.get('holes') or [], 0)):
                for ring in rs:
                    p = self.to_mm(ring)
                    d.polygon([((x - self.frame[0]) * self.ppm, (self.frame[3] - y) * self.ppm) for x, y in p], fill=fill)
            out |= np.asarray(im)
        return out


def color_areas(grid, dem_m, dem_extent, cover, cover_extent, feats, min_mm2=7.0, max_colors=8):
    """Grid of zone numbers plus the shading and smoothed elevation used elsewhere."""
    a, ppm = float(min_mm2), grid.ppm
    dem = np.where(np.isfinite(dem_m), dem_m, np.nanmin(dem_m)).astype(np.float32)
    D = _sample(dem, dem_extent, grid.lon, grid.lat)
    d = nd.gaussian_filter(D, 0.32 * ppm)
    hs, slope = hillshade(d, grid.mpp)
    C = _sample(cover, cover_extent, grid.lon, grid.lat, order=0)
    wall = np.clip((nd.gaussian_filter(slope, 0.5 * ppm) - CLIFF_SLOPE[0]) / (CLIFF_SLOPE[1] - CLIFF_SLOPE[0]), 0, 1)
    trees, grass = np.isin(C, (10, 20, 95)) * (1.0 - wall), np.isin(C, (30, 40, 90, 100))
    # flat meadows are green; thin grass on steep ground is mostly bare rock with specks of green
    grass = grass * np.where(slope < 0.27, 0.56, 0.45)
    green = nd.gaussian_filter(trees * 1.0 + grass + (C == 50) * 0.5 + (C == 80) * 0.5, 0.75 * ppm) > 0.52
    green = merge_small(green.astype(np.int64), a * 3 * ppm ** 2).astype(bool)
    h = nd.gaussian_filter(hs, 0.3 * ppm)
    level = (h < SHADE_BELOW).astype(np.int64) + (h < DEEP_BELOW)
    lab = np.where(green, FOREST, ROCK) + level
    if max_colors < 8:
        lab[lab == FOREST_DEEP] = FOREST_SHADE
    if max_colors < 7:
        lab[lab == ROCK_DEEP] = ROCK_SHADE

    ice = grid.burn(feats['glacier']) if feats else C == 70
    wet = grid.burn(feats['water']) if feats else np.zeros_like(green)
    # sea, and lakes when OpenStreetMap is unavailable: flat patches that the land cover calls water
    cc, n = nd.label(((C == 80) | ((C == 0) & (D < 1.0))) & ~wet)
    if n:
        size = np.bincount(cc.ravel(), minlength=n + 1)
        steep = nd.mean(np.degrees(np.arctan(slope)), cc, np.arange(n + 1))
        need = (400 if feats else 6) * ppm ** 2          # with OpenStreetMap only the sea is still missing
        wet |= ((size > need) & (steep < WATER_MAX_SLOPE_DEG) & (np.arange(n + 1) > 0))[cc]
    for mask, zone, least in ((ice, GLACIER, a), (wet, WATER, MIN_WATER_MM2)):
        if mask.any():
            mask = nd.gaussian_filter(mask.astype(np.float32), 0.12 * ppm) > 0.45
            cc, n = nd.label(mask)
            lab[mask & (np.bincount(cc.ravel())[cc] >= least * ppm ** 2)] = zone
    lab = merge_small(lab, a * ppm ** 2, fixed=(WATER, GLACIER))
    n_green, n_trees = np.count_nonzero(green), np.count_nonzero(green & (trees > 0.5))
    return {'lab': lab, 'hs': hs, 'slope': slope, 'dem': D, 'woods': n_trees >= 0.5 * n_green}


def zone_name(zone, areas):
    n = ZONES[zone]
    return n if areas['woods'] else n.replace("Forest", "Grass")


# ---------------------------------------------------------------------------------------------
# Lettering
# ---------------------------------------------------------------------------------------------
def _box(b, pad):
    from shapely.geometry import box
    return box(b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad)


def place_labels(grid, areas, feats, line_mm, k, choices=None, max_peaks=8, max_waters=6):
    """Named peaks (triangle, name, feet) and lakes, rivers and glaciers.
    choices: {key: True / False} set by the user; a name without a choice is placed if it is important enough and
    there is room. Returns (strokes, shapely shapes to keep clear, names), names being every name on the map as
    {'key', 'name', 'kind', 'feet', 'placed'}, most important first."""
    from shapely.geometry import Point, LineString, Polygon, box
    from shapely.ops import linemerge, unary_union
    choices = choices or {}
    strokes, keep, names = [], [], []
    frame = box(*grid.frame)
    inside = frame.buffer(-1.0)
    _, _, cap, small = caps(line_mm, k)

    def free(shapes):
        return all(inside.contains(s) and all(not s.intersects(t) for t in keep) for s in shapes)

    def chosen_first(entries):
        """The user's own picks get their place before the automatic ones."""
        return sorted(entries, key=lambda e: choices.get(e['key']) is not True)

    # peaks: well-known ones first, then by height
    peaks, r = {}, max(2, int(round(60.0 / grid.mpp)))
    for p in feats['peaks']:
        x, y = grid.to_mm([[p['lon'], p['lat']]])[0]
        if not p['name'] or not inside.contains(Point(x, y)):
            continue
        i, j = grid.index([x, y])
        top = p['ele_m'] or float(areas['dem'][max(0, i[0] - r):i[0] + r + 1, max(0, j[0] - r):j[0] + r + 1].max())
        e = {'key': 'peak:' + p['name'], 'name': p['name'], 'kind': 'peak', 'feet': int(round(top * 3.28084)),
             'placed': False, 'at': (x, y), 'rank': (not p['known'], -top)}
        if e['key'] not in peaks or e['rank'] < peaks[e['key']]['rank']:
            peaks[e['key']] = e
    peaks = sorted(peaks.values(), key=lambda e: e['rank'])
    names += peaks
    spots = []
    for e in chosen_first(peaks):
        want, (x, y) = choices.get(e['key']), e['at']
        if want is False or (want is None and (len(spots) >= max_peaks or any(
                np.hypot(x - u, y - v) < 14.0 * k for u, v in spots))):
            continue
        dot = Point(x, y).buffer(1.6 * k + 0.2)
        ahead = [np.count_nonzero(areas['lab'][grid.index([[x + s * u * k, y] for u in range(2, 24)])] == WATER)
                 for s in (-1, 1)]
        beside = [(x - 2.3 * k, y + 0.3, 'right'), (x + 2.3 * k, y + 0.3, 'left')]
        if ahead[0] > ahead[1]:                          # keep the name off a river if the other side is clear
            beside.reverse()
        above, below = (x, y + 2.6 * k + small + 0.8, 'center'), (x, y - 2.2 * k - cap, 'center')
        for tx, ty, anchor in beside + ([above, below] if want else []):
            t1, b1 = vector_text(e['name'], tx, ty, cap, anchor=anchor)
            t2, b2 = vector_text(str(e['feet']), tx, ty - small - 1.1, small, anchor=anchor)
            if b1 is None or b2 is None:
                break
            shapes = [box(min(b1[0], b2[0]) - 0.5, b2[1] - 0.5, max(b1[2], b2[2]) + 0.5, b1[3] + 0.5), dot]
            if free(shapes):
                tri = np.array([[-1.1, -0.8], [1.1, -0.8], [0.0, 1.2], [-1.1, -0.8]]) * k + [x, y]
                strokes += t1 + t2 + [tri]
                keep += shapes
                spots.append((x, y))
                e['placed'] = True
                break

    # lakes and glaciers by size, rivers by length
    waters = {}

    def offer(name, kind, size, spot, big):
        e = {'key': f"water:{name}", 'name': name, 'kind': kind, 'feet': None, 'placed': False,
             'rank': -size, 'at': spot, 'big': big}
        if e['key'] not in waters or e['rank'] < waters[e['key']]['rank']:
            waters[e['key']] = e

    for kind, group in (('lake', feats['water']), ('glacier', feats['glacier'])):
        for a in group:
            if a['name']:
                g = unary_union([Polygon(grid.to_mm(q)).buffer(0) for q in a['rings']]).intersection(frame)
                if g.area > 0.5:
                    offer(a['name'], kind, g.area ** 0.5 * 2.0, g.representative_point(), g.area > 5.0)
    named = {}
    for v in feats['rivers']:
        if v['name']:
            named.setdefault(v['name'], []).append(LineString(grid.to_mm(v['line'])))
    for name, ls in named.items():
        g = unary_union(ls).intersection(frame)
        g = linemerge(g) if g.geom_type == 'MultiLineString' else g
        if g.length > 5.0:
            lines = [q for q in getattr(g, 'geoms', [g]) if q.geom_type == 'LineString']
            if lines:
                offer(name, 'river', g.length * 0.4, max(lines, key=lambda q: q.length), g.length > 25.0)
    waters = sorted(waters.values(), key=lambda e: e['rank'])
    names += waters
    done = 0
    for e in chosen_first(waters):
        want, g = choices.get(e['key']), e['at']
        if want is False or (want is None and (done >= max_waters or not e['big'])):
            continue
        if g.geom_type == 'Point':
            pts, shifts = [g], (-0.5 * small, 3.0, -3.0 - small) + ((6.0, -6.0 - small) if want else ())
        else:
            pts = [g.interpolate(f, normalized=True)
                   for f in (0.5, 0.35, 0.65, 0.2, 0.8) + ((0.1, 0.9, 0.28, 0.42, 0.58, 0.72) if want else ())]
            shifts = (1.8, -1.8 - small)
        for p, dy in [(p, dy) for p in pts for dy in shifts]:
            t, b = vector_text(e['name'], p.x, p.y + dy, small, anchor='center')
            if b and free([_box(b, 0.5)]):
                strokes += t
                keep.append(_box(b, 0.5))
                e['placed'] = True
                done += 1
                break
    return strokes, keep, [{q: e[q] for q in ('key', 'name', 'kind', 'feet', 'placed')} for e in names]


def number_areas(grid, lab, keep, zones, line_mm, k):
    """A small number in the roomiest spot of every area wide enough for one.
    Returns (strokes, spots [(x, y, radius)] to clear of contour lines behind the numbers)."""
    from shapely.geometry import Point
    from shapely.strtree import STRtree
    cap = max(1.5, 3.0 * line_mm, 1.5 * k)
    room = cap * 0.95 + 0.6
    tree = STRtree(keep) if keep else None
    strokes, spots = [], []
    for z, n in zones.items():
        cc, _ = nd.label(lab == z)
        for q, s in enumerate(nd.find_objects(cc), 1):
            dist = nd.distance_transform_edt(np.pad(cc[s] == q, 1))
            i, j = np.unravel_index(dist.argmax(), dist.shape)
            if dist[i, j] / grid.ppm < room:
                continue
            x = grid.frame[0] + (s[1].start + j - 0.5) / grid.ppm
            y = grid.frame[3] - (s[0].start + i - 0.5) / grid.ppm
            spot = Point(x, y).buffer(0.75 * cap)
            if tree is not None and len(tree.query(spot, predicate='intersects')):
                continue
            strokes += vector_text(str(n), x, y - cap / 2.0, cap, anchor='center')[0]
            spots.append((x, y, 0.75 * cap))
    return strokes, spots


def _dense(p, step):
    """The polyline with a point at least every 'step' mm, without repeated points."""
    p = np.asarray(p, dtype=float)
    d = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    new = np.concatenate([[True], np.diff(d) > 1e-9])
    p, d = p[new], d[new]
    if len(p) < 2:
        return p
    at = np.union1d(d, np.linspace(0.0, d[-1], int(np.ceil(d[-1] / step)) + 1))
    return np.column_stack([np.interp(at, d, p[:, 0]), np.interp(at, d, p[:, 1])])


def _pieces(line, clear, inside=None, shortest=0.8):
    """line minus the prepared 'clear' shape, as arrays."""
    from shapely.geometry import LineString
    if len(line) < 2:
        return []
    g = LineString(line)
    if inside is not None:
        g = g.intersection(inside)
    if clear is not None:
        g = g.difference(clear)
    return [np.asarray(q.coords) for q in getattr(g, 'geoms', [g])
            if q.geom_type == 'LineString' and q.length >= shortest]


def trim_segments(segments, grid, areas, clear, interval_ft):
    """Cuts the other map strokes to the frame. Contours are also kept clear of the lettering and thinned
    out on steep ground (see CONTOUR_GAP_MM)."""
    from shapely.geometry import box
    frame, fr = box(*grid.frame), PaperFrame(grid.extent, grid.pw, grid.ph, False, 'Earth')
    gap = interval_ft * 0.3048 / np.maximum(nd.gaussian_filter(areas['slope'], 0.6 * grid.ppm), 1e-6) / grid.m_per_mm
    skip = np.clip(np.ceil(np.log2(CONTOUR_GAP_MM / gap)), 0, 5).astype(int)      # keep every 2 ** skip-th line
    out = []
    for s in segments:
        mm = grid.to_mm(s['seg'])
        contour = s.get('layer') == 'contours'
        runs = [mm]
        if contour and len(mm) > 1:
            mm = _dense(mm, 0.5)
            if len(mm) < 2:
                continue
            number = int(round(s['level'] / interval_ft))
            ok = number % (2 ** skip[grid.index(mm)]) == 0
            ok = nd.binary_opening(nd.binary_closing(ok, iterations=8), iterations=6)      # no crumbs
            runs = [mm[r[0]] for r in nd.find_objects(nd.label(ok)[0]) if r[0].stop - r[0].start >= 4]
        for run in runs:
            for piece in _pieces(run, clear if contour else None, frame, 2.5 if contour else 0.05):
                out.append(dict(s, seg=fr.to_data(piece)))
    return out


# ---------------------------------------------------------------------------------------------
# The whole template
# ---------------------------------------------------------------------------------------------
def build(segments, dem_m, dem_extent, cover, cover_extent, feats, extent, pw, ph, opts):
    """opts: pen, line_mm (color boundaries), text_pen, text_mm (lettering, frame and furniture),
    colors (6-8), min_mm2, numbers, mixes {zone: mix}, show_title, title
    ('' = automatic), interval_ft, labels {name key: True / False} (see place_labels), furniture (see _Furniture).
    segments: the strokes drawn so far (contours...). feats None = OpenStreetMap was unavailable.
    Returns (the segments to plot, info). info feeds the painted preview and the color reference, which also show
    the area numbers and the palette; those are never plotted."""
    from shapely.geometry import LineString
    from shapely.ops import unary_union
    line_mm = float(opts.get('line_mm', 0.5))
    text_pen, text_mm = opts.get('text_pen', opts['pen']), float(opts.get('text_mm', line_mm))
    mixes = {**MIXES, **(opts.get('mixes') or {})}
    title = (opts.get('title') or auto_title(feats, extent)) if opts.get('show_title', True) else ""
    title = title[:1].upper() + title[1:]                 # sentence case; names keep their own capitals

    furniture = _Furniture(opts.get('furniture'), sheet_scale(pw, ph))
    page = page_layout(pw, ph, text_mm, bool(title), furniture.above, furniture.strip)
    grid = _Grid(extent, pw, ph, page['frame'])
    areas = color_areas(grid, dem_m, dem_extent, cover, cover_extent, feats, opts.get('min_mm2', 7.0),
                        opts.get('colors', 8))
    # streams too narrow to be an area are painted as a line, so they need the water box as well
    used = [z for z in ZONES if (areas['lab'] == z).any() or (z == WATER and feats and feats['rivers'])]
    k = page['k']
    lab = areas['lab']
    grid_frame = grid.frame
    number = {z: i for i, z in enumerate(used, 1)}

    label_strokes, keep, names = place_labels(grid, areas, feats, text_mm, k, opts.get('labels')) if feats \
        else ([], [], [])
    numbers, spots = number_areas(grid, lab, keep, number, line_mm, k) if opts.get('numbers', True) else ([], [])
    clear = unary_union(keep) if keep else None

    from shapely.geometry import box
    inside = box(*grid_frame)
    lines, streams = [], []
    for b in shared_borders(lab, grid.ppm):
        lines += _pieces(np.column_stack([grid_frame[0] + b[:, 0], grid_frame[3] - b[:, 1]]), clear, None, 0.3)
    wet = nd.binary_dilation(lab == WATER, iterations=2)
    for v in (feats['rivers'] if feats else []):
        for p in _pieces(grid.to_mm(v['line']), None, inside):
            p = _dense(p, 0.3)
            dry = ~wet[grid.index(p)]                       # inside a wide river or lake the banks are enough
            for r in nd.find_objects(nd.label(dry)[0]):
                if r[0].stop - r[0].start >= 4:
                    run = np.asarray(LineString(p[r[0]]).simplify(0.05).coords)
                    streams.append(run)
                    lines += _pieces(run, clear, None, 0.6)
    x0, y0, x1, y1 = grid_frame
    label_strokes.append(np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]))

    cap_name, cap_num, _, _ = caps(line_mm, k)
    if title:
        label_strokes += spaced_text(title, pw / 2.0, page['title'], title_cap(text_mm, k), x1 - x0)

    pal = palette_layout(pw, k, [mixes[z] for z in used], line_mm)
    samples, palette = [], spaced_text("COLOR PALETTE", pw / 2.0, pal['heading'], cap_name, x1 - x0)
    for z, (x, y, w, h) in zip(used, pal['boxes']):
        samples.append((z, (x, y, x + w, y + h)))
        palette.append(np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]]))
        base = y - 1.2 * k - cap_num
        palette += vector_text(str(number[z]), x + w / 2.0, base, cap_num, anchor='center')[0]
        for i, text in enumerate(mix_lines(mixes[z]), 1):
            palette += vector_text(text, x + w / 2.0, base - i * 1.75 * cap_name, cap_name, anchor='center')[0]

    names_used = [n for n, wash_ in WASHES.items() if any(z in used for z in wash_[0])]
    bars = blends_layout(pw, k, names_used, -pal['height'], line_mm)
    palette += spaced_text("BLENDS", pw / 2.0, bars['heading'], cap_name, x1 - x0)
    blends = []
    for name, (x, y, w, h) in zip(names_used, bars['boxes']):
        blends.append((name, (x, y, x + w, y + h)))
        palette.append(np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]]))
        base, zones = y - 1.2 * k - cap_num, WASHES[name][0]
        lo, hi = blend_levels(name, used)
        for i, z in enumerate(zones):
            if z in used:
                at = x + w * ((i - lo) / (hi - lo) if len(zones) > 1 and hi > lo else 0.5)
                t, b = vector_text(str(number[z]), at, base, cap_num, anchor='center')
                shift = min(0.0, x + w - b[2])            # the last number stays under its bar
                palette += [p + [shift, 0.0] for p in t]
        for i, text in enumerate(blend_lines(name), 1):
            palette += vector_text(text, x + w / 2.0, base - i * 1.75 * cap_name, cap_name, anchor='center')[0]

    fr = PaperFrame(extent, pw, ph, False, 'Earth')
    out = trim_segments(segments, grid, areas, clear, float(opts['interval_ft']))
    extras = furniture.draw(grid_frame, extent, pw, ph, clear)
    for layer, group, pen in ((OUTLINE_LAYER, lines, opts['pen']), (LABEL_LAYER, label_strokes, text_pen),
                              ('decor', extras, text_pen)):
        out += [{'type': 'border', 'layer': layer, 'seg': fr.to_data(p), 'level': 0, 'pen_id': pen}
                for p in group if len(p) >= 2]
    n_areas = sum(nd.label(lab == z)[1] for z in used)
    info = {'lab': lab.astype(np.uint8), 'hs': areas['hs'].astype(np.float32), 'frame': grid_frame, 'samples': samples,
            'numbers': numbers, 'number_spots': spots, 'palette': palette, 'palette_mm': pal['height'] + bars['height'],
            'blends': blends,
            'title': title, 'names': names, 'streams': streams, 'extent': list(extent), 'pw': pw, 'ph': ph, 'n_areas': n_areas,
            'zones': [(z, number[z], zone_name(z, areas)) for z in used]}
    return out, info


def number_backing(image, info):
    """RGBA copy of a painted() image that is see-through except behind the area numbers: drawn over the map lines,
    it keeps the numbers readable."""
    from PIL import Image, ImageDraw
    H, W = image.shape[:2]
    s = W / info['pw']
    alpha = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(alpha)
    for x, y, r in info['number_spots']:
        d.ellipse([(x - r) * s, (info['ph'] - y - r) * s, (x + r) * s, (info['ph'] - y + r) * s], fill=255)
    return np.dstack([image, np.asarray(alpha)])


def _density(color):
    """Optical density per channel of a paint or mix on white paper. Transparent washes add up in density."""
    c = PAINTS.get(color, color).lstrip('#')
    return np.array([-np.log(max(1, int(c[i:i + 2], 16)) / 255.0) for i in (0, 2, 4)], np.float32)


def wash(name, level, mixes):
    """Density (..., 3) of one of the WASHES. level: 0 = its light color, 1 = the next one, 2 = the darkest; below 0
    the paint is thinned with more water. Between two whole numbers the two colors run together."""
    zones, (light, l_amount), (dark, d_amount), _ = WASHES[name]
    table = np.stack([_density(mix_color(mixes[z])) for z in zones])
    if len(zones) == 1:                                   # one color: from thin to strong
        table = table * np.array([[0.55], [0.95], [1.25]], np.float32)
    level = np.asarray(level, np.float32)
    x = np.clip(level, 0.0, len(table) - 1.0)
    i = np.minimum(x.astype(int), len(table) - 2)
    f = (x - i)[..., None]
    out = table[i] * (1.0 - f) + table[i + 1] * f
    out = out * (1.0 + 0.8 * np.clip(level, -0.6, 0.0))[..., None]
    return (out + _density(light) * (l_amount * np.clip(0.4 - level, 0.0, 1.0))[..., None]
            + _density(dark) * (d_amount * np.clip(level - 0.5, 0.0, 1.5) / 1.5)[..., None])


def _paper_noise(shape, s):
    """Uneven water and pigment, about 1 on average: slow blooms, smaller ones, and the grain of the paper."""
    rng = np.random.default_rng(7)
    out = np.ones(shape, np.float32)
    for mm, amount in ((9.0, 0.08), (2.0, 0.025), (0.15, 0.02)):
        step = max(1, int(mm * s / 3.0))                  # slow variation is made small and enlarged
        small = rng.standard_normal((shape[0] // step + 8, shape[1] // step + 8)).astype(np.float32)
        small = nd.gaussian_filter(small, mm * s / step / 2.0)
        n = nd.zoom(small, step, order=1)[:shape[0], :shape[1]] if step > 1 else small[:shape[0], :shape[1]]
        out += amount * n / max(1e-6, float(n.std()))
    return np.clip(out, 0.6, 1.4)


def _painted_map(lab, hs, mixes, s):
    """Density of the painted map (inside the frame). lab, hs: zones and light at s pixels per mm."""
    blur = nd.gaussian_filter
    families = {name: np.isin(lab, w[0]) for name, w in WASHES.items()}
    # light and shade: mostly the real light, partly the outlined areas so that they stay recognizable
    light = np.interp(blur(hs, 0.35 * s), (0.12, 0.48, 0.70, 0.88), (2.0, 1.05, 0.2, -0.6)).astype(np.float32)
    total, weight = np.zeros(lab.shape + (3,), np.float32), np.zeros(lab.shape, np.float32)
    noise = _paper_noise(lab.shape, s)
    pool = np.zeros(lab.shape, np.float32)                # pigment gathers along the edge of a wash
    for name, mask in families.items():
        if not mask.any():
            continue
        zones = WASHES[name][0]
        inside = nd.distance_transform_edt(np.pad(mask, 1, constant_values=False))[1:-1, 1:-1].astype(np.float32) / s
        if name == 'water':
            level = 2.0 * (1.0 - np.exp(-inside / 2.5))
        elif name == 'glacier':
            level = light + 0.3
        else:
            m = mask.astype(np.float32)
            step = blur(np.where(mask, lab - zones[0], 0).astype(np.float32), 0.45 * s) / np.maximum(blur(m, 0.45 * s), 0.05)
            level = 0.75 * light + 0.25 * step + 0.9 * (noise - 1.0)      # uneven water also shifts the mix
            level = np.minimum(level, float(lab[mask].max() - zones[0]))
        pool += np.where(mask, 0.22 * np.exp(-inside / 0.3), 0.0)
        # forest and rock run into each other a little; water and ice keep a crisp edge
        w = blur(mask.astype(np.float32), (0.45 if name in ('forest', 'rock') else 0.07) * s)
        total += wash(name, level, mixes) * w[..., None]
        weight += w
    return total / np.maximum(weight, 1e-3)[..., None] * (noise + pool)[..., None]


def painted(info, mixes=None, paper='#FFFFFF', px_per_mm=5.0, max_px=2400, palette=False):
    """The sheet as it might look painted: RGB uint8, whole page, first row at the top.
    palette: extend the page downward with the palette, for the color reference."""
    from PIL import Image, ImageDraw
    pw, ph = info['pw'], info['ph']
    s = min(px_per_mm, max_px / max(pw, ph))
    W, H = int(round(pw * s)), int(round((ph + (info['palette_mm'] if palette else 0.0)) * s))

    def px(x0, y0, x1, y1):
        return slice(int(round((ph - y1) * s)), int(round((ph - y0) * s))), slice(int(round(x0 * s)), int(round(x1 * s)))

    mixes = {**MIXES, **(mixes or {})}
    density = np.zeros((H, W, 3), np.float32)
    a = px(*info['frame'])
    size = (a[1].stop - a[1].start, a[0].stop - a[0].start)
    zone = Image.fromarray(info['lab']).resize(size, Image.NEAREST)
    if info['streams']:
        d = ImageDraw.Draw(zone)
        x0, y1 = info['frame'][0], info['frame'][3]
        for p in info['streams']:
            d.line([((x - x0) * s, (y1 - y) * s) for x, y in p], fill=WATER, width=max(1, int(round(0.8 * s))))
    density[a] = _painted_map(np.asarray(zone).astype(np.int64),
                              np.asarray(Image.fromarray(info['hs']).resize(size, Image.BILINEAR)), mixes, s)
    if palette:
        for z, b in info['samples']:
            q = px(*b)
            n = q[1].stop - q[1].start
            density[q] = _density(mix_color(mixes[z])) * np.linspace(1.5, 0.45, n)[None, :, None]    # strong to watery
        for name, b in info['blends']:
            q = px(*b)
            n = q[1].stop - q[1].start
            density[q] = wash(name, np.linspace(*blend_levels(name, [z for z, _ in info['samples']]), n), mixes)[None]
    base = np.array([int(paper.lstrip('#')[i:i + 2], 16) / 255.0 for i in (0, 2, 4)], np.float32)
    return (np.clip(base * np.exp(-density), 0, 1) * 255.0 + 0.5).astype(np.uint8)
