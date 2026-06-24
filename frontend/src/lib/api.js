export async function getSettings() { return (await fetch('/api/settings')).json() }
export async function saveSettings(s) {
  const fd = new FormData(); fd.append('settings', JSON.stringify(s))
  return (await fetch('/api/settings', { method: 'POST', body: fd })).json()
}
export async function getState() { return (await fetch('/api/state')).json() }
export async function densityMatrix() { return (await fetch('/api/density_matrix')).json() }
export async function getFolders() { return (await (await fetch('/api/folders')).json()).folders }
export async function defaultFolder() { return (await (await fetch('/api/default_folder')).json()).folder }
export async function setOutput(path) {
  const fd = new FormData(); fd.append('path', path || '')
  return (await fetch('/api/set_output', { method: 'POST', body: fd })).json()
}
export async function stage(files, folder) {
  const fd = new FormData(); fd.append('folder', folder || '')
  for (const f of files) fd.append('files', f)
  return (await (await fetch('/api/stage', { method: 'POST', body: fd })).json()).items
}
export async function analyzeOne(id, settings) {
  const fd = new FormData(); fd.append('id', id); fd.append('settings', JSON.stringify(settings))
  return (await fetch('/api/analyze_one', { method: 'POST', body: fd })).json()
}
export async function selectVersion(id, index) {
  const fd = new FormData(); fd.append('id', id); fd.append('index', index)
  return (await fetch('/api/select_version', { method: 'POST', body: fd })).json()
}
export async function override(id, method) {
  const fd = new FormData(); fd.append('id', id); fd.append('method', method)
  return (await fetch('/api/override', { method: 'POST', body: fd })).json()
}
export async function removeImage(id) {
  const fd = new FormData(); fd.append('id', id)
  return (await fetch('/api/remove', { method: 'POST', body: fd })).json()
}
export async function clearAnalysis(id) {
  const fd = new FormData(); fd.append('id', id)
  return (await fetch('/api/clear_analysis', { method: 'POST', body: fd })).json()
}
export async function clearAllAnalyses() {
  return (await fetch('/api/clear_all_analyses', { method: 'POST' })).json()
}
export async function clearAll() { return (await fetch('/api/clear', { method: 'POST' })).json() }
export function exportUrl(fmt) { return `/api/export?fmt=${fmt}` }
