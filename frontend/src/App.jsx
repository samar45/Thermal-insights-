import React, { useState } from 'react'
import { analyze, API_BASE } from './api.js'

const SEVERITY_COLOR = { alert: '#f7768e', notable: '#e0af68', info: '#7aa2f7' }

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
  return <div className="legend">{legend.label}: {legend.vmin} … {legend.vmax} ({legend.cmap})</div>
}

export default function App() {
  const [files, setFiles] = useState([])
  const [lens, setLens] = useState('')
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  async function onAnalyze() {
    setBusy(true); setError(null)
    try {
      setResult(await analyze(files, lens || undefined))
    } catch (e) {
      setError(String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="app">
      <h1>Satellite Image Analysis <span className="tag">POC — Phase 4</span></h1>
      <p>Upload a GeoTIFF or an ordinary JPG/PNG. For change detection select two files —
        <b> before first, after second</b>. The tool inspects what the files support and runs
        every analysis they allow.</p>
      <div className="controls">
        <input type="file" multiple accept=".tif,.tiff,.jpg,.jpeg,.png"
          onChange={e => setFiles([...e.target.files])} />
        <select value={lens} onChange={e => setLens(e.target.value)}>
          <option value="">no lens</option>
          <option value="agriculture">agriculture</option>
          <option value="environment">environment</option>
          <option value="security">security</option>
        </select>
        <button disabled={busy || files.length === 0} onClick={onAnalyze}>
          {busy ? 'Analyzing…' : 'Analyze'}
        </button>
      </div>
      {error && <pre className="error">{error}</pre>}
      {result && (
        <>
          {result.findings.length > 0 && (
            <>
              <h2>Findings</h2>
              <ul className="findings">
                {result.findings.map((f, i) => (
                  <li key={i}>
                    <span className="badge" style={{ background: SEVERITY_COLOR[f.severity] }}>
                      {f.severity}
                    </span>
                    {f.text}
                    <span className="tags"> [{f.domain_tags.join(', ')}]</span>
                  </li>
                ))}
              </ul>
            </>
          )}
          <h2>Layers</h2>
          <div className="layers">
            {result.layers.map(layer => (
              <figure key={layer.name}>
                <img src={`${API_BASE}${layer.png_path}`} alt={layer.name} />
                <figcaption>{layer.name}</figcaption>
                <Legend legend={layer.legend} />
                {layer.stats && Object.keys(layer.stats).length > 0 && (
                  <details>
                    <summary>stats</summary>
                    <pre>{JSON.stringify(layer.stats, null, 2)}</pre>
                  </details>
                )}
              </figure>
            ))}
          </div>
          <h2>Capability profile</h2>
          <pre>{JSON.stringify(result.profile, null, 2)}</pre>
          {result.skips.length > 0 && (
            <>
              <h2>Skipped analyzers</h2>
              <ul>
                {result.skips.map(s => (
                  <li key={s.analyzer}><b>{s.analyzer}</b>: {s.skipped_because}</li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
    </div>
  )
}
