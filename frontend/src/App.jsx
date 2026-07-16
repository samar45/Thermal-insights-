import React, { useEffect, useRef, useState } from 'react'
import { API_BASE } from './api.js'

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
  'EVI': ['Vegetation (enhanced)', 'Plant-health measure that stays reliable in very dense canopy.',
    'Pale to dark green = increasing vegetation density.'],
  'NDWI': ['Water / moisture index', 'Highlights surface water and wet ground.',
    'Green/teal = wetter surfaces and likely water, brown = dry land. Positive values = water.'],
  'MNDWI': ['Water index (improved)', 'Sharper water detection using shortwave infrared.',
    'Green/teal = water, brown = land. Positive values are water.'],
  'NDBI': ['Built-up areas', 'Highlights buildings, roads and hard surfaces.',
    'Warm orange = built-up / impervious surfaces, purple = vegetation and soil.'],
  'NBR': ['Burn indicator', 'Sensitive to burned and very dry ground.',
    'Green = healthy vegetation, yellow–red = low values (burned or very dry).'],
  'Surface water': ['Water bodies', 'Automatically detected lakes, rivers and ponds.',
    'Solid blue = detected water, transparent = land.'],
  'Surface temperature (°C)': ['Surface temperature', 'How hot the ground surface is, in °C.',
    'Blue = coolest, green & yellow = warm, red = hottest.'],
  'Thermal hotspots': ['Heat hotspots', 'The hottest 5% of the scene — fires or industrial heat.',
    'Red = the hottest 5% of the scene, transparent = everything else.'],
  'Land cover (k-means)': ['Land cover map', 'The scene sorted into surface types, auto-labelled.',
    'Each colour is one surface type — read the labels in the legend below.'],
  'Anomaly score': ['Unusual areas (heatmap)', 'Shows which patches look different from the rest.',
    'Dark purple = normal, bright yellow = increasingly unusual.'],
  'Anomalous blocks': ['Flagged unusual areas', 'Patches that stand out statistically.',
    'Red = flagged unusual patch, transparent = normal.'],
  'RX anomaly (pixel)': ['Unusual pixels', 'Fine-grained detector for small odd objects.',
    'Dark = normal, bright orange/yellow = spectrally unusual pixels.'],
  'NDVI change (after − before)': ['Vegetation change', 'What happened to plants between your two dates.',
    'Red = vegetation lost, white = little change, blue = vegetation gained.'],
  'Changed areas': ['What changed', 'Only the areas that changed significantly.',
    'Red = loss, blue = gain, transparent = unchanged.'],
  'Change magnitude (CVA)': ['Change intensity', 'How strongly each spot changed overall.',
    'Dark = little change, bright yellow = strong change.'],
  'dNBR (burn ratio change)': ['Burn change', 'Where burn signals increased between the two dates.',
    'Red = increased burn signal, green = regrowth / greening.'],
  'Burn severity': ['Burn severity', 'Detected burn scars, classed by severity.',
    'Yellow = low, orange = moderate, dark red = high severity, transparent = unburned.'],
}

const BUSY_MSGS = [
  'Reading the image bands…', 'Checking which analyses this image supports…',
  'Measuring vegetation, water and heat…', 'Scanning for unusual areas…',
  'Comparing your two dates…', 'Writing your report…',
]

const SAMPLES = [
  { label: 'Farmland', sub: 'Sentinel-2 · real', value: 'real_s2_agri.tif' },
  { label: 'Before / after', sub: 'change detection', value: 'real_s2_agri.tif,real_s2_agri_later.tif' },
  { label: 'Synthetic scene', sub: 'quick test', value: 's2_agri.tif' },
  { label: 'Thermal', sub: 'Landsat-style', value: 'landsat_thermal.tif' },
]

