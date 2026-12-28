# AGENTS.md: handover notes for AI assistants

This file is for an AI agent picking up work on this repository. It covers what the project is, how the
owner likes to work, how the code fits together, what has been done, and what is still open. Read it
before changing anything. The user-facing docs are in `README.md` and `docs/`. The code map and data flow
are in [`docs/development.md`](docs/development.md). **Which file holds which feature** is mapped in
[`docs/architecture.md`](docs/architecture.md). Where everything else lives is listed in section 2 under
**Where state lives**; each fact is kept in one place only.

Last updated: 28 December 2026 (blended watercolor preview).

---

## 1. What the project is

**MoonPlotter** (window title "Topo Plotter Studio, Cartographer Edition") is a PyQt6 desktop app. It
turns topographic data and vector artwork into G-code for the owner's **Creality Ender 3**. The printer
has been converted into:

- a **multi-colour pen plotter**: gel pens, swapped by hand at `M0` pauses;
- a **drag-knife cutter** for paper and cardstock: a 2 mm-shank blade, 30, 45 or 60°.

It can make:

- **Contour and hatch maps** of the Earth, Moon and Mars, from global DEMs or fetched 30 m regional data.
- **Lake bathymetry** (Tahoe from a survey; Jenny and Jackson modelled) and **ski resorts** (OpenStreetMap
  runs and lifts over contours).
- **Solar System** mission trajectory charts (JPL Horizons) and a poster-style **all-planets diagram**.
- **City road maps**: every road of a city from OpenStreetMap, after anvaka/city-roads.
- **Image tracing** and **multi-layer SVG import**.
- **Multi-page (tiled) plots**, **card cut-outs** and **layered cardstock relief maps**. Layered relief
  maps are stacked height bands, cut with the knife and marked with the pen.

Repo: `github.com/natemcoleman/MoonPlotter`. Licence: MIT. Python 3.12 on Windows, in a `.venv` inside
`MoonPlotter/`.

---

## 2. How the owner works (follow these)

- **Keep the repo light.** Avoid heavy dependencies unless absolutely necessary. The current stack is in
  `requirements.txt`; geopandas is optional.
- **Ask before refactoring.** If a feature means restructuring the data pipeline, outline the plan and
  wait before writing code. Anything that changes the G-code that moves the machine (heights, safety
  moves, pauses) also needs the owner's go-ahead first.
- **Commit to `main`** once a change works. Use one descriptive commit per feature batch, authored as
  `natemcoleman <112529346+natemcoleman@users.noreply.github.com>`. **Do not push**; the owner pushes.
- **Test in the real app.** Run it from PyCharm on the owner's Windows machine and check the UI by eye,
  not just the unit tests.
- **Feed rates live in `plotter_pens.json`** (the `feed` per pen), not in code.
- **Data rule:** any data the app needs that isn't in the repo must come with instructions or an in-app
  prompt, so a fresh clone can get it. See the setup checklist in `docs/data-sources.md`.
- **Be accurate.** "Make no mistakes" was an explicit instruction. Check numbers and sources, and say
  clearly when something is modelled or untested.
- End each status report with the owner's **pending physical tests**: the "not yet verified on the
  machine" list in the vault `STATUS.md`.
- **Where state lives** (each fact in one place only):
  - **Current state, next steps, pending physical tests:** the vault `STATUS.md`. **Session history:** the
    vault `LOG.md`. Paths are in the last section of this file. Don't edit STATUS.md's AUTO-SUMMARY part;
    record progress as a LOG.md entry and the owner's local summarizer rewrites it.
  - **Bugs and backlog:** `project_roadmap.md` in the repo root.
  - **Architecture and key decisions:** `project_context.md` in the repo root, plus
    [`docs/architecture.md`](docs/architecture.md) for the feature → file map.
  - **Commit history:** `git log`.
  - When the owner types **"Update state"**: write the LOG.md entry, and update `project_roadmap.md` and
    `project_context.md` only where bugs, backlog items or decisions changed.

### The owner's hardware and materials

- Pens sit in a **rubber-band holder**. It allows upward Z travel, but its zero is fixed by the hardware.
  The **knife drops in and sits at a fixed height**. So tool heights can only be tuned in software (see
  section 5, "Z model").
