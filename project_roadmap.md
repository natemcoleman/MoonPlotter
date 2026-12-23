# project_roadmap.md

_Last updated: 25 Nov 2026_

> Bugs and backlog only. Current state, next steps and pending physical tests live in the Obsidian vault
> (`STATUS.md` / `LOG.md`, paths in `AGENTS.md`); finished work is in `git log`.

## Pending Bugs/Issues
- **Exit code 0xC0000005** seen twice when the app closed right after a G-code export. Needs the owner's
  description of what happened before it can be investigated.
- **City downloads are slow when Overpass is busy.** D.C. took about 5 minutes, Paris about 10, with many
  HTTP 502 retries. They're resumable and only needed once per city. The backup Overpass servers
  (kumi.systems, private.coffee) weren't answering in Nov 2026.
- City maps: where a road runs exactly along the city limit, clipping leaves it as short dashes (visible
  on D.C.'s north-east edge). A possible fix is to keep roads within a few metres outside the boundary.
- **Slow start-up (30–45 s): fix written 25 Nov, not yet tried in the app.** geopandas and the Natural
  Earth borders now load in a background thread after the window opens (`CE.load_borders()`,
  `_BordersLoad` in `main.py`), and the cache path is absolute. The console prints "Window ready … s" and
  "Borders ready … s". Remove this item once the owner confirms the faster start-up; if the window is
  still slow, the remaining time is elsewhere (PyQt6, matplotlib, rasterio imports or the Earth colour map).
- Tool-load pauses happen at different heights (first pen at the lift height, later tools at Z25). This
  is harmless with fixed-height holders but inconsistent.
- Layered cut-outs:
  - lake bowls need one sheet per layer;
  - region clipping is ignored;
  - circle mode is unsupported;
  - the map must fit inside the sheet with about 10 mm to spare.
- The Solar System diagram is laid out for landscape only.
- SVG import: vpype takes a layer's number from the first digit in its Inkscape name, so layers named after pens
  ("Thick Blue G2", "Thick Red G2") all merge into layer 2. Starting each name with its own number avoids it.
- Tile designs: solid gel-ink fill hasn't been plotted yet (smearing and paper wrinkling unknown).
- Pane visibility isn't remembered between sessions.
- Time estimate: the per-stroke Z cost assumes lift and drop happen at `Z_MAX_FEED`. Recheck it against a
  real plot after calibration.

## Future Features (Backlog)
**High**
- Registration or corner marks for tiled pages, plus an alignment guide.
- An "equal area per layer" option for layered cut-outs, as an alternative to even height steps.

**Medium**
- City maps: building outlines or water hatching; preset road-type/pen combinations; a circle crop.
- Hatch fills for imported SVG shapes (fills are currently ignored).
- An in-app "Add ski resort / lake" dialog: OSM name lookup and depth entry.
- Per-height card colours for layered cut-outs (the checkbox exists; this needs more card colours).
- Real Jenny and Jackson Lake survey rasters (request the NPS data cited in Larsen et al. 2016). Plug
  them in via `kind: 'survey'` in `config.LAKES`.

**Low**
- A portrait layout for the Solar System diagram.
- One-click poster presets, for example navy paper + diagram + white pens.
- Remember pane visibility.
- Screenshots of the other new features in `docs/` (layered cut-outs, Solar System diagram, calibration dialog).
