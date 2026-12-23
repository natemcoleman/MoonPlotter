"""Property boundaries (county parcel outlines) drawn over Earth maps.

Each boundary is a small JSON file, <anything>.property.json, in the projects/ folder (git-ignored, because
it says where somebody's land is):

    {"name": "My ranch", "source": "...", "downloaded": "2026-12-22",
     "rings": [[[lon, lat], [lon, lat], ...], ...]}          WGS84 degrees, one list per ring

tools/fetch_parcel.py writes one from a county's ArcGIS parcel layer. No Qt.
"""
import glob
import json
import os

import numpy as np

SUFFIX = ".property.json"


def load_all(folder):
    """Every readable boundary file in `folder`, as [{'name', 'rings' (n x 2 arrays), ...}], sorted by name."""
    out = []
    for path in glob.glob(os.path.join(folder, "*" + SUFFIX)):
        try:
            with open(path, encoding='utf-8') as f:
                d = json.load(f)
            rings = [np.asarray(r, dtype=float) for r in d['rings']]
            if not rings or any(r.ndim != 2 or r.shape[1] != 2 or len(r) < 4 for r in rings):
                raise ValueError("each ring needs at least 4 [lon, lat] points")
            out.append({**d, 'name': str(d['name']), 'rings': rings})
        except Exception as e:
            print(f"Skipped property file {os.path.basename(path)}: {e}")
    return sorted(out, key=lambda p: p['name'].lower())


def in_view(props, extent):
    """The properties whose bounding box overlaps extent (lon_min, lon_max, lat_min, lat_max)."""
    if not extent:
        return []
    lon0, lon1, lat0, lat1 = extent
    out = []
    for p in props:
        pts = np.vstack(p['rings'])
        (x0, y0), (x1, y1) = pts.min(axis=0), pts.max(axis=0)
        if x0 <= lon1 and x1 >= lon0 and y0 <= lat1 and y1 >= lat0:
            out.append(p)
    return out


def segments(props, extent, pen_id):
    """Plot strokes (lon/lat) of the boundaries, clipped to the view. A ring wholly in view is one stroke."""
    from shapely.geometry import LineString, box
    from shapely.ops import linemerge
    lon0, lon1, lat0, lat1 = extent
    view = box(lon0, lat0, lon1, lat1)
    out = []
    for p in props:
        for ring in p['rings']:
            if not np.array_equal(ring[0], ring[-1]):
                ring = np.vstack([ring, ring[:1]])
            line = LineString(ring)
            if not view.contains(line):
                line = line.intersection(view)
                if line.geom_type == 'MultiLineString':
                    line = linemerge(line)             # rejoin the piece split at the ring's start point
            for g in getattr(line, 'geoms', [line]):
                if g.geom_type == 'LineString' and len(g.coords) >= 2:
                    out.append({'type': 'property', 'layer': 'property', 'seg': np.asarray(g.coords), 'level': 0,
                                'pen_id': pen_id})
    return out
