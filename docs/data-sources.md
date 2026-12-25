# Data sources

The app reads two kinds of raster for each body:

- an **elevation model (DEM)**, used for contours, hillshade and hachures,
- a **colour map**, used for colour fills and the source-map picture.

There are **global** files, which the app always needs, and **regional** files, which are sharper data
for small areas that you fetch or import while using the app.

## Global files

All global files go in the `MoonPlotter/` app folder. File names are set in `DATA_FILES` in `config.py`.
Global files must be plain latitude/longitude grids covering the whole body (180°W–180°E, 90°N–90°S),
with north up.

| Body | Role | File name | In the repo? | Where to get it |
|---|---|---|---|---|
| Earth | Elevation (metres, land and sea floor) | `BE_dem_v2.tif` | **No** | NOAA [ETOPO 2022](https://www.ncei.noaa.gov/products/etopo-global-relief-model), 60 arc-second **ice surface** GeoTIFF (`ETOPO_2022_v1_60s_N90W180_surface.tif`). Rename it, or point `config.py` at it. |
| Earth | Colour | `earth_color.tif` | Yes (reduced size) | Any global colour mosaic. For more detail use NASA [Blue Marble Next Generation](https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/) at 21600 × 10800. |
| Moon | Elevation (kilometres) | `ldem_16.tif` | Yes | NASA SVS [CGI Moon Kit](https://svs.gsfc.nasa.gov/4720) (`ldem_16.tif`, 5760 × 2880) |
| Moon | Colour | `lroc_color_16bit_srgb_4k.tif` | Yes | NASA SVS [CGI Moon Kit](https://svs.gsfc.nasa.gov/4720). The 8k and 16k versions also work: change the name in `config.py`. |
| Mars | Elevation (metres) | `Mars_MGS_MOLA_DEM_mosaic_global_463m.tif` | **No** (about 2 GB) | USGS Astrogeology: the URL is in `config.py` |
| Mars | Colour | `Mars_Viking_ClrMosaic_global_925m.tif` | **No** (about 760 MB) | USGS Astrogeology: the URL is in `config.py` |

Notes:

- Elevation units are set by the `'multiplier'` (to feet) for each body in `config.py`:
  - `3.28084` for metres,
  - `3280.84` for the Moon kit's kilometres.

  If you swap in a different DEM, set the multiplier to match its units.
- **Mars** stays disabled under **Source** until at least one of its files exists.
- If the Earth DEM is missing, selecting Earth (or drawing an Earth map) shows a message with the
  download link and where to put the file. Lake Tahoe and fetched regional elevation still work without
  it.
- `tahoe_lake_wgs84.tif` (in the repo) is a 10 m Lake Tahoe bathymetry model. It is used when you choose
  **Clip to region › Lake Tahoe (High-Res Bathymetry)**. `tools/make_tahoe.py` shows how it was built.
  Other lakes are described in [Lakes](#lakes).
- Country and state borders come from [Natural Earth](https://www.naturalearthdata.com/). The first time
  the app starts (with `geopandas` installed and an internet connection) it downloads two small zips into
  `MoonPlotter/natural_earth/`; after that it loads them from disk, so starts are faster and work offline.
  If that first download fails, selecting Earth explains what happened. To set up by hand, save
  [ne_110m_admin_0_countries.zip](https://naturalearth.s3.amazonaws.com/110m_cultural/ne_110m_admin_0_countries.zip)
  and
  [ne_110m_admin_1_states_provinces.zip](https://naturalearth.s3.amazonaws.com/110m_cultural/ne_110m_admin_1_states_provinces.zip)
  (still zipped, names unchanged) in that folder.

## One-time setup checklist (after cloning)

Everything the app needs that is not in the repository, and how it gets it:

| What | Needed for | How you get it |
|---|---|---|
| Python packages | everything | `pip install -r requirements.txt` |
| Natural Earth borders (`natural_earth/`) | Earth borders, **Clip to region** | Downloaded automatically on first start (see above) |
| Earth elevation `BE_dem_v2.tif` | Earth maps | Manual download (table above); selecting Earth without it shows the link |
| Mars files | Mars | Manual download (table above); Mars stays disabled until they exist |
| Lake shorelines (`lakes/*.json`) | **Clip to region › Lakes** (Jenny, Jackson) | In the repo; the modelled lake-bed `.tif` is built on first use (see [Lakes](#lakes)) |
| Ski resort runs and lifts (`ski_resorts/*.json`) | **Clip to region › Ski resorts** | In the repo. If a file is deleted, it is downloaded again from OpenStreetMap the next time you pick that resort (see [Ski resorts](#ski-resorts)) |
| Overviews (`<dem>.tif.ovr`) | faster big areas and circle mode (optional) | **Tools › Speed up global elevation (one time)**, or `python MoonPlotter/dem_prep.py`. The app suggests it on the status line when a large global DEM has none. The original `.tif` is not changed. |

Regional data, missions and pens are fetched or created while you use the app.

## Regional data

The global files are coarse: about 1.8 km per pixel for the Earth DEM. For a valley, a crater or a
coastline, get sharper data for just that area:

1. Drag a selection on the source map.
2. Open **Tools › Data sources (sharper regional data)…**.
3. Under **Fetch the current selection**, pick a source, give the area a name, and click **Fetch for
   selection**. Only the pixels inside your window are downloaded.

| Body | Built-in sources |
|---|---|
| Earth | Elevation 30 m: Copernicus GLO-30 (land only) · Elevation 10 m: USGS 3DEP (USA only) · Colour 10 m: Sentinel-2 cloudless 2024 (EOX, global) · Colour ~1 m: USGS orthoimagery / NAIP (USA only) |
| Moon | Elevation 59 m: LOLA + Kaguya merge (60°N–60°S) · Elevation 474 m: LOLA ldem_64 (global) · Colour 16k: LROC (global) |
| Mars | Elevation 200 m: HRSC + MOLA blend (global) |

Fetched files are saved in `MoonPlotter/regions/` as `<name>.tif` plus a `<name>.json` that records
the body, kind, bounds, units and source. From then on, **any selection that lies inside a regional file
uses it automatically** instead of the global file. The status line says when it does. The **Regional
data** tab lists what you have and can delete entries. Fetched areas are capped at 6000 px on the long
side. Fetch the area you'll plot, not a whole country.

Elevation and colour are separate downloads. Fetch one of each for the same area if you use colour fills.

### Importing your own GeoTIFF

**Import GeoTIFF…** copies any georeferenced GeoTIFF into the regions folder. You choose whether it is
elevation or colour, and the elevation units. Projected files, such as UTM, are re-projected to
latitude/longitude. Good sources:

- **USGS 3DEP** 1 m lidar, USA only (the 10 m version is built into **Fetch**):
  [apps.nationalmap.gov/downloader](https://apps.nationalmap.gov/downloader/)
- **GEBCO** (land and ocean depths): [download.gebco.net](https://download.gebco.net/). Draw a box and choose
  GeoTIFF.
- **OpenTopography** (free account): [portal.opentopography.org](https://portal.opentopography.org/)

The **Where to get data** tab in the dialog has the same guidance.

### Downloads behind antivirus or corporate networks

Some security software inspects HTTPS traffic, so Python rejects the certificate ("self-signed
certificate in certificate chain"). When that happens, the app retries with the `truststore` package if
it is installed, then with Windows' own `curl.exe`, then with PowerShell. These use the system
certificate store. If downloads still fail, run `pip install truststore`.

## Lakes

Lakes are listed in `LAKES` in `config.py` and handled by `lakes.py`. Each is plotted from a lake-only
elevation raster (feet, NaN outside the shoreline), contoured every `interval_ft` below `surface_ft`.

| Lake | Kind | Data |
|---|---|---|
| Lake Tahoe | survey | `tahoe_lake_wgs84.tif`, 10 m, in the repo |
| Jenny Lake | modelled | shoreline `lakes/jenny_lake.json` (OpenStreetMap, in the repo); max depth ~73 m and mean ~43 m from Larsen et al. 2016, *Quaternary Science Reviews* (seismic survey) |
| Jackson Lake | modelled | shoreline `lakes/jackson_lake.json` (OpenStreetMap, in the repo, islands included); max depth 134 m at full capacity from Rhea et al. 2005 (USGS-CERC-91344); no published mean, so a mean of 0.45 x max is assumed |

No downloadable depth grid could be found for Jenny or Jackson Lake (surveys exist, such as the National
Park Service raster used by Larsen et al., but they are not published as downloads), so these two beds are
**modelled**: depth
grows smoothly with distance from the shore and is scaled so the deepest point and the average depth match
the published values. The outline and depth range are real; the shape of the bed is an idealisation, not a
survey. The model is built the first time you pick the lake and saved as `lakes/<lake>.tif` (not in the
repo; rebuilt from the shoreline file if deleted). If a shoreline file is missing it is downloaded again
from OpenStreetMap (Overpass API).

To use a real survey instead, save it as a GeoTIFF in feet (EPSG:4326, NaN outside the lake), then in
`LAKES` set the lake's `'kind'` to `'survey'`, `'dem'` to the file name and `'bounds'` to its extent.

## Ski resorts

The **Ski resorts** entries in **Clip to region** overlay ski runs and lifts on the contours. The data
comes from [OpenStreetMap](https://www.openstreetmap.org/) through the
[Overpass API](https://overpass-api.de/):

- runs: ways tagged `piste:type=downhill` (their `piste:difficulty` sets the pen when **Colour runs by
  difficulty** is on),
- lifts: ways tagged `aerialway=*`,
- the resort boundary: the `landuse=winter_sports` area whose name matches the resort. Only runs and
  lifts on or near it are kept, so neighbouring resorts don't leak in.

The three resorts are saved in `MoonPlotter/ski_resorts/` (about 60–220 kB each) and are part of the
repository, so they work offline. If a file is missing, the app downloads it again (it tries
overpass-api.de, then two public mirrors); delete a file to refresh it with newer OSM edits. Resorts are
defined in `RESORTS` in `ski.py`: add one with its name, centre, search radius and a word from its OSM
name.

The first time you choose a resort, the app also fetches **30 m Copernicus elevation** for a box about
three times the size of the resort, so you can pan, zoom out or split the map into pages and stay on
sharp data. It is stored in `regions/` like any other fetched area.

## City road maps

**Subject › City** downloads a city's roads from [OpenStreetMap](https://www.openstreetmap.org/) the first
time you load it. There is nothing to set up beforehand:

- [Nominatim](https://nominatim.openstreetmap.org/) finds the city and its boundary;
- the [Overpass API](https://overpass-api.de/) returns the roads (`highway=*`), water, coastline, rivers and
  canals, railways and parks inside the boundary's bounding box. The box is fetched in parts of about
  60 km², with retries, because the public servers are often busy. Finished parts are kept in
  `cities/_parts/` until the whole city is in, so a failed download picks up where it stopped.

Each city is saved as `MoonPlotter/cities/<name>.npz` (not in git; Washington, D.C. is about 2 MB). Delete the
file to download fresh data. See [City road maps](city-maps.md).

## Watercolor templates

Nothing to install. The first **Draw Map** of a place downloads what the template needs, for the selection plus a
15% border:

| Data | Source | Kept in |
|---|---|---|
| Elevation | USGS 3DEP 10 m in the USA, else Copernicus GLO-30 30 m | `regions/` |
| Forest, rock, water | ESA WorldCover 2021, 10 m | `watercolor/<place>.npz` |
| Lakes, rivers, glaciers, peaks | OpenStreetMap | `watercolor/<place>.json` |

Neither folder is in the repository. Delete a file to download fresh data.

## Licences and credits

| Data | Licence / terms |
|---|---|
| NOAA ETOPO 2022, USGS 3DEP and orthoimagery, NASA SVS, USGS Astrogeology, JPL Horizons | US Government works, public domain. Credit is appreciated. |
| Copernicus GLO-30 DEM | Free to use with attribution: "© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA" |
| ESA WorldCover 2021 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Credit "© ESA WorldCover project / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium" on plots you share. |
| Sentinel-2 cloudless (EOX) | **CC BY-NC-SA 4.0: non-commercial use only.** Credit: "Sentinel-2 cloudless by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2024)". Don't sell plots made with it. |
| GEBCO | Public domain, with attribution to the GEBCO Compilation Group |
| Natural Earth | Public domain |
| OpenStreetMap (ski runs and lifts, lake shorelines, city roads, watercolor templates, water, railways and parks) | [ODbL 1.0](https://www.openstreetmap.org/copyright). Credit "© OpenStreetMap contributors" on plots you share. |

Check each provider's current terms before using plots commercially.
