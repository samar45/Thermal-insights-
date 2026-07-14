export const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8000'

export async function analyze(files, lens) {
  const form = new FormData()
  for (const f of files) form.append('files', f)
  if (lens) form.append('lens', lens)
  const resp = await fetch(`${API_BASE}/analyze`, { method: 'POST', body: form })
  if (!resp.ok) throw new Error(`analyze failed: ${resp.status} ${await resp.text()}`)
  return resp.json()
}
