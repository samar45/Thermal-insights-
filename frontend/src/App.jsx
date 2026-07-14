import React, { useState } from 'react'
import { analyze, API_BASE } from './api.js'

export default function App() {
  const [files, setFiles] = useState([])
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  async function onAnalyze() {
    setBusy(true); setError(null)
    try {
      setResult(await analyze(files))
    } catch (e) {
      setError(String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="app">
      <h1>Satellite Image Analysis <span className="tag">POC — Phase 1</span></h1>
      <p>Upload a GeoTIFF or an ordinary JPG/PNG (or a before/after pair). The tool inspects
        what the file supports and runs every analysis it can.</p>
      <input type="file" multiple accept=".tif,.tiff,.jpg,.jpeg,.png"
        onChange={e => setFiles([...e.target.files])} />
      <button disabled={busy || files.length === 0} onClick={onAnalyze}>
        {busy ? 'Analyzing…' : 'Analyze'}
      </button>
      {error && <pre className="error">{error}</pre>}
      {result && (
        <>
          <h2>Layers</h2>
          <div className="layers">
            {result.layers.map(layer => (
              <figure key={layer.name}>
                <img src={`${API_BASE}${layer.png_path}`} alt={layer.name} />
                <figcaption>{layer.name}</figcaption>
              </figure>
            ))}
          </div>
          <h2>Capability profile</h2>
          <pre>{JSON.stringify(result.profile, null, 2)}</pre>
          <h2>Skipped analyzers</h2>
          <ul>
            {result.skips.map(s => (
              <li key={s.analyzer}><b>{s.analyzer}</b>: {s.skipped_because}</li>
            ))}
          </ul>
        </>
      )}
    </div>
  )
}
