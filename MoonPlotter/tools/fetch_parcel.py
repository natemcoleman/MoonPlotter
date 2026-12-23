"""Saves one county parcel's outline as projects/<name>.property.json, for the Property boundary overlay.

Run from the MoonPlotter/ folder:

    python tools/fetch_parcel.py "My ranch" LAT LON LAYER_URL

LAT LON is any point inside the parcel (decimal degrees, west negative). LAYER_URL is the county's public
ArcGIS parcel layer; it ends in /FeatureServer/<number> or /MapServer/<number>. Only the outline is
requested, never the owner or tax fields.
"""
import json
import os
import sys
import time
import urllib.parse

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP_DIR)

from net import fetch_bytes               # noqa: E402
from property_lines import SUFFIX         # noqa: E402

PROJECTS_DIR = os.path.join(APP_DIR, "projects")


def parcel_url(layer_url, lat, lon):
    return layer_url.rstrip('/') + "/query?" + urllib.parse.urlencode({
        'f': 'json', 'geometry': f"{lon},{lat}", 'geometryType': 'esriGeometryPoint', 'inSR': 4326,
        'spatialRel': 'esriSpatialRelIntersects', 'outSR': 4326, 'returnGeometry': 'true'})


def parse(reply):
    """ArcGIS query reply -> the parcel's rings. Raises ValueError unless exactly one parcel was found."""
    if 'error' in reply:
        raise ValueError(f"The server answered: {reply['error'].get('message') or reply['error']}")
    feats = reply.get('features') or []
    if len(feats) != 1:
        raise ValueError(f"{len(feats)} parcels at that point; pick a point well inside the one you want.")
    return feats[0]['geometry']['rings']


def main(name, lat, lon, layer_url):
    rings = parse(json.loads(fetch_bytes(parcel_url(layer_url, float(lat), float(lon))).decode('utf-8')))
    slug = "".join(c.lower() if c.isalnum() else "_" for c in name).strip("_")
    os.makedirs(PROJECTS_DIR, exist_ok=True)
    path = os.path.join(PROJECTS_DIR, slug + SUFFIX)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'name': name, 'source': layer_url, 'downloaded': time.strftime("%Y-%m-%d"), 'rings': rings},
                  f, indent=1)
    print(f"Saved {path} ({sum(len(r) for r in rings)} points).")


if __name__ == '__main__':
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    main(*sys.argv[1:])