const LENSES = [
  { v: '', label: 'All', hint: 'Balanced across every use.' },
  { v: 'agriculture', label: 'Farming', hint: 'Crop & vegetation findings first.' },
  { v: 'environment', label: 'Environment', hint: 'Water, heat, flood & burn first.' },
  { v: 'security', label: 'Security', hint: 'Anomalies & activity first.' },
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
  return (
    <div className="legend">
      <span className="grad" /> {legend.vmin} … {legend.vmax}
    </div>
  )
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

export default function App() {
  const [files, setFiles] = useState([])
  const [lens, setLens] = useState('')
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [busyMsg, setBusyMsg] = useState(BUSY_MSGS[0])
  const [error, setError] = useState(null)
  const [selected, setSelected] = useState(null)
  const inputRef = useRef(null)

  useEffect(() => {
    if (!busy) return
    let i = 0
    const t = setInterval(() => setBusyMsg(BUSY_MSGS[++i % BUSY_MSGS.length]), 1800)
    return () => clearInterval(t)
  }, [busy])

  async function run(fileList, sampleValue) {
    setBusy(true); setError(null); setResult(null)
    try {
      const form = new FormData()
      if (sampleValue) form.append('sample', sampleValue)
      else for (const f of fileList) form.append('files', f)
      if (lens) form.append('lens', lens)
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

  const base = result?.layers.find(l => l.name === 'True colour')
  const alerts = result?.findings.filter(f => f.severity === 'alert').length || 0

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
            <div className="name">Satellite Insight</div>
            <div className="sub">Automated Earth-observation analysis</div>
          </div>
        </div>
        <span className="pill-tag">Proof of concept</span>
      </header>

      <main>
        <section className="hero">
          <h1>Turn a satellite image into decisions.</h1>
          <p>Upload one image, or a before/after pair. We detect which bands it
            carries, run every analysis it supports, and return maps,
            measurements and a plain-language report — no GIS expertise needed.</p>
        </section>

        <section className="panel">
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
              ? <><b>Drop an image here</b><span>or click to browse · GeoTIFF, JPG or PNG · pick two for change detection</span></>
              : <><b>{files.map(f => f.name).join('  +  ')}</b><span>click to change</span></>}
          </div>

          <div className="lens">
            <div className="lens-head">
              <span className="label">Focus</span>
              <Info text="All analyses always run. The focus only re-orders the report so your priority appears first — it does not change what is measured." />
            </div>
            <div className="segmented">
              {LENSES.map(l => (
                <button key={l.v} className={lens === l.v ? 'seg on' : 'seg'}
                  onClick={() => setLens(l.v)} title={l.hint}>{l.label}</button>
              ))}
            </div>
            <span className="lens-hint">{LENSES.find(l => l.v === lens)?.hint}</span>
          </div>

          <div className="actions">
            <button className="primary" disabled={busy || files.length === 0}
              onClick={() => run(files)}>Analyze image</button>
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

        {result && (
          <>
            <section className="panel">
              <div className="panel-head">
                <h2>{alerts > 0 ? `${alerts} alert${alerts > 1 ? 's' : ''} to review` : 'Analysis complete'}</h2>
                <Info text="Alert = needs attention · Notable = worth a look · Context = background. Every figure comes straight from the measurements — nothing is invented." />
                <button className="ghost" onClick={() => download(result.report_markdown)}>
                  Download report
                </button>
              </div>
              <div className="findings">
                {result.findings.length === 0 && <p className="muted">Nothing unusual detected in this scene.</p>}
                {result.findings.map((f, i) => (
                  <div className="finding" key={i}>
                    <span className="sev" style={{ '--c': SEVERITY[f.severity].color }}>
                      {SEVERITY[f.severity].label}
                    </span>
                    <p>{f.text}</p>
                  </div>
                ))}
              </div>
              <details>
                <summary>Read the full report</summary>
                <div className="report" dangerouslySetInnerHTML={{ __html: mdToHtml(result.report_markdown || '') }} />
              </details>
            </section>

            <section className="panel">
              <div className="panel-head">
                <h2>Maps</h2>
                <span className="hint">Click any map to enlarge, compare and download.</span>
              </div>
              <div className="gallery">
                {result.layers.map(layer => {
                  const [title, blurb, colors] = LAYER_INFO[layer.name] || [layer.name, '', '']
                  return (
                    <figure key={layer.name} onClick={() => setSelected(layer)}>
                      <div className="thumb">
                        <img src={`${API_BASE}${layer.png_path}`} alt={title} loading="lazy" />
                      </div>
                      <figcaption>
                        <div className="cap-head">
                          <b>{title}</b>
                          {colors && <Info text={`Colours — ${colors}`} />}
                        </div>
                        <span>{blurb}</span>
                      </figcaption>
                    </figure>
                  )
                })}
              </div>
            </section>

            {result.skips.length > 0 && (
              <section className="panel subtle">
                <details>
                  <summary>{result.skips.length} analyses didn’t apply to this image</summary>
                  <ul>
                    {result.skips.map(s => (
                      <li key={s.analyzer}><b>{s.analyzer}</b> — {s.skipped_because}</li>
                    ))}
                  </ul>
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
