import React, { useEffect, useRef, useState } from 'react'
import { API_BASE } from './api.js'
import MapExplorer from './MapExplorer.jsx'

const SEVERITY = {
  alert: { color: '#ef5f5f', label: 'Alert' },
  notable: { color: '#e0a94f', label: 'Notable' },
  info: { color: '#6ea8fe', label: 'Context' },
}

// technical layer name -> [friendly title, what it is, what the colours mean]
const LAYER_INFO = {
  'True colour': ['Satellite view', 'The scene as the human eye would see it.',
    'Natural colours — no special meaning.'],
  'NDVI': ['Vegetation health', 'Measures how healthy and dense the plants are.',
    'Dark green = dense healthy vegetation, yellow = sparse or stressed, orange–red = bare soil. Scale −1 to +1.'],
  'MNDWI': ['Water & moisture', 'Highlights surface water and wet ground.',
    'Blue/green = water and wet surfaces, brown = dry land. Positive values are water.'],
  'Vegetation (visible)': ['Vegetation (visible light)', 'Greenness estimated from ordinary red/green/blue when there is no infrared band.',
    'Green = more vegetation, red = bare or non-vegetated. Approximate — not a true NDVI.'],
  'NDWI': ['Water & moisture', 'Highlights surface water and wet ground.',
    'Blue/green = water and wet surfaces, brown = dry land. Positive values are water.'],
  'Surface temperature (°C)': ['Surface temperature', 'How hot the ground surface is, in real °C.',
    'Blue = coolest, green & yellow = warm, red = hottest.'],
  'Thermal hotspots': ['Heat hotspots', 'The hottest 5% of the scene — industrial heat, fires or hard urban surfaces.',
    'Red = the hottest 5% of the scene, transparent = everything else.'],
  'NDVI change (after − before)': ['Vegetation change', 'What happened to plants between your two dates.',
    'Red = vegetation lost, white = little change, blue = vegetation gained.'],
  'Changed areas': ['What changed', 'Only the areas that changed significantly.',
    'Red = loss, blue = gain, transparent = unchanged.'],
  'Change magnitude (CVA)': ['Change intensity', 'How strongly each spot changed overall.',
    'Dark = little change, bright yellow = strong change.'],
}

const HERO_LAYERS = ['Surface temperature (°C)', 'Thermal hotspots']

const BUSY_MSGS = [
  'Reading the image bands…', 'Checking which analyses this image supports…',
  'Converting the thermal band to °C…', 'Measuring vegetation and water…',
  'Comparing your two dates…', 'Writing your report…',
]

const FETCH_MSGS = [
  'Contacting the satellite archive…', 'Downloading just your selected area…',
  'Reading the spectral bands…', 'Converting the thermal band to °C…',
  'Measuring vegetation and water…', 'Writing your report…',
]

const SAMPLES = [
  { label: 'City heat', sub: 'Delhi · thermal', value: 'landsat_thermal_real.tif' },
  { label: 'Coastal city', sub: 'Mumbai · thermal', value: 'landsat_thermal_mumbai.tif' },
  { label: 'Farmland', sub: 'Sentinel-2 · optical', value: 'real_s2_agri.tif' },
  { label: 'Before / after', sub: 'change detection', value: 'real_s2_agri.tif,real_s2_agri_later.tif' },
]

function IconInfo() {
  return (
    <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
      <circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" strokeWidth="1.3" />
      <circle cx="8" cy="4.6" r="0.95" fill="currentColor" />
      <rect x="7.2" y="6.8" width="1.6" height="5" rx="0.8" fill="currentColor" />
    </svg>
  )
}

function Info({ text }) {
  return (
    <span className="info" tabIndex={0} onClick={e => e.stopPropagation()}>
      <IconInfo />
      <span className="tip">{text}</span>
    </span>
  )
}

function mdToHtml(md) {
  const esc = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  const inline = s => s.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/\*(.+?)\*/g, '<i>$1</i>')
  let html = '', inList = false
  for (const line of esc(md).split('\n')) {
    if (line.startsWith('- ')) {
      if (!inList) { html += '<ul>'; inList = true }
      html += `<li>${inline(line.slice(2))}</li>`; continue
    }
    if (inList) { html += '</ul>'; inList = false }
    if (line.startsWith('### ')) html += `<h4>${inline(line.slice(4))}</h4>`
    else if (line.startsWith('## ')) html += `<h3>${inline(line.slice(3))}</h3>`
    else if (line.startsWith('# ')) html += `<h2>${inline(line.slice(2))}</h2>`
    else if (line.trim() === '---') html += '<hr/>'
    else if (line.trim() !== '') html += `<p>${inline(line)}</p>`
  }
  if (inList) html += '</ul>'
  return html
}

