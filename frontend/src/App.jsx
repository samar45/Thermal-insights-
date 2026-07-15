import React, { useEffect, useRef, useState } from 'react'
import { API_BASE } from './api.js'

const SEVERITY = {
  alert: { color: '#f7768e', icon: '⚠️', label: 'Alert' },
  notable: { color: '#e0af68', icon: '🔎', label: 'Worth a look' },
  info: { color: '#7aa2f7', icon: 'ℹ️', label: 'Context' },
}

// technical layer name -> friendly title + one-line explanation
const LAYER_INFO = {
  'True colour': ['Satellite view', 'The scene as the human eye would see it.'],
  'NDVI': ['Vegetation health', 'Green = dense healthy plants; red/yellow = bare or stressed ground.'],
  'EVI': ['Vegetation (enhanced)', 'Alternative plant-health view, better in very dense canopy.'],
  'NDWI': ['Water index', 'Bright = likely water on this simple index.'],
  'MNDWI': ['Water index (improved)', 'Sharper water detection using shortwave infrared.'],
  'NDBI': ['Built-up areas', 'Highlights buildings, roads and other hard surfaces.'],
  'NBR': ['Burn indicator', 'Low values can indicate burned or very dry ground.'],
  'Surface water': ['Water bodies', 'Automatically detected lakes, rivers and ponds.'],
  'Surface temperature (°C)': ['Surface temperature', 'How hot the ground is, in °C.'],
  'Thermal hotspots': ['Heat hotspots', 'The hottest 5% of the scene — fires or industrial heat.'],
  'Land cover (k-means)': ['Land cover map', 'The scene sorted into surface types, automatically labelled.'],
  'Anomaly score': ['Unusual areas (heatmap)', 'Brighter = this patch looks different from the rest of the scene.'],
  'Anomalous blocks': ['Flagged unusual areas', 'Patches that stand out statistically — worth inspecting.'],
  'RX anomaly (pixel)': ['Unusual pixels', 'Fine-grained detector for small objects that don’t belong.'],
  'NDVI change (after − before)': ['Vegetation change', 'Red = plants lost, blue = plants gained between your two dates.'],
  'Changed areas': ['What changed', 'Only the areas with significant change, coloured by direction.'],
  'Change magnitude (CVA)': ['Change intensity', 'How strongly each spot changed, across all measurements.'],
  'dNBR (burn ratio change)': ['Burn change', 'Where burn signals increased between the two dates.'],
  'Burn severity': ['Burn severity', 'Detected burn scars classed low / moderate / high severity.'],
}

const BUSY_MSGS = [
  'Reading the image bands…', 'Checking which analyses this image supports…',
  'Measuring vegetation, water and heat…', 'Scanning for unusual areas…',
  'Comparing your two dates…', 'Writing your report…',
]

const SAMPLES = [
  { label: '🌾 Real farmland (Sentinel-2)', value: 'real_s2_agri.tif' },
  { label: '🔁 Before / after pair (real)', value: 'real_s2_agri.tif,real_s2_agri_later.tif' },
  { label: '🧪 Synthetic test scene', value: 's2_agri.tif' },
  { label: '🌡️ Thermal scene (Landsat-style)', value: 'landsat_thermal.tif' },
]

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
      <span className="grad" data-cmap={legend.cmap} /> {legend.vmin} … {legend.vmax}
    </div>
  )
}

