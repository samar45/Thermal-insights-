# Thermal Insight — User Guide

*A step-by-step guide for new users. No GIS or coding knowledge needed.*

**What this tool does:** you point it at a place on Earth (on a map, or by
uploading a satellite image) and it measures what's there — real ground
temperature in °C, vegetation health, surface water, and what changed between
two dates — then writes a plain-language report. All satellite data comes from
free, open archives (NASA/USGS Landsat and ESA Sentinel-2). No account or API
key is needed.

---

## 1. Start the app

**Easiest way:** double-click **`run.bat`** in the project folder. Two black
windows open (the backend and the frontend — leave them running), and your
browser opens the app at **http://localhost:5173** automatically.

**Manual way** (two terminals in the project folder):

```
# Terminal 1 — backend
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000 --app-dir backend --reload

# Terminal 2 — frontend
cd frontend
npm run dev
```

Then open http://localhost:5173. To stop the app, close the terminal windows.

> **First time on a new machine?** You need Python 3.11+ and Node.js
> installed, then once: `python -m venv .venv`,
> `.venv\Scripts\pip install -r backend\requirements.txt`, and
> `cd frontend && npm install`.

This is the home screen:

![Home screen](images/01-home.png)

---

## 2. Way 1 — Pick a place on the map (recommended)

This is the easiest way to use the tool: you never download anything yourself.
The map you see is only for navigation — when you click **Analyze**, the tool
fetches the *real raw measurements* for your rectangle from the satellite
archives (only a few MB, never the whole scene).

### Step 1 — choose what you want to know

Three buttons at the top of the map tab:

| Preset | Satellite | What you get |
|---|---|---|
| **Heat map** | Landsat 8/9 (30 m) | Ground temperature in real °C, urban-heat-island signal, hotspots — plus vegetation & water |
| **Vegetation & water** | Sentinel-2 (10 m) | Sharper plant-health (NDVI) and surface-water maps |
| **Change between dates** | Sentinel-2 (10 m) | What changed between two dates you pick |

### Step 2 — find your place

Type a place name in the search box and press **Go** (any city, lake, region —
it uses OpenStreetMap search). You can also just pan/zoom the map. The layers
button (top-right of the map) switches to a satellite basemap if you prefer.

### Step 3 — draw your area

Click **Draw area**, then click-and-drag a rectangle on the map. Keep it under
~100 km per side. When you release the mouse, the coordinates appear below the
map.

![Rectangle drawn over Delhi](images/03-draw-area.png)

### Step 4 — find scenes and pick one

Choose a date range (defaults are sensible) and click **Find scenes**. Every
satellite pass over your rectangle in that period is listed with its date,
**cloud cover %**, and a preview thumbnail. **Pick a low-cloud one** — clouds
block the view (see FAQ).

![Scene list with cloud cover](images/04-scene-list.png)

### Step 5 — analyze

Click the scene you want, then **Analyze this area**. Fetching + analysis
takes roughly 30–90 seconds. Done — scroll down for your results.

---

## 3. Reading your results

### Temperature panel (Heat map preset)

Real land-surface temperature from the Landsat thermal band, already in °C:

![Temperature results](images/05-results-temperature.png)

- **Peak / Mean / 95th percentile / Coolest** — measured over your whole area.
- **Urban heat island** — how much hotter built-up ground is than vegetated
  ground in the same scene.
- Left map: temperature (blue = cool, red = hot). Right map: the hottest 5% of
  the area. Click any map to enlarge, blend it over the satellite view, and
  download it as PNG or GeoTIFF.

### Findings and the report

Plain-language findings, each tagged **Alert / Notable / Context**. Every
number is measured — nothing is invented. The grey line shows exactly which
satellite scene was used (its ID, date, cloud %). Click **Download report** for
a markdown file, or "Read the full report" to expand it in place.

![Findings](images/06-findings.png)

### Maps gallery

All other layers the data supported — satellite view, vegetation health,
water & moisture, and (for change runs) the change maps:

![Maps gallery](images/07-maps-gallery.png)

---

## 4. Change detection (before / after)

1. Pick **Change between dates** — the date range widens to the last year.
2. Draw your area and click **Find scenes**.
3. Click **two** scenes — e.g. one from March and one from June. Order doesn't
   matter; the earlier one is automatically used as "before".
4. Click **Analyze change**. Extra results appear: a vegetation-change map
   (red = loss, blue = gain), % of area changed, and the largest change
   clusters with their size in hectares.

---

## 5. Way 2 — Upload your own image

Use the **Upload your own image** tab if you already have a satellite file:

![Upload tab](images/08-upload-tab.png)

- Best input: a **GeoTIFF** from Sentinel-2 (bands B02/B03/B04/B08/B11/SCL) or
  Landsat Collection-2 Level-2 (SR_B2…SR_B7, ST_B10 for temperature).
- Drop **two** files with the same footprint for change detection.
- Try it instantly: ready-made files are in the **`sample-data/`** folder
  (Delhi & Mumbai thermal, Punjab farmland pair) — see its README for where to
  download more.
- A plain JPG/PNG photo only gets a rough visible-light greenness estimate —
  real analysis needs the infrared/thermal bands only a GeoTIFF carries.

The **"Or try a demo"** buttons at the bottom run bundled real imagery with one
click — the quickest way to see what results look like.

---

## 6. FAQ & troubleshooting

**"An attempt was made to access a socket… forbidden" / port error on start**
Something else is already using port 8000 (often an older copy of the app).
Close other terminals running the app and try again, or run on another port:
`--port 8001` (then create `frontend/.env.local` containing
`VITE_API_BASE=http://localhost:8001`).

**`npm error … Could not read package.json`**
You ran `npm run dev` in the project root. Run `cd frontend` first — or just
use `run.bat`.

**Scene search / analyze does nothing or errors**
The backend probably isn't running (or was started before a code update —
restart it). Check the backend terminal for errors. The map tab needs
internet; uploads and demos work offline.

**"No scenes found"**
Widen the date range, or your rectangle may be too cloudy a region that season
— the search only returns scenes under 40% cloud.

**Can it see through clouds?**
No — optical and thermal sensors physically cannot see the ground through
cloud. Pick a scene with low cloud % instead (revisit is every ~5 days for
Sentinel-2, ~8 for Landsat, so a clear day is usually nearby). Remaining
cloudy pixels are automatically masked out of the statistics. (Seeing through
clouds requires radar satellites like Sentinel-1 — not in this version.)

**Why is my uploaded "heat map" picture not giving temperatures?**
A rendered colour image (PNG/JPG of a heat map) contains colours, not
measurements. Temperature needs the raw thermal band (e.g. Landsat `ST_B10`)
in a GeoTIFF — or just use the map tab and let the tool fetch it.

**Where does the data come from?**
Landsat 8/9 via Microsoft Planetary Computer and Sentinel-2 via AWS Earth
Search (Element 84). Both are free, open, and keyless. Only your drawn
rectangle is downloaded.