- Cuts **65 lb cardstock only** (about 0.23 mm thick, no foam board), from sheets of about **150 × 150 mm**.
  **No uncut tabs.**
- Wants a different card colour per height band for layered cut-outs eventually. There aren't enough
  colours yet; the checkbox exists but goes unused.
- Reachable bed is about 197 × 217 mm (`BED_MM` (235, 235) minus `GCODE_OFFSET_MM` (38, 18)).

---

## 3. Environment and workflow notes

- **Running:** open `MoonPlotter/main.py` in PyCharm and use **Run › Current File**. The window takes
  **30 to 45 s** to appear: importing `workers` → `contour_engine` loads geopandas and the Natural Earth
  borders.
- **Tests:** run `python tests/test_engines.py` from `MoonPlotter/` (62 tests, all passing). They need the
  full stack (PyQt6, vpype, rasterio, shapely). Running from `tests/` creates
  a stray `tests/natural_earth/` folder (a known issue in `project_roadmap.md`); delete it, don't commit it.
- **Line endings:** `.py` files use **CRLF**. Keep them CRLF when editing. Markdown docs are LF.
- **PyCharm auto-adds new files to git.** Temporary scripts and test outputs you create (for example
  `_something.py`) get staged automatically. Run `git rm --cached` and delete them before committing.
- **Never commit:** `machine_settings.json`, `plotter_pens.json`, `favorites.json` or
  `recent_projects.json` (personal, already in `.gitignore`), or `*.tif`, `*.ovr`, `regions/`,
  `natural_earth/` (data). Email settings live in `~/.moonplotter/email.json`, outside the repo: keep it so.