function Lightbox({ layer, base, onClose }) {
  const [opacity, setOpacity] = useState(1)
  const [title, blurb] = LAYER_INFO[layer.name] || [layer.name, '']
  const showBase = base && base.png_path !== layer.png_path
  return (
    <div className="lightbox" onClick={onClose}>
      <div className="lightbox-inner" onClick={e => e.stopPropagation()}>
        <div className="lightbox-head">
          <div>
            <b>{title}</b>
            <div className="blurb">{blurb}</div>
          </div>
          <div className="lightbox-actions">
            <a href={`${API_BASE}${layer.png_path}`} download>PNG</a>
            {layer.geotiff_path && <a href={`${API_BASE}${layer.geotiff_path}`} download>GeoTIFF</a>}
            <button onClick={onClose}>✕ Close</button>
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
    } catch (e) {
      setError('Something went wrong analysing that image. ' + e.message)
    } finally {
      setBusy(false)
    }
  }

  const base = result?.layers.find(l => l.name === 'True colour')
  const alerts = result?.findings.filter(f => f.severity === 'alert').length || 0

  return (
    <div className="app">
      <header>
        <h1>🛰️ Satellite Insight</h1>
        <p className="tagline">Upload a satellite image — get maps, measurements and a
          plain-language report in seconds. No GIS expertise needed.</p>
      </header>

      <section className="card upload-card">
        <div className="dropzone"
          onClick={() => inputRef.current.click()}
          onDragOver={e => e.preventDefault()}
          onDrop={e => { e.preventDefault(); setFiles([...e.dataTransfer.files]) }}>
          <input ref={inputRef} type="file" multiple accept=".tif,.tiff,.jpg,.jpeg,.png" hidden
            onChange={e => setFiles([...e.target.files])} />
          {files.length === 0
            ? <>📂 <b>Drop an image here</b> or click to choose<br />
              <small>GeoTIFF, JPG or PNG · pick two images (before + after) to see what changed</small></>
            : <>✅ {files.map(f => f.name).join(' + ')}<br /><small>click to change</small></>}
        </div>
        <div className="controls">
          <label>I care most about:
            <select value={lens} onChange={e => setLens(e.target.value)}>
              <option value="">Everything</option>
              <option value="agriculture">Farming & crops</option>
              <option value="environment">Environment & water</option>
              <option value="security">Security & activity</option>
            </select>
          </label>
          <button className="primary" disabled={busy || files.length === 0}
            onClick={() => run(files)}>Analyze my image</button>
        </div>
        <div className="samples">
          <span>or try a built-in demo:</span>
          {SAMPLES.map(s => (
            <button key={s.value} disabled={busy} onClick={() => run(null, s.value)}>
              {s.label}
            </button>
          ))}
        </div>
      </section>

      {busy && <div className="card busy"><div className="spin" />{busyMsg}</div>}
      {error && <div className="card error">{error}</div>}

      {result && (
        <>
          <section className="card">
            <h2>{alerts > 0 ? `🚨 ${alerts} alert${alerts > 1 ? 's' : ''} found` : '✅ Analysis complete'}
              <button className="ghost" onClick={() => download(result.report_markdown)}>
                ⬇ Download report
              </button>
            </h2>
            <div className="findings">
              {result.findings.length === 0 && <p>Nothing unusual detected in this scene.</p>}
              {result.findings.map((f, i) => (
                <div className="finding" key={i} style={{ borderColor: SEVERITY[f.severity].color }}>
                  <span className="sev" style={{ color: SEVERITY[f.severity].color }}>
                    {SEVERITY[f.severity].icon} {SEVERITY[f.severity].label}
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

          <section className="card">
            <h2>🗺️ Maps <small>click any map to enlarge & compare</small></h2>
            <div className="gallery">
              {result.layers.map(layer => {
                const [title, blurb] = LAYER_INFO[layer.name] || [layer.name, '']
                return (
                  <figure key={layer.name} onClick={() => setSelected(layer)}>
                    <img src={`${API_BASE}${layer.png_path}`} alt={title} loading="lazy" />
                    <figcaption><b>{title}</b><span>{blurb}</span></figcaption>
                  </figure>
                )
              })}
            </div>
          </section>

          {result.skips.length > 0 && (
            <section className="card muted">
              <details>
                <summary>Some analyses didn’t apply to this image ({result.skips.length})</summary>
                <ul>
                  {result.skips.map(s => (
                    <li key={s.analyzer}><b>{s.analyzer}</b>: {s.skipped_because}</li>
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

      {selected && <Lightbox layer={selected} base={base} onClose={() => setSelected(null)} />}

      <footer>Imagery-agnostic analysis · runs every method your image supports ·
        skipped methods are always disclosed</footer>
    </div>
  )
}