function download(markdown) {
  const blob = new Blob([markdown], { type: 'text/markdown' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = 'report.md'
  a.click()
  URL.revokeObjectURL(a.href)
}

function Legend({ legend }) {
  if (!legend || legend.type === 'none') return null
  if (legend.type === 'classes') {
    return (
      <div className="legend">
        {legend.entries.map(e => (
          <span key={e.label}><i style={{ background: e.color }} /> {e.label}</span>
        ))}
      </div>
    )
  }
  return <div className="legend"><span className="grad" /> {legend.vmin} … {legend.vmax}</div>
}

function Lightbox({ layer, base, onClose }) {
  const [opacity, setOpacity] = useState(1)
  const [title, blurb, colors] = LAYER_INFO[layer.name] || [layer.name, '', '']
  const showBase = base && base.png_path !== layer.png_path
  return (
    <div className="lightbox" onClick={onClose}>
      <div className="lightbox-inner" onClick={e => e.stopPropagation()}>
        <div className="lightbox-head">
          <div>
            <h3>{title}</h3>
            <p className="blurb">{blurb}</p>
            {colors && <p className="colorguide"><b>Colours</b> — {colors}</p>}
          </div>
          <div className="lightbox-actions">
            <a href={`${API_BASE}${layer.png_path}`} download>PNG</a>
            {layer.geotiff_path && <a href={`${API_BASE}${layer.geotiff_path}`} download>GeoTIFF</a>}
            <button onClick={onClose}>Close</button>
          </div>
        </div>
        <div className="stage">
          {showBase && <img src={`${API_BASE}${base.png_path}`} alt="satellite view" />}
          <img src={`${API_BASE}${layer.png_path}`} alt={title}
            style={showBase ? { opacity, position: 'absolute', inset: 0 } : {}} />
        </div>
        {showBase && (
          <label className="slider">
            Blend with satellite view
            <input type="range" min="0" max="1" step="0.05" value={opacity}
              onChange={e => setOpacity(Number(e.target.value))} />
          </label>
        )}
        <Legend legend={layer.legend} />
      </div>
    </div>
  )
}

function MapCard({ layer, onOpen }) {
  const [title, blurb, colors] = LAYER_INFO[layer.name] || [layer.name, '', '']
  return (
    <figure onClick={() => onOpen(layer)}>
      <div className="thumb"><img src={`${API_BASE}${layer.png_path}`} alt={title} loading="lazy" /></div>
      <figcaption>
        <div className="cap-head"><b>{title}</b>{colors && <Info text={`Colours — ${colors}`} />}</div>
        <span>{blurb}</span>
      </figcaption>
    </figure>
  )
}

function Tile({ label, value, unit, accent }) {
  return (
    <div className={accent ? 'tile accent' : 'tile'}>
      <div className="tval">{value}<em>{unit}</em></div>
      <div className="tlab">{label}</div>
    </div>
  )
}

export default function App() {
  const [files, setFiles] = useState([])
  const [mode, setMode] = useState('map')
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [busyMsgs, setBusyMsgs] = useState(BUSY_MSGS)
  const [busyMsg, setBusyMsg] = useState(BUSY_MSGS[0])
  const [error, setError] = useState(null)
  const [selected, setSelected] = useState(null)
  const inputRef = useRef(null)

  useEffect(() => {
    if (!busy) return
    let i = 0
    setBusyMsg(busyMsgs[0])
    const t = setInterval(() => setBusyMsg(busyMsgs[++i % busyMsgs.length]), 2200)
    return () => clearInterval(t)
  }, [busy, busyMsgs])

  async function run(fileList, sampleValue) {
    setBusyMsgs(BUSY_MSGS)
    setBusy(true); setError(null); setResult(null)
    try {
      const form = new FormData()
      if (sampleValue) form.append('sample', sampleValue)
      else for (const f of fileList) form.append('files', f)
      const resp = await fetch(`${API_BASE}/analyze`, { method: 'POST', body: form })
      if (!resp.ok) throw new Error(await resp.text())
      setResult(await resp.json())
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch (e) {
      setError('We couldn’t analyse that image. ' + e.message)
    } finally {
      setBusy(false)
    }
  }

  async function runFetch(payload) {
    setBusyMsgs(FETCH_MSGS)
    setBusy(true); setError(null); setResult(null)
    try {
      const resp = await fetch(`${API_BASE}/fetch-analyze`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      if (!resp.ok) throw new Error(await resp.text())
      setResult(await resp.json())
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch (e) {
      setError('We couldn’t fetch or analyse that area. ' + e.message)
    } finally {
      setBusy(false)
    }
  }

  const base = result?.layers.find(l => l.name === 'True colour')
  const temp = result?.layers.find(l => l.name === 'Surface temperature (°C)')
  const hot = result?.layers.find(l => l.name === 'Thermal hotspots')
  const ts = temp?.stats || {}
  const alerts = result?.findings.filter(f => f.severity === 'alert').length || 0
  const galleryLayers = result?.layers.filter(l => !HERO_LAYERS.includes(l.name)) || []

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <svg viewBox="0 0 24 24" width="26" height="26" className="mark" aria-hidden="true">
            <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeWidth="1.5" />
            <ellipse cx="12" cy="12" rx="9" ry="3.6" fill="none" stroke="currentColor" strokeWidth="1.2" opacity="0.6" />
            <circle cx="12" cy="12" r="2.4" fill="currentColor" />
          </svg>
          <div>
            <div className="name">Thermal Insight</div>
            <div className="sub">Satellite temperature & land analysis</div>
          </div>
        </div>
        <span className="pill-tag">Proof of concept</span>
      </header>

      <main>
        <section className="hero">
          <h1>Read the heat in any satellite scene.</h1>
          <p>Upload a thermal or optical satellite image. We convert the thermal
            band to real surface temperature, map vegetation and water, detect
            change between two dates, and write a plain-language report — no GIS
            skills needed.</p>
        </section>

        <section className="panel">
          <div className="tabs">
            <button className={mode === 'map' ? 'tab active' : 'tab'}
              onClick={() => setMode('map')}>Pick a place on the map</button>
            <button className={mode === 'upload' ? 'tab active' : 'tab'}
              onClick={() => setMode('upload')}>Upload your own image</button>
          </div>

          {mode === 'map' && <MapExplorer busy={busy} onRun={runFetch} />}

          {mode === 'upload' && (
            <>
              <div className="dropzone"
                onClick={() => inputRef.current.click()}
                onDragOver={e => e.preventDefault()}
                onDrop={e => { e.preventDefault(); setFiles([...e.dataTransfer.files]) }}>
                <input ref={inputRef} type="file" multiple accept=".tif,.tiff,.jpg,.jpeg,.png" hidden
                  onChange={e => setFiles([...e.target.files])} />
                <svg viewBox="0 0 24 24" width="30" height="30" className="up" aria-hidden="true">
                  <path d="M12 15V4m0 0l-4 4m4-4l4 4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
                  <path d="M4 15v3a2 2 0 002 2h12a2 2 0 002-2v-3" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
                </svg>
                {files.length === 0
                  ? <><b>Drop an image here</b><span>or click to browse · raw GeoTIFF works best · pick two for change detection</span></>
                  : <><b>{files.map(f => f.name).join('  +  ')}</b><span>click to change</span></>}
              </div>

              <div className="actions">
                <button className="primary" disabled={busy || files.length === 0}
                  onClick={() => run(files)}>Analyze image</button>
              </div>
              <p className="note">Thermal temperatures need a <b>raw thermal GeoTIFF</b> (e.g. Landsat
                ST_B10). A rendered colour picture of a heat map has no temperature data to read.
                No file handy? Use the map tab — it fetches the data for you.</p>
            </>
          )}

          <div className="actions" style={{ marginTop: 14 }}>
            <div className="samples">
              <span className="label">Or try a demo</span>
              {SAMPLES.map(s => (
                <button key={s.value} className="sample" disabled={busy}
                  onClick={() => run(null, s.value)}>
                  <b>{s.label}</b><em>{s.sub}</em>
                </button>
              ))}
            </div>
          </div>
        </section>

        {busy && <section className="panel busy"><span className="spin" />{busyMsg}</section>}
        {error && <section className="panel error">{error}</section>}

        {temp && (
          <section className="panel hero-thermal">
            <div className="panel-head">
              <h2>Land surface temperature</h2>
              <Info text="Real ground temperature, derived from the thermal infrared band and shown in °C. Already atmospherically corrected in the source data." />
            </div>
            <div className="tiles">
              <Tile label="Peak" value={ts.max_temp_c} unit="°C" accent />
              <Tile label="Mean" value={ts.mean_temp_c} unit="°C" />
              <Tile label="95th percentile" value={ts.p95_temp_c} unit="°C" />
              <Tile label="Coolest" value={ts.min_temp_c} unit="°C" />
              {ts.uhi_signal_c != null &&
                <Tile label="Urban heat island" value={`+${ts.uhi_signal_c}`} unit="°C" accent />}
            </div>
            <div className="thermal-maps">
              <figure onClick={() => setSelected(temp)}>
                <img src={`${API_BASE}${temp.png_path}`} alt="surface temperature" />
                <figcaption>Temperature — blue cool, red hot · click to enlarge</figcaption>
              </figure>
              {hot && (
                <figure onClick={() => setSelected(hot)}>
                  <img src={`${API_BASE}${hot.png_path}`} alt="heat hotspots" />
                  <figcaption>Hottest 5% of the scene · click to enlarge</figcaption>
                </figure>
              )}
            </div>
          </section>
        )}

        {result && (
          <>
            <section className="panel">
              <div className="panel-head">
                <h2>{alerts > 0 ? `${alerts} alert${alerts > 1 ? 's' : ''} to review` : 'Findings'}</h2>
                <Info text="Alert = needs attention · Notable = worth a look · Context = background. Every figure comes straight from the measurements — nothing is invented." />
                <button className="ghost" onClick={() => download(result.report_markdown)}>Download report</button>
              </div>
              {result.source_scenes?.length > 0 && (
                <p className="note" style={{ margin: '0 0 14px', paddingTop: 0, borderTop: 'none' }}>
                  {result.source_scenes.map(s => (
                    <span key={s.id}>Scene <b>{s.id}</b> · {s.datetime?.slice(0, 10)} ·
                      {' '}{s.cloud_cover}% cloud · {s.resolution_m} m/px<br /></span>
                  ))}
                </p>
              )}
              <div className="findings">
                {result.findings.length === 0 && (
                  result.layers.length <= 1
                    ? <p className="muted">This looks like an ordinary photo (visible colours only).
                        Full analysis — vegetation, water, temperature — needs a satellite image
                        with infrared or thermal bands. Try a demo above, or upload a GeoTIFF from
                        Sentinel-2 or Landsat.</p>
                    : <p className="muted">No thresholds were crossed — the scene looks unremarkable.</p>
                )}
                {result.findings.map((f, i) => (
                  <div className="finding" key={i}>
                    <span className="sev" style={{ '--c': SEVERITY[f.severity].color }}>{SEVERITY[f.severity].label}</span>
                    <p>{f.text}</p>
                  </div>
                ))}
              </div>
              <details>
                <summary>Read the full report</summary>
                <div className="report" dangerouslySetInnerHTML={{ __html: mdToHtml(result.report_markdown || '') }} />
              </details>
            </section>

            {galleryLayers.length > 0 && (
              <section className="panel">
                <div className="panel-head">
                  <h2>Maps</h2>
                  <span className="hint">Click any map to enlarge, compare and download.</span>
                </div>
                <div className="gallery">
                  {galleryLayers.map(l => <MapCard key={l.name} layer={l} onOpen={setSelected} />)}
                </div>
              </section>
            )}

            {result.skips.length > 0 && (
              <section className="panel subtle">
                <details>
                  <summary>{result.skips.length} analyses didn’t apply to this image</summary>
                  <ul>{result.skips.map(s => <li key={s.analyzer}><b>{s.analyzer}</b> — {s.skipped_because}</li>)}</ul>
                </details>
                <details>
                  <summary>Technical details</summary>
                  <pre>{JSON.stringify(result.profile, null, 2)}</pre>
                </details>
              </section>
            )}
          </>
        )}
      </main>

      {selected && <Lightbox layer={selected} base={base} onClose={() => setSelected(null)} />}

      <footer>Runs every method the image supports · skipped methods are always disclosed · numbers are measured, never invented</footer>
    </div>
  )
}
