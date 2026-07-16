import React, { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { API_BASE } from './api.js'

const PRODUCTS = [
  { id: 'thermal', label: 'Heat map', sub: 'Landsat thermal · 30 m', pick: 1, days: 150,
    hint: 'Real surface temperature in °C, plus vegetation & water from the same scene.' },
  { id: 'optical', label: 'Vegetation & water', sub: 'Sentinel-2 · 10 m', pick: 1, days: 120,
    hint: 'Sharper 10 m NDVI plant-health and surface-water mapping.' },
  { id: 'change', label: 'Change between dates', sub: 'Sentinel-2 · pick 2 scenes', pick: 2, days: 365,
    hint: 'Select two scenes below — the earlier one is used as "before".' },
]

const dayStr = n => new Date(Date.now() - n * 864e5).toISOString().slice(0, 10)

export default function MapExplorer({ busy, onRun }) {
  const mapDiv = useRef(null)
  const mapRef = useRef(null)
  const rectRef = useRef(null)
  const [product, setProduct] = useState('thermal')
  const [start, setStart] = useState(dayStr(150))
  const [end, setEnd] = useState(dayStr(0))
  const [bbox, setBbox] = useState(null)
  const [drawing, setDrawing] = useState(false)
  const [scenes, setScenes] = useState(null)
  const [sel, setSel] = useState([])
  const [finding, setFinding] = useState(false)
  const [msg, setMsg] = useState(null)
  const [q, setQ] = useState('')

  useEffect(() => {
    const map = L.map(mapDiv.current).setView([22.5, 78.5], 5)
    const osm = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',
      { maxZoom: 19, attribution: '© OpenStreetMap' }).addTo(map)
    const sat = L.tileLayer(
      'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
      { maxZoom: 19, attribution: 'Esri World Imagery' })
    L.control.layers({ 'Map': osm, 'Satellite': sat }).addTo(map)
    mapRef.current = map
    return () => map.remove()
  }, [])

  function pickProduct(p) {
    setProduct(p.id)
    setStart(dayStr(p.days))
    setScenes(null); setSel([]); setMsg(null)
  }

  function startDraw() {
    const map = mapRef.current
    setDrawing(true); setScenes(null); setSel([]); setMsg(null); setBbox(null)
    if (rectRef.current) { rectRef.current.remove(); rectRef.current = null }
    map.dragging.disable()
    map.getContainer().style.cursor = 'crosshair'
    let startPt = null, rect = null
    const onDown = e => {
      startPt = e.latlng
      rect = L.rectangle(L.latLngBounds(startPt, startPt),
        { color: '#0f6cbd', weight: 2, fillOpacity: 0.08 }).addTo(map)
    }
    const onMove = e => { if (rect) rect.setBounds(L.latLngBounds(startPt, e.latlng)) }
    const onUp = () => {
      map.off('mousedown', onDown).off('mousemove', onMove).off('mouseup', onUp)
      map.dragging.enable()
      map.getContainer().style.cursor = ''
      setDrawing(false)
      if (!rect) return
      const b = rect.getBounds()
      if (b.getWest() === b.getEast() || b.getSouth() === b.getNorth()) {
        rect.remove(); return
      }
      rectRef.current = rect
      setBbox([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]
        .map(v => Number(v.toFixed(5))))
    }
    map.on('mousedown', onDown).on('mousemove', onMove).on('mouseup', onUp)
  }

  async function searchPlace(e) {
    e.preventDefault()
    if (!q.trim()) return
    setMsg(null)
    try {
      const r = await fetch('https://nominatim.openstreetmap.org/search?format=json&limit=1&q='
        + encodeURIComponent(q))
      const hits = await r.json()
      if (hits.length) mapRef.current.setView([+hits[0].lat, +hits[0].lon], 11)
      else setMsg(`No place found for “${q}”.`)
    } catch {
      setMsg('Place search is unavailable right now.')
    }
  }

  async function findScenes() {
    setMsg(null); setScenes(null); setSel([]); setFinding(true)
    try {
      const p = product === 'change' ? 'optical' : product
      const r = await fetch(`${API_BASE}/scenes?product=${p}&bbox=${bbox.join(',')}`
        + `&start=${start}&end=${end}&max_cloud=40&limit=12`)
      if (!r.ok) throw new Error((await r.text()).slice(0, 300))
      const data = await r.json()
      setScenes(data.scenes)
      if (data.scenes.length === 0)
        setMsg('No reasonably cloud-free scenes in that range — try widening the dates.')
    } catch (err) {
      setMsg('Scene search failed. ' + err.message)
    } finally {
      setFinding(false)
    }
  }

  const need = PRODUCTS.find(p => p.id === product).pick
  function toggleScene(id) {
    setSel(s => s.includes(id) ? s.filter(x => x !== id) : [...s.slice(-(need - 1)), id])
  }

  function analyze() {
    onRun({
      product: product === 'change' ? 'optical' : product,
      bbox,
      scene_id: sel[0],
      scene_id_b: sel[1] || null,
    })
  }

  return (
    <div className="map-explorer">
      <div className="products">
        {PRODUCTS.map(p => (
          <button key={p.id} disabled={busy}
            className={product === p.id ? 'sample sel' : 'sample'}
            onClick={() => pickProduct(p)}>
            <b>{p.label}</b><em>{p.sub}</em>
          </button>
        ))}
        <span className="hint">{PRODUCTS.find(p => p.id === product).hint}</span>
      </div>

      <form className="map-search" onSubmit={searchPlace}>
        <input value={q} onChange={e => setQ(e.target.value)}
          placeholder="Search a place — e.g. Delhi, Lake Chad, Dubai…" />
        <button type="submit" className="ghost">Go</button>
        <button type="button" className={drawing ? 'ghost active' : 'ghost'}
          onClick={startDraw} disabled={busy || drawing}>
          {drawing ? 'Click and drag on the map…' : bbox ? 'Redraw area' : 'Draw area'}
        </button>
      </form>

      <div ref={mapDiv} className="map-canvas" />
      <p className="note" style={{ marginTop: 10 }}>
        {bbox
          ? <>Area selected ({bbox.map(v => v.toFixed(3)).join(', ')}). Choose dates and find scenes.</>
          : <>Zoom to your area of interest, then click <b>Draw area</b> and drag a rectangle
              (up to ~100 km per side). Only that rectangle is downloaded — a few MB, not the whole scene.</>}
      </p>

      <div className="scene-controls">
        <label>From <input type="date" value={start} onChange={e => setStart(e.target.value)} /></label>
        <label>To <input type="date" value={end} onChange={e => setEnd(e.target.value)} /></label>
        <button className="primary" disabled={!bbox || finding || busy} onClick={findScenes}>
          {finding ? 'Searching…' : 'Find scenes'}
        </button>
        {scenes && scenes.length > 0 && (
          <button className="primary" disabled={sel.length !== need || busy} onClick={analyze}>
            {need === 2 ? `Analyze change (${sel.length}/2 picked)` : 'Analyze this area'}
          </button>
        )}
      </div>

      {msg && <p className="note">{msg}</p>}

      {scenes && scenes.length > 0 && (
        <>
          <p className="note" style={{ marginTop: 12 }}>
            {need === 2
              ? 'Pick two dates to compare — the earlier is used as "before".'
              : 'Pick the scene to analyse (lower cloud % is better).'}
          </p>
          <div className="scene-list">
            {scenes.map(s => (
              <button key={s.id} disabled={busy}
                className={sel.includes(s.id) ? 'scene sel' : 'scene'}
                onClick={() => toggleScene(s.id)}>
                {s.preview_url && <img src={s.preview_url} loading="lazy" alt="" />}
                <span className="scene-date">{s.datetime.slice(0, 10)}</span>
                <span className="scene-meta">{s.cloud_cover >= 0 ? `${s.cloud_cover}% cloud` : ''}
                  {s.platform ? ` · ${s.platform.replace('landsat-', 'Landsat ').replace('sentinel-', 'Sentinel-')}` : ''}</span>
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  )
}
