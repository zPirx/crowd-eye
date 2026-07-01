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
export async function tag(id, x, y, kind) {
  const fd = new FormData(); fd.append('id', id); fd.append('x', x); fd.append('y', y); fd.append('kind', kind)
  return (await fetch('/api/tag', { method: 'POST', body: fd })).json()
}
export async function clearTags(id) {
  const fd = new FormData(); fd.append('id', id)
  return (await fetch('/api/clear_tags', { method: 'POST', body: fd })).json()
}
export async function getUiState() {
  return (await fetch('/api/ui_state')).json()
}
export async function saveUiState(ui) {
  const fd = new FormData(); fd.append('ui', JSON.stringify(ui))
  return (await fetch('/api/ui_state', { method: 'POST', body: fd })).json()
}
export async function upscale(id, factor, method = 'lanczos', tile = 512) {
  const fd = new FormData(); fd.append('id', id); fd.append('factor', factor); fd.append('method', method); fd.append('tile', tile)
  return (await fetch('/api/upscale', { method: 'POST', body: fd })).json()
}
export async function revertUpscale(id) {
  const fd = new FormData(); fd.append('id', id)
  return (await fetch('/api/revert_upscale', { method: 'POST', body: fd })).json()
}
export async function discardOriginal(id) {
  const fd = new FormData(); fd.append('id', id)
  return (await fetch('/api/discard_original', { method: 'POST', body: fd })).json()
}
export async function untag(id, index) {
  const fd = new FormData(); fd.append('id', id); fd.append('index', index)
  return (await fetch('/api/untag', { method: 'POST', body: fd })).json()
}
export async function stage(files, folder) {
  const fd = new FormData(); fd.append('folder', folder || '')
  for (const f of files) fd.append('files', f)
  return (await (await fetch('/api/stage', { method: 'POST', body: fd })).json()).items
}
export async function analyzeOne(id, settings, commit = false) {
  const fd = new FormData(); fd.append('id', id); fd.append('settings', JSON.stringify(settings))
  fd.append('commit', commit ? 'true' : 'false')
  return (await fetch('/api/analyze_one', { method: 'POST', body: fd })).json()
}
export async function commitPreview(id) {
  const fd = new FormData(); fd.append('id', id)
  return (await fetch('/api/commit_preview', { method: 'POST', body: fd })).json()
}
export async function selectCandidate(id, index) {
  const fd = new FormData(); fd.append('id', id); fd.append('index', index)
  return (await fetch('/api/select_candidate', { method: 'POST', body: fd })).json()
}
export async function discardPreview(id) {
  const fd = new FormData(); fd.append('id', id)
  return (await fetch('/api/discard_preview', { method: 'POST', body: fd })).json()
}
export async function selectVersion(id, index) {
  const fd = new FormData(); fd.append('id', id); fd.append('index', index)
  return (await fetch('/api/select_version', { method: 'POST', body: fd })).json()
}
export async function deleteVersion(id, index) {
  const fd = new FormData(); fd.append('id', id); fd.append('index', index)
  return (await fetch('/api/delete_version', { method: 'POST', body: fd })).json()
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

export async function rerenderHeat(id, version, heat_vmax, heat_gamma) {
  const fd = new FormData(); fd.append('id', id); fd.append('version', version)
  fd.append('heat_vmax', heat_vmax); fd.append('heat_gamma', heat_gamma)
  return (await fetch('/api/rerender_heat', { method: 'POST', body: fd })).json()
}

export async function optimize(id, settings) {
  const fd = new FormData(); fd.append('id', id); fd.append('settings', JSON.stringify(settings))
  return (await fetch('/api/optimize', { method: 'POST', body: fd })).json()
}
