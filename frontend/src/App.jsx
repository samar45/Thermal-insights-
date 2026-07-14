import React, { useState } from 'react'
import { analyze } from './api.js'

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
      <h1>Satellite Image Analysis <span className="tag">POC — Phase 0</span></h1>
      <p>Upload a GeoTIFF (or a before/after pair) to inspect its capability profile.</p>
      <input type="file" multiple accept=".tif,.tiff" onChange={e => setFiles([...e.target.files])} />
      <button disabled={busy || files.length === 0} onClick={onAnalyze}>
        {busy ? 'Analyzing…' : 'Analyze'}
      </button>
      {error && <pre className="error">{error}</pre>}
      {result && <pre>{JSON.stringify(result, null, 2)}</pre>}
    </div>
  )
}