- **Agent tooling seen so far:** the owner's files are reachable through a device bridge. Its Linux shell
  has **no network and no PyQt6/vpype/rasterio**, so app code can only be exercised on Windows, through
  PyCharm. The Linux shell has numpy and matplotlib but no shapely or scipy; it is fine for git, grep and
  small checks. PyCharm can only be clicked, not typed into. To run a scratch script, put it in
  `MoonPlotter/` (the PyCharm project root; the repository root isn't in its tree), double-click it in the
  project tree, then use the main menu (☰) **Run › Run…** and pick it. PyCharm popups ignore a click until
  the pointer has hovered over the item, so move the mouse there first. The run-configuration drop-down
  in the title bar is covered by the "Claude is using your computer" banner. A script can write its
  output to a file you then read from the Linux shell. The app window itself accepts typing.
- **device_commit_files sometimes writes an older copy.** Check the md5 after every commit and commit
  again (with `force`) if it differs. Convert `.py` files back to CRLF after committing them.
- **Network fetches** (Overpass, Copernicus, JPL Horizons, Natural Earth) work from the owner's machine
  only.

---

## 4. Architecture in brief

Read `docs/development.md` for the module table, the segment format and the render and export data flow.
Key points:

- **Everything drawable is a list of segment dicts**: `{'type', 'layer', 'seg' (n×2 array), 'level',
  'pen_id'}`.
  - **Map modes** (Earth, Moon, Mars) use lon/lat data coordinates.
  - **Paper modes** (Solar System, Image, City, calibration sheet) use millimetres, with frame
    `[0, pw, -ph/2, ph/2]`.
  - `decorations.PaperFrame` and `PlotterApp._paper_frame()` convert between paper mm and data
    coordinates.
- **Render:** `PlotterApp._start_render()` → `workers.RenderWorker` (QThread) → `on_render_success()`.
  The worker returns `dem_data` (raw units) and `dem_mult` (to feet). It assumes the DEM covers exactly
  the view extent, the same as the contour engine.
- **Export:** `export_action()` → `ExportDialog` → for each pen, a temporary SVG at paper size →
  `vpype` → `exporter.wrap_vpype_body()` → `header` / `pen_change` / `footer`.
  - `_export_gcode` loops over **tiles** (`tile_rects()` / `visible_tile_rects()`).
  - The export figure's **background patch must stay hidden** (`_export_figure()`). Otherwise vpype reads
    it as a page-edge stroke drawn by every pen; this was a real bug, fixed in Phase 4.
- **Layers that skip vpype simplification** (lettering and small marks): `FINE_LAYERS` and any `img:*`
  layer. `TOP_LAYERS` draw above the text-blanking boxes.
- **Project persistence:** most widgets register in `PlotterApp._state_widgets()`. Extra state, such as
  hidden tiles or the manual-interval flag, is saved in the project dict and restored in
  `apply_project_state()`. Guard handlers with `self._loading`.
- **Pen combo boxes** are filled by `_fill_pen_combo()`. Light and dark colourways live in
  `project_io.py`.

### Modules added after Phase 3 (not all in the development.md table yet)

| Module | Purpose |
|---|---|
| `ski.py` | Ski resorts (`RESORTS`): Overpass query with mirror fallbacks, boundary filtering, run and lift segments. Data cached in `ski_resorts/*.json` (in the repo). |
| `lakes.py` | Lake bathymetry regions (`config.LAKES`). Tahoe is a survey raster; Jenny and Jackson are **modelled beds** built from the OSM shoreline (`lakes/*.json`, in the repo) and published depths, written once to `lakes/*.tif`. |
| `svg_import.py` | Multi-layer SVG import through `vpype.read_multilayer_svg`, scaled and centred. |
| `system_diagram.py` | Poster-style all-planets Solar System diagram, in paper mm. |
| `layer_cut.py` | Layered cardstock cut-outs: height bands → shapely polygons → cleaning → pen marks → packing on sheets (FFT raster packing, 45° rotations, nesting in holes) → knife paths with corner loops. No Qt. |
| `calibrate_z.py` | Pen-height and knife-depth test ladders and the result maths. No Qt. |
| `calib_dialog.py` | **Tools › Calibrate pen & knife heights** dialog. |
| `dem_prep.py` | One-time `.ovr` overviews for the large global DEMs (**Tools › Speed up global elevation**). |
| `city_roads.py` | **City road maps.** Nominatim boundary lookup, Overpass download in ~60 km² parts (resumable, split on failure), `cities/*.npz` cache (git-ignored), road classes, clip to boundary or rectangle, joining OSM pieces into long strokes, crowding check (pen-width raster + 3 mm window), title. No Qt. City mode in `main.py` is a paper mode (`mission_mode and city_mode`), like Image mode, so it doesn't use `RenderWorker`. City layers are in `FINE_LAYERS`, so vpype doesn't apply its 2 mm length filter, which would leave gaps between junctions. |
| `watercolor.py` | **Watercolor template** (Color section, Earth close-ups). Runs in `RenderWorker` instead of the hatch layer; downloads 3DEP 10 m or Copernicus 30 m elevation, ESA WorldCover and OSM features on first draw. `build()` returns strokes plus `info` (`PlotterApp.wc_info`), which `painted()` turns into the preview: continuous washes (`WASHES`, `wash()`) between the zone colors, driven by the hillshade. The paints are the owner's set (`PAINTS`), one mix per color (`MIXES`). Layers `wc_outlines` and `wc_labels` skip vpype's 2 mm filter. It draws its own map furniture in the margins (`_Furniture`), so `_build_decorations()` is skipped, and any furniture change re-renders. `PlotterApp.wc_labels` holds the names the user ticked or unticked; the rest are automatic. Exports hold only the lines: area numbers and the palette are in `info`, not in the segments, and appear only in the preview and on the color reference (`_save_reference_picture()`), saved next to each export and emailed by `mailer.py` if set up. |

---

## 5. Things that are easy to get wrong

- **Borders load in the background.** `contour_engine.load_borders()` imports geopandas and reads the
  Natural Earth files on first call (thread-safe; later calls return at once). `main.py` starts it in a
  `_BordersLoad` thread after the window opens, then fills the region list and draws the map borders.
  Read `CE.HAS_GPD`, `CE.world_borders`, `CE.state_borders` at the time of use; **never** import them by
  name (they'd stay `None`). Code that needs borders calls `CE.load_borders()` first.
- **Z model.** `exporter.header()` homes, then sets `G92 Z-(PEN_DOWN_ABOVE_HOME_MM)`, so **Z0 = pen
  down**.
  - Pen up is `PEN_LIFT_MM` above Z0.
  - The knife goes down to `CUTTER_Z_OFFSET_MM`, measured from Z0 (`exporter.tool_down_z()`).
  - These three values plus `Z_MAX_FEED` are **per machine**: defaults are in `config.py`, overridden by
    `machine_settings.json`, which the calibration dialog writes.
  - Read them at run time as `config.<NAME>` (`exporter` uses `_cfg.`, `main` uses `cfg.`). **Don't**
    bind them at import time, or a newly saved calibration won't take effect.
- **Z speed.** Stock Ender 3 firmware moves Z at only about 5 mm/s (`Z_MAX_FEED = 300` mm/min). Pen
  lifts dominate plot time, and both time estimators take this into account.
- **Load pauses happen at different heights.** The first pen in a combined file loads at the lift
  height; later pens and the knife load at Z25. With fixed-height holders this doesn't matter.
- **Drag knife.** Corner loops sit outside sharp convex corners (`exporter.cutout_path()`,
  `layer_cut._ring_cut()`). Layered cut-outs cut small pieces first, and each piece's holes before its
  outline.
- **Coordinates for decorations and paper.** In map modes, convert data coordinates to mm with
  `_paper_mm_per_data_unit()` and the view extent's lower-left corner (see `_cut_base_marks()`).
- **Qt menus.** In Qt menu text, `&` is a mnemonic; write `&&` for a literal ampersand.
- **Overpass** sometimes returns 502 or times out. `ski.py` and `lakes.py` try `overpass-api.de` twice,
  then two mirrors. Long queries sent as GET (in the URL) get **HTTP 502** from overpass-api.de's front
  end, so `city_roads` sends POST (`net.fetch_bytes(url, data=...)`). In November 2026 the kumi.systems and
  private.coffee mirrors weren't answering at all. maps.mail.ru may need the curl.exe fallback because of
  certificate inspection on the owner's PC.

---

## 6. Quick reference: where to change things

| Want to… | Edit |
|---|---|
| Add a pen | `default_pens()` in `config.py`; the user's own pens are in `plotter_pens.json` (feeds too) |
| Add a lake | `LAKES` in `config.py` (`kind` 'survey' or 'model'), see `lakes.py` |
| Add a ski resort | `RESORTS` in `ski.py`; delete its `ski_resorts/*.json` to re-download |
| Add a regional data source | `REMOTE_SOURCES` in `regions.py` |
| Add a mission | `MISSIONS` in `missions.py` |
| Change G-code structure or safety | `exporter.py` (ask the owner first), plus `tests/test_engines.py` |
| Change machine heights | **Tools › Calibrate…** (writes `machine_settings.json`); defaults in `config.py` |
| Change the watercolor paints, mixes or blends | `PAINTS`, `MIXES`, `WASHES` at the top of `watercolor.py` |
| Change the layered cut-out packing or cutting | `layer_cut.py` (constants at the top) |
| Change city road types, extras or the crowding check | `ROAD_CLASSES`, `EXTRAS`, `CROWD_*` at the top of `city_roads.py` |

## Project memory in the Obsidian vault

Every AI tool the owner uses shares one status file and session log for this project, kept in his Obsidian vault:

- Status: `C:\Users\natec\Desktop\markdown\Projects\MoonPlotter\STATUS.md`
- Log: `C:\Users\natec\Desktop\markdown\Projects\MoonPlotter\LOG.md`

**Start of a session:** if you can read those files, read STATUS.md and the last 3 LOG.md entries before starting. STATUS.md is the single record of where the project stands; see **Where state lives** in section 2 for everything else.

**End of a session:** append one entry to the bottom of LOG.md in exactly this format (newest last). If you can't write to the vault, print the entry in a code block as your last message so the owner can paste it in.

```
## YYYY-MM-DD HH:MM · <model or agent name>
- Did: what was worked on
- Changed: files, settings or parts touched
- Decided: any decisions made (or "none")
- Next: the single most useful next step
```

Don't edit the text between the `AUTO-SUMMARY` markers in STATUS.md (a local summarizer rewrites it from LOG.md), and never delete LOG.md entries.
