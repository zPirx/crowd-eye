<script>
  import { onMount } from 'svelte'
  import * as api from './lib/api.js'

  let settings = $state({
    model: 'yolo11x.pt', conf: 0.1, imgsz: 1280, slice: 768, overlap: 0.2,
    mode: 'auto', density_model: 'DM-Count', density_weights: 'QNRF', full_res: true, threshold: 0.35, use_gpu: true,
    ratio: 5.0, heat_vmax: 0.3, output_dir: '', auto_load: true, make_preview: false, auto_analyze_on_upscale: true,
  })
  const YOLO_SIZES = [
    { label: "Nano", v: "yolo11n.pt" }, { label: "Small", v: "yolo11s.pt" },
    { label: "Medium", v: "yolo11m.pt" }, { label: "Large", v: "yolo11l.pt" },
    { label: "X-Large", v: "yolo11x.pt" }]
  const DEFAULT_SWEEP = { range_lo: 0.01, range_hi: 0.6, step: 0.05, method: 'current', pick: 'lowest' }
  let mode = $state('files')
  let fileList = $state([])
  let folder = $state('')
  let folders = $state([])
  let images = $state([])
  let analyzing = $state(false)
  let current = $state(null)
  let imgLoading = $state({})
  let _uiReady = $state(false)
  let _fold = $state({})
  function persistUI() {
    api.saveUiState({ uiPill, uiBtn, uiSel, uiSbtn, uiMode, uiKnob, zoom, lbId: lightbox?.id ?? null, fold: { ..._fold } })
  }
  function foldSave(k, open) { _fold = { ..._fold, [k]: open }; if (_uiReady) persistUI() }
  let uiPill = $state(11.5), uiBtn = $state(13), uiSel = $state(13)
  let uiSbtn = $state(12), uiMode = $state(12.5), uiKnob = $state(13)
  $effect(() => {
    const r = document.documentElement.style
    r.setProperty("--pill-size", uiPill + "px")
    r.setProperty("--btn-size", uiBtn + "px")
    r.setProperty("--sel-size", uiSel + "px")
    r.setProperty("--sbtn-size", uiSbtn + "px")
    r.setProperty("--mode-size", uiMode + "px")
    r.setProperty("--knob-size", uiKnob + "px")
    zoom; lightbox
    if (_uiReady) persistUI()
  })
  let progress = $state({ done: 0, total: 0 })
  let status = $state('')
  let lightbox = $state(null)
  let _pendingLb = null
  let tagMode = $state(false)
  let tagKind = $state('add')
  let zoom = $state(1)
  let dragover = $state(false)
  let fileInput = $state(null)
  let dmatrix = $state({ 'DM-Count': ['QNRF','SHA','SHB'] })
  let dl = $state(null)   // {done,total,current,size_mb,path,status}

  let anyAnalyzed = $derived(images.some(i => i.analyzed && !i.error))
  let linkedAll = $derived(images.filter(i => i.linked))
  let linked = $derived(images.filter(i => i.linked && i.analyzed && !i.error))
  function stat(arr) {
    if (!arr.length) return null
    const sum = arr.reduce((a, b) => a + b, 0)
    return { avg: Math.round(sum / arr.length), min: Math.min(...arr), max: Math.max(...arr) }
  }
  let detStats = $derived(stat(linked.map(i => i.det_count)))
  let densStats = $derived(stat(linked.map(i => i.density_count)))
  function label(m) { return m === 'detection' ? 'Detection' : 'Heatmap' }

  function fromPublic(it) {
    const _curve = it.sweep || null
    const _dense = it.density_sweep ? { combos: it.density_sweep.combos || [], running: false } : null
    return { ...it, linked: false, showOriginal: false, _curve, _dense,
             local: { conf: it.settings?.conf ?? settings.conf,
                      imgsz: it.settings?.imgsz ?? settings.imgsz,
                      slice: it.settings?.slice ?? settings.slice,
                      heat_vmax: it.settings?.heat_vmax ?? settings.heat_vmax,
                      model: it.settings?.model ?? settings.model,
                      density_model: it.settings?.density_model ?? settings.density_model,
                      density_weights: it.settings?.density_weights ?? settings.density_weights,
                      mode: it.method || (it.settings?.mode ?? settings.mode ?? 'auto'),
                      sweep: { ...DEFAULT_SWEEP, ...(it.settings?.sweep || {}) } } }
  }

  onMount(async () => {
    try { settings = { ...settings, ...(await api.getSettings()) } } catch {}
    try {
      const u = await api.getUiState()
      if (u.uiPill != null) uiPill = u.uiPill
      if (u.uiBtn != null) uiBtn = u.uiBtn
      if (u.uiSel != null) uiSel = u.uiSel
      if (u.uiSbtn != null) uiSbtn = u.uiSbtn
      if (u.uiMode != null) uiMode = u.uiMode
      if (u.uiKnob != null) uiKnob = u.uiKnob
      if (u.fold) _fold = { ..._fold, ...u.fold }
      if (u.zoom != null) zoom = u.zoom
      _pendingLb = u.lbId ?? null
    } catch {}
    _uiReady = true
    try { folders = await api.getFolders() } catch {}
    try { dmatrix = await api.densityMatrix() } catch {}
    // Restore persisted items (survives refresh + backend restart).
    try {
      const st = await api.getState()
      if (st.items && st.items.length) images = st.items.map(fromPublic)
      if (_pendingLb) { const it = images.find(i => i.id === _pendingLb); if (it) openLightbox(it); _pendingLb = null }
    } catch {}
    // Auto-load default folder: appends any NEW unanalyzed images (dedups).
    try {
      const def = await api.defaultFolder()
      if (def) {
        folder = def; mode = 'folder'
        if (settings.auto_load) {
          try { await doStage([], def) } catch (e) { status = 'Auto-load: ' + e }
        }
      }
    } catch (e) { status = 'Startup error: ' + e }
  })

  function seed(it) {
    return { ...it, linked: false, showOriginal: false,
             local: { conf: settings.conf, imgsz: settings.imgsz, model: settings.model,
                      slice: settings.slice, heat_vmax: settings.heat_vmax,
                      density_model: settings.density_model, density_weights: settings.density_weights,
                      mode: settings.mode || 'auto', sweep: { ...DEFAULT_SWEEP } } }
  }
  function onFiles(e) { fileList = Array.from(e.target.files) }
  async function doStage(files, fld) {
    status = 'Loading...'
    const items = await api.stage(files, fld)
    for (const it of items) images = [...images, seed(it)]
    status = ''
  }
  async function loadStaged() {
    if (mode === 'files') { await doStage(fileList, ''); fileList = []; if (fileInput) fileInput.value = '' }
    else { await doStage([], folder) }
  }
  function onDrop(e) {
    e.preventDefault(); dragover = false
    const f = Array.from(e.dataTransfer.files).filter(x => x.type.startsWith('image/'))
    if (f.length) fileList = [...fileList, ...f]
  }
  function effSettings(img) { return { ...settings, ...img.local } }

  async function analyzeAll() {
    if (!images.length) { status = 'Nothing to analyze'; return }
    analyzing = true; progress = { done: 0, total: images.length }
    for (const img of images) {
      current = img.id; status = 'Analyzing ' + (progress.done + 1) + '/' + progress.total + ': ' + img.name
      const res = await api.analyzeOne(img.id, effSettings(img), true)
      if (res && res.error === 'unknown id') {
        analyzing = false; current = null
        status = 'Session was reset - reloading gallery...'
        await resyncGallery(); return
      }
      images = images.map(i => i.id === img.id ? { ...i, error: null, ...res, local: { ...i.local, mode: res.method || i.local?.mode, heat_vmax: res.heat_vmax ?? i.local?.heat_vmax, heat_gamma: res.heat_gamma ?? i.local?.heat_gamma } } : i)
      progress = { ...progress, done: progress.done + 1 }
    }
    current = null; analyzing = false; status = 'Done - ' + progress.total + ' analyzed'
  }
  async function reanalyzeOne(img) {
    current = img.id; status = 'Analyzing ' + img.name + '...'
    let res = await api.analyzeOne(img.id, effSettings(img), !settings.make_preview)
    if (res && res.error === 'unknown id') {
      // backend restarted - re-sync gallery and abort gracefully
      current = null
      status = 'Session was reset - reloading gallery...'
      await resyncGallery()
      return
    }
    imgLoading = { ...imgLoading, [img.id]: true }
    images = images.map(i => i.id === img.id ? { ...i, error: null, ...res, local: { ...i.local, mode: res.method || i.local?.mode, heat_vmax: res.heat_vmax ?? i.local?.heat_vmax, heat_gamma: res.heat_gamma ?? i.local?.heat_gamma } } : i)
    current = null; status = ''
  }

  async function optimizeOne(img) {
    // Confidence analysis: sweep conf across the range and chart count vs conf.
    current = img.id; status = 'Analyzing confidence for ' + img.name + '...'
    let res = await api.optimize(img.id, effSettings(img))
    if (res && res.error === 'unknown id') {
      current = null
      status = 'Session was reset - reloading gallery...'
      await resyncGallery()
      return
    }
    imgLoading = { ...imgLoading, [img.id]: true }
    images = images.map(i => {
      if (i.id !== img.id) return i
      const local = { ...i.local }
      if (res.conf_used != null) { local.conf = res.conf_used; local.mode = 'detection' }
      return { ...i, ...res, local, _curve: res.sweep || i._curve }
    })
    current = null
    status = res.conf_used != null
      ? 'Confidence analyzed for ' + img.name + ' - click a bar to choose a confidence'
      : (res.error ? 'Confidence analysis failed: ' + res.error : '')
  }

  function barH(count, items) {
    const max = Math.max(1, ...items.map(p => p.count || 0))
    return Math.round((count || 0) / max * 100)
  }
  async function applyConf(img, idx, conf) {
    // Instant: switch to the pre-rendered candidate for this confidence (no re-run).
    img.local.conf = conf; img.local.mode = 'detection'
    const res = await api.selectCandidate(img.id, idx)
    if (res && res.error) { status = res.error; return }
    images = images.map(i => i.id === img.id ? { ...i, ...res, _live: null } : i)
  }
  async function applyDensity(img, idx, model, weights) {
    // Instant: switch to the pre-rendered candidate for this model/weights combo.
    img.local.density_model = model; img.local.density_weights = weights; img.local.mode = 'density'
    const res = await api.selectCandidate(img.id, idx)
    if (res && res.error) { status = res.error; return }
    images = images.map(i => i.id === img.id ? { ...i, ...res, _live: null } : i)
  }
  async function commitToHistory(img) {
    const res = await api.commitPreview(img.id)
    if (res && res.error) { status = res.error; return }
    images = images.map(i => i.id === img.id ? { ...i, ...res } : i)
    status = 'Added to history (v' + res.current + ')'
  }
  async function dropPreview(img) {
    const res = await api.discardPreview(img.id)
    images = images.map(i => i.id === img.id ? { ...i, ...res } : i)
    status = 'Preview discarded'
  }

  function setDense(id, patch) {
    images = images.map(i => i.id === id ? { ...i, _dense: { ...(i._dense || { combos: [] }), ...patch } } : i)
  }
  async function optimizeDensityOne(img) {
    // Heatmap model analysis: stream each combo as it finishes, chart them.
    current = img.id
    status = 'Analyzing heatmap models for ' + img.name + '...'
    setDense(img.id, { running: true, done: 0, total: 0, current: '', combos: [] })
    const fd = new FormData()
    fd.append('id', img.id); fd.append('settings', JSON.stringify(effSettings(img)))
    const resp = await fetch('/api/optimize_density', { method: 'POST', body: fd })
    const reader = resp.body.getReader(); const dec = new TextDecoder()
    let buf = '', final = null
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buf += dec.decode(value, { stream: true })
      const lines = buf.split('\n'); buf = lines.pop()
      for (const ln of lines) {
        if (!ln.trim()) continue
        let m; try { m = JSON.parse(ln) } catch { continue }
        if (m.error === 'unknown id') {
          current = null; status = 'Session was reset - reloading gallery...'
          await resyncGallery(); return
        }
        if (m.phase === 'complete') { final = m.result; continue }
        const cur = m.current || (m.model ? m.model + '/' + m.weights : '')
        if (m.status === 'done' || m.status === 'failed') {
          const im = images.find(i => i.id === img.id)
          const combos = [...(im?._dense?.combos || []),
                          { model: m.model, weights: m.weights, count: m.count, error: m.error, overlay: m.overlay }]
          images = images.map(i => i.id === img.id
            ? { ...i, _dense: { ...(i._dense || { combos: [] }), done: m.done, total: m.total, current: cur, running: true, combos },
                _live: m.overlay || i._live }   // show this combo's overlay as it lands
            : i)
          status = 'Heatmap models ' + m.done + '/' + m.total + ' · ' + cur +
                   (m.count != null ? ' → ' + m.count : ' (failed)')
        } else {
          setDense(img.id, { done: m.done, total: m.total, current: cur })
          status = 'Heatmap models ' + m.done + '/' + m.total + ' · testing ' + cur + '…'
        }
      }
    }
    if (final) {
      imgLoading = { ...imgLoading, [img.id]: true }
      images = images.map(i => {
        if (i.id !== img.id) return i
        const local = { ...i.local }
        const w = final.density_sweep?.winner
        if (w) { local.density_model = w.model; local.density_weights = w.weights; local.mode = 'density' }
        return { ...i, ...final, local, _dense: { ...(i._dense || {}), running: false }, _live: null }
      })
      const ds = final.density_sweep
      status = ds
        ? 'Heatmap consensus for ' + img.name + ': median ' + ds.median + ' (' + ds.min + '–' + ds.max + ') - click a bar to pick a model'
        : (final.error ? 'Heatmap analysis failed: ' + final.error : '')
    }
    current = null
  }
  async function resyncGallery() {
    // Rebuild gallery from whatever the backend currently has.
    try {
      const st = await api.getState()
      images = (st.items || []).map(fromPublic)
      const def = await api.defaultFolder()
      if (def && settings.auto_load) { folder = def; await doStage([], def) }
      status = 'Gallery reloaded.'
    } catch (e) { status = 'Reload failed: ' + e }
  }
  async function gotoVersion(img, idx0) {
    if (idx0 < 0 || idx0 >= img.total) return
    const res = await api.selectVersion(img.id, idx0)
    images = images.map(i => i.id === img.id ? { ...i, error: null, ...res, local: { ...i.local, mode: res.method || i.local?.mode, heat_vmax: res.heat_vmax ?? i.local?.heat_vmax, heat_gamma: res.heat_gamma ?? i.local?.heat_gamma } } : i)
    if (lightbox && lightbox.id === img.id) lightbox = { ...lightbox, error: null, ...res, overlay: (res.overlay || lightbox.overlay) + "?t=" + Date.now(), local: { ...lightbox.local, mode: res.method || lightbox.local?.mode, heat_vmax: res.heat_vmax ?? lightbox.local?.heat_vmax, heat_gamma: res.heat_gamma ?? lightbox.local?.heat_gamma } }
  }
  function setTileMode(id, mode) {
    images = images.map(i => i.id === id ? { ...i, local: { ...i.local, mode } } : i)
    if (lightbox && lightbox.id === id) lightbox = { ...lightbox, local: { ...lightbox.local, mode } }
  }
  function setMethodLocal(id, method) {
    // instant: just swap which cached overlay we show, then tell backend
    images = images.map(i => {
      if (i.id !== id) return i
      const overlay = method === 'detection' ? i.overlay_det : i.overlay_dens
      const count = method === 'detection' ? i.det_count : i.density_count
      return { ...i, method, overlay, count, local: { ...i.local } }
    })
    api.override(id, method)
    if (lightbox && lightbox.id === id) {
      const im = images.find(i => i.id === id)
      lightbox = { ...lightbox, ...im }
    }
  }
  async function removeImg(id) { await api.removeImage(id); images = images.filter(i => i.id !== id) }
  async function removeAll() { await api.clearAll(); images = []; status = 'All removed' }
  async function clearAnalysis(img) {
    const res = await api.clearAnalysis(img.id)
    images = images.map(i => i.id === img.id ? { ...i, overlay: null, overlay_det: null, overlay_dens: null, det_count: null, density_count: null, count: null, method: null, has_result: false, analyzed: false, total: 0, current: 0, _curve: null, ...res, showOriginal: false } : i)
  }
  async function clearAllAnalyses() {
    const res = await api.clearAllAnalyses()
    if (res.items) images = images.map(i => {
      const m = res.items.find(x => x.id === i.id)
      return m ? { ...i, ...m, showOriginal: false } : i
    })
    status = 'All analyses cleared'
  }
  function toggleLink(id) { images = images.map(i => i.id === id ? { ...i, linked: !i.linked } : i) }
  function linkAll(v) { images = images.map(i => ({ ...i, linked: v })) }
  function toggleOriginal(id) { images = images.map(i => i.id === id ? { ...i, showOriginal: !i.showOriginal } : i) }
  async function downloadModels() {
    dl = { done: 0, total: 0, current: 'starting', status: 'downloading' }
    const res = await fetch('/api/download_models')
    const reader = res.body.getReader()
    const dec = new TextDecoder()
    let buf = ''
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buf += dec.decode(value, { stream: true })
      const lines = buf.split('\n'); buf = lines.pop()
      for (const ln of lines) {
        if (ln.trim()) { try { dl = JSON.parse(ln) } catch {} }
      }
    }
    dl = { ...dl, status: 'complete' }
    setTimeout(() => { dl = null }, 4000)
  }
  function applyToAll() {
    images = images.map(i => ({ ...i, local: {
      conf: settings.conf, imgsz: settings.imgsz, slice: settings.slice, model: settings.model,
      heat_vmax: settings.heat_vmax, density_model: settings.density_model,
      density_weights: settings.density_weights, mode: settings.mode,
      sweep: { ...DEFAULT_SWEEP, ...(i.local?.sweep || {}) } } }))
    status = 'Settings applied to all images'
  }

  async function rerenderHeat(img) {
    if (!img.has_result || (img.density_count == null && img.method !== "density")) return
    const v = img.current - 1
    const res = await api.rerenderHeat(img.id, v, img.local.heat_vmax, img.local.heat_gamma ?? 0.6)
    if (res.needs_reanalyze) { img._heat_stale = true; images = images.map(i => i.id===img.id ? {...i} : i); return }
    img._heat_stale = false
    const od = res.overlay_dens
    images = images.map(i => i.id===img.id ? {...i, overlay_dens: od, overlay: (i.method==="density"? od : i.overlay)} : i)
    if (lightbox && lightbox.id===img.id) lightbox = {...lightbox, overlay_dens: od, overlay: (lightbox.method==="density"? od : lightbox.overlay)}
  }
  let _heatT
  function rerenderHeatDebounced(img) { clearTimeout(_heatT); _heatT = setTimeout(() => rerenderHeat(img), 30) }

  async function doUpscale(img) {
    const f = img.local?.upscale_factor ?? 1.5
    const meth = img.local?.upscale_method ?? "lanczos"
    const tile = img.local?.upscale_tile ?? 512
    imgLoading = { ...imgLoading, [img.id]: true }
    const res = await api.upscale(img.id, f, meth, tile)
    imgLoading = { ...imgLoading, [img.id]: false }
    if (res && !res.error) { images = images.map(i => i.id === res.id ? { ...i, ...res } : i); if (lightbox && lightbox.id === res.id) { const ov = res.method === 'detection' ? res.overlay_det : res.method === 'density' ? res.overlay_dens : res.overlay; lightbox = { ...lightbox, ...res, overlay: (ov || res.original) + '?t=' + Date.now() } } status = 'Upscaled ' + img.name }
    else status = 'Upscale failed: ' + (res?.error || 'unknown')
  }
  async function doRevertUpscale(img) {
    const res = await api.revertUpscale(img.id)
    if (res && !res.error) {
      const bust = "?t=" + Date.now()
      const od = (res.overlay_det || "") + bust
      const ov = (res.overlay_dens || "") + bust
      images = images.map(i => i.id === res.id
        ? { ...i, ...res, overlay_det: od, overlay_dens: ov,
            overlay: (res.method === "density" ? ov : od) }
        : i)
      if (lightbox && lightbox.id === res.id)
        lightbox = { ...lightbox, ...res, overlay_det: od, overlay_dens: ov,
                     overlay: (res.method === "density" ? ov : od) }
    }
    return
    if (res && !res.error) { images = images.map(i => i.id === res.id ? { ...i, ...res } : i); if (lightbox && lightbox.id === res.id) lightbox = { ...lightbox, ...res }; status = 'Reverted to original' }
  }
  async function persist() { await api.saveSettings(settings); await api.setOutput(settings.output_dir); status = 'Settings saved' }
  async function refreshFolders() { folders = await api.getFolders() }
  function openLightbox(i) { lightbox = { ...i, overlay: i.overlay || i.image || i.original } }
  function switchLightbox(delta) {
    if (!lightbox) return
    const idx = images.findIndex(i => i.id === lightbox.id)
    const ni = idx + delta
    if (ni < 0 || ni >= images.length) return
    lightbox = { ...images[ni], overlay: images[ni].overlay || images[ni].image || images[ni].original }
  }
  let lbIdx = $derived(lightbox ? images.findIndex(i => i.id === lightbox.id) : -1)

  // Map a click on the contain-fit image to normalized image coords (0..1),
  // accounting for letterbox bars (object-fit: contain).
  function imgClickNorm(e) {
    const img = document.getElementById('lightbox-img')
    if (!img) return null
    const r = img.getBoundingClientRect()
    const nw = img.naturalWidth, nh = img.naturalHeight
    if (!nw || !nh) return null
    const scale = Math.min(r.width / nw, r.height / nh)
    const dw = nw * scale, dh = nh * scale
    const offX = (r.width - dw) / 2, offY = (r.height - dh) / 2
    const px = e.clientX - r.left - offX, py = e.clientY - r.top - offY
    if (px < 0 || py < 0 || px > dw || py > dh) return null
    return { x: px / dw, y: py / dh }
  }
  async function onImgClick(e) {
    if (!tagMode || !lightbox) return
    const n = imgClickNorm(e); if (!n) return
    const res = await api.tag(lightbox.id, n.x, n.y, tagKind)
    if (res && !res.error) { lightbox = { ...lightbox, ...res }; syncImg(res) }
  }
  async function removeTag(tagId) {
    if (!lightbox) return
    const idx = (lightbox.tags || []).findIndex(t => t.id === tagId)
    if (idx < 0) return
    const res = await api.untag(lightbox.id, idx)
    if (res && !res.error) { lightbox = { ...lightbox, ...res }; syncImg(res) }
  }
  async function reanalyzeLb() {
    if (!lightbox) return
    await reanalyzeOne(lightbox)
    const m = images.find(i => i.id === lightbox.id)
    if (m) {
      // resolved method should drive the Adjust tab: drop the sticky tab so tabForMode re-derives
      const nl = { ...(lightbox.local || {}), ...(m.local || {}) }
      delete nl.adjust_tab
      lightbox = { ...lightbox, ...m, local: nl }
    }
  }
  function setMethodLb(method) {
    if (!lightbox) return
    const keepMode = lightbox.local?.mode
    setMethodLocal(lightbox.id, method)
    const overlay = method === 'detection' ? lightbox.overlay_det : lightbox.overlay_dens
    const count = method === 'detection' ? lightbox.det_count : lightbox.density_count
    lightbox = { ...lightbox, method, overlay, count, local: { ...lightbox.local, mode: keepMode } }
  }
  function tabForMode(lb) {
    const m = lb.local?.mode || "auto"
    if (m === "detection") return "det"
    if (m === "density") return "heat"
    // auto: follow whatever the analysis resolved to, else default detection
    return lb.method === "density" ? "heat" : "det"
  }
  function setModeLb(mode) {
    if (!lightbox) return
    const nl = { ...(lightbox.local || {}), mode }
    nl.adjust_tab = mode === "detection" ? "det" : mode === "density" ? "heat" : (nl.adjust_tab || tabForMode(lightbox))
    lightbox = { ...lightbox, local: nl }
    // mode select swaps the shown overlay; auto restores the auto-routed method
    const want = mode === "auto" ? lightbox.auto_method : mode
    if (want === "detection" && lightbox.det_count != null) setMethodLb("detection")
    else if (want === "density" && lightbox.density_count != null) setMethodLb("density")
  }
  function setAdjustTab(tab) {
    if (!lightbox) return
    lightbox = { ...lightbox, local: { ...(lightbox.local || {}), adjust_tab: tab } }
  }
  async function optimizeLb() {
    if (!lightbox) return
    await optimizeOne(lightbox)
    const m = images.find(i => i.id === lightbox.id)
    if (m) lightbox = { ...lightbox, ...m }
  }
  async function optimizeDensityLb() {
    if (!lightbox) return
    await optimizeDensityOne(lightbox)
    const m = images.find(i => i.id === lightbox.id)
    if (m) lightbox = { ...lightbox, ...m }
  }
  async function applyConfLb(i, conf) {
    if (!lightbox) return
    await applyConf(lightbox, i, conf)
    const m = images.find(it => it.id === lightbox.id)
    if (m) lightbox = { ...lightbox, ...m }
  }
  async function applyDensityLb(i, model, weights) {
    if (!lightbox) return
    await applyDensity(lightbox, i, model, weights)
    const m = images.find(it => it.id === lightbox.id)
    if (m) lightbox = { ...lightbox, ...m }
  }
  async function deleteVersionLb() {
    if (!lightbox || lightbox.total <= 1) return
    const res = await api.deleteVersion(lightbox.id, lightbox.current - 1)
    if (res && !res.error) {
      images = images.map(i => i.id === res.id ? { ...i, ...res } : i)
      lightbox = { ...lightbox, ...res, overlay: (res.overlay || lightbox.overlay) + "?t=" + Date.now() }
      status = "Version removed"
    } else if (res?.error) { status = res.error }
  }
  async function gotoVersionLb(idx0) {
    if (!lightbox) return
    await gotoVersion(lightbox, idx0)
    const m = images.find(it => it.id === lightbox.id)
    if (m) lightbox = { ...lightbox, ...m }
  }
  async function clearTags() {
    if (!lightbox) return
    const res = await api.clearTags(lightbox.id)
    if (res && !res.error) { lightbox = { ...lightbox, ...res }; syncImg(res) }
  }
  function syncImg(res) {
    images = images.map(i => i.id === res.id ? { ...i, ...res } : i)
  }
  let mid = false, mx = 0, my = 0, ml = 0, mt = 0
  function midDown(e) {
    if (e.button !== 1) return
    e.preventDefault(); mid = true
    mx = e.clientX; my = e.clientY
    ml = e.currentTarget.scrollLeft; mt = e.currentTarget.scrollTop
  }
  function midMove(e) {
    if (!mid) return
    e.currentTarget.scrollLeft = ml - (e.clientX - mx)
    e.currentTarget.scrollTop = mt - (e.clientY - my)
  }
  function midUp() { mid = false }
  function goFullscreen() {
    const el = document.querySelector('.lightbox-inner')
    if (el && el.requestFullscreen) el.requestFullscreen()
  }
  function tileSrc(img) {
    if (img.showOriginal) return img.original
    if (img._live) return img._live          // live candidate during a sweep
    if (!img.has_result || !img.overlay) return img.original
    return img.overlay
  }
</script>

<header class="topbar">
  <span class="logo">&#9676;</span>
  <h1>Crowd Counter</h1>
</header>

<main>
  <aside class="sidebar">
    <div class="card">
      <h3>Add images</h3>
      <div class="segmented mode">
        <button class:active={mode==='files'} onclick={() => mode='files'}>Files</button>
        <button class:active={mode==='folder'} onclick={() => mode='folder'}>Server folder</button>
      </div>
      {#if mode === 'files'}
        <div class="dropzone" class:over={dragover} role="button" tabindex="0"
             ondragover={e => { e.preventDefault(); dragover = true }}
             ondragleave={() => dragover = false} ondrop={onDrop}
             onkeydown={e => { if (e.key === 'Enter') fileInput.click() }}
             onclick={() => fileInput.click()}>
          <span class="dz-icon">&#8595;</span>
          <span>Drag &amp; drop, or click to browse</span>
          {#if fileList.length}<span class="dz-count">{fileList.length} file(s) selected</span>{/if}
        </div>
        <input type="file" multiple accept="image/*" bind:this={fileInput} onchange={onFiles} style="display:none" />
      {:else}
        <label class="field"><span>Folder on server</span>
          <select bind:value={folder}>
            <option value="">- choose -</option>
            {#each folders as f}<option value={f}>{f}</option>{/each}
          </select></label>
        <button class="ghost" onclick={refreshFolders}>Reload folders</button>
        <label class="checkrow"><input type="checkbox" bind:checked={settings.auto_load} /> Auto-load this folder on start</label>
      {/if}
      <button class="primary wide" onclick={loadStaged}
              disabled={mode==='files' ? !fileList.length : !folder}>+ Load into gallery</button>
    </div>

    <div class="card">
      <h3>Default settings</h3>
      <label class="field"><span>Analysis mode</span>
        <div class="segmented mode">
          <button class:active={settings.mode==='auto'} onclick={() => settings.mode='auto'}>Auto</button>
          <button class:active={settings.mode==='detection'} onclick={() => settings.mode='detection'}>Detection</button>
          <button class:active={settings.mode==='density'} onclick={() => settings.mode='density'}>Heatmap</button>
        </div></label>
      <label class="checkrow"><input type="checkbox" bind:checked={settings.make_preview} /> Preview before saving</label>
      <label class="checkrow"><input type="checkbox" bind:checked={settings.auto_analyze_on_upscale} /> Auto-analyze after upscale</label>
      <details open={_fold.det ?? false} ontoggle={(e)=>foldSave("det",e.target.open)}><summary>Detection</summary>
        <label class="field"><span>YOLO model</span>
          <select bind:value={settings.model}>
            {#each ['yolo11n.pt','yolo11s.pt','yolo11m.pt','yolo11l.pt','yolo11x.pt'] as m}
              <option value={m}>{m}</option>{/each}</select></label>
        <label class="field"><span>Confidence - {settings.conf}</span>
          <input type="range" min="0.01" max="0.9" step="0.01" bind:value={settings.conf} /></label>
        <label class="field"><span>Per-tile size - {settings.imgsz}</span>
          <input type="range" min="640" max="2048" step="64" bind:value={settings.imgsz} /></label>
        <label class="field"><span>Tile size - {settings.slice}</span>
          <input type="range" min="256" max="1280" step="64" bind:value={settings.slice} /></label>
        <label class="field"><span>Tile overlap - {settings.overlap}</span>
          <input type="range" min="0" max="0.5" step="0.05" bind:value={settings.overlap} /></label>
      </details>
      <details open={_fold.heat ?? false} ontoggle={(e)=>foldSave("heat",e.target.open)}><summary>Heatmap (density)</summary>
        <label class="field"><span>Model</span>
          <select bind:value={settings.density_model}
            onchange={() => { const v = dmatrix[settings.density_model] || []; if (!v.includes(settings.density_weights)) settings.density_weights = v[0] }}>
            {#each Object.keys(dmatrix) as m}<option value={m}>{m}</option>{/each}</select></label>
        <label class="field"><span>Weights</span>
          <select bind:value={settings.density_weights}>
            {#each (dmatrix[settings.density_model] || []) as w}<option value={w}>{w}</option>{/each}</select></label>
        <label class="checkrow"><input type="checkbox" bind:checked={settings.full_res} /> Full-resolution</label>
        <label class="field"><span>Heatmap scale (vmax) - {settings.heat_vmax}</span>
          <input type="range" min="0.01" max="1.0" step="0.01" bind:value={settings.heat_vmax} />
          <small class="hint">Lower = more intense (red sooner) &middot; Higher = cooler (needs denser crowd for red)</small></label>
      </details>
      <details open={_fold.route ?? false} ontoggle={(e)=>foldSave("route",e.target.open)}><summary>Routing and device</summary>
        <label class="field"><span>Density/detection ratio - {settings.ratio}</span>
          <input type="range" min="1.5" max="15" step="0.5" bind:value={settings.ratio} /></label>
        <label class="checkrow"><input type="checkbox" bind:checked={settings.use_gpu} /> Use GPU if available</label>
      </details>
      <details open={_fold.iface ?? false} ontoggle={(e)=>foldSave("iface",e.target.open)}><summary>Interface</summary>
        <label class="field"><span>Pill size - {uiPill}px</span>
          <input type="range" min="8" max="18" step="0.5" bind:value={uiPill} /></label>
        <label class="field"><span>Button size - {uiBtn}px</span>
          <input type="range" min="9" max="20" step="0.5" bind:value={uiBtn} /></label>
        <label class="field"><span>Dropdown size - {uiSel}px</span>
          <input type="range" min="9" max="20" step="0.5" bind:value={uiSel} /></label>
        <label class="field"><span>Small button size - {uiSbtn}px</span>
          <input type="range" min="8" max="18" step="0.5" bind:value={uiSbtn} /></label>
        <label class="field"><span>Mode selector size - {uiMode}px</span>
          <input type="range" min="9" max="18" step="0.5" bind:value={uiMode} /></label>
        <label class="field"><span>Slider knob size - {uiKnob}px</span>
          <input type="range" min="8" max="22" step="1" bind:value={uiKnob} /></label>
        <div class="ui-preview">
          <span class="preview-label">Preview</span>
          <div class="preview-row">
            <span class="pill det">Detection - 42</span>
            <select><option>Dropdown</option></select>
          </div>
          <button class="primary">Big button</button>
          <div class="segmented mode sm" style="width:100%">
            <button class="active">Auto</button><button>Det</button><button>Heat</button></div>
          <input type="range" min="0" max="10" value="5" style="width:100%" />
        </div>
      </details>
      <details open={_fold.output ?? false} ontoggle={(e)=>foldSave("output",e.target.open)}><summary>Output</summary>
        <label class="field"><span>Save analyzed images to folder</span>
          <input type="text" bind:value={settings.output_dir} placeholder="/home/dave/Progs/top-counter/output" /></label>
        <small class="hint">Leave empty to keep results in temp only.</small>
      </details>
      <button class="ghost wide" onclick={applyToAll}>Apply settings to all images</button>
      <button class="ghost wide" onclick={persist}>Save settings</button>
    </div>

    <div class="card">
      <h3>Models</h3>
      <button class="ghost wide" onclick={downloadModels}
        disabled={dl && dl.status !== 'complete'}>
        {dl && dl.status !== 'complete' ? 'Downloading…' : '⬇ Download all models'}</button>
      {#if dl}
        <div class="dl-prog">
          <div class="bar"><div class="fill" style="width:{dl.total ? (dl.done/dl.total*100):0}%"></div></div>
          {#if dl.status === 'complete'}
            <span class="muted small">All models ready ({dl.total}).</span>
          {:else}
            <span class="muted small">{dl.done}/{dl.total} · {dl.current}
              {#if dl.size_mb}(~{dl.size_mb} MB){/if} · {dl.status}</span>
            {#if dl.path}<span class="muted dl-path">{dl.path}</span>{/if}
          {/if}
        </div>
      {/if}
    </div>

    <div class="card summary">
      <h3>Linked location ({linkedAll.length})</h3>
      {#if !linkedAll.length}
        <p class="muted small">Tick "link to location" on images of the same place to see avg / min / max here.</p>
      {:else if !linked.length}
        <p class="muted small">{linkedAll.length} linked - analyze them to see stats.</p>
      {:else}
        <div class="stat-row">
          <div class="stat det"><h4>Detection</h4>
            {#if detStats}<span class="big-num">{detStats.avg}</span>
              <span class="muted mm">{detStats.min}-{detStats.max}</span>{/if}</div>
          <div class="stat dens"><h4>Heatmap</h4>
            {#if densStats}<span class="big-num">{densStats.avg}</span>
              <span class="muted mm">{densStats.min}-{densStats.max}</span>{/if}</div>
        </div>
      {/if}
    </div>
  </aside>

  <section class="results">
    <div class="gallery-header">
      <div class="gh-left">
        <span class="gh-count">{images.length}</span>
        <span class="gh-label">image{images.length === 1 ? '' : 's'}</span>
        {#if linkedAll.length}<span class="gh-linked">{linkedAll.length} linked</span>{/if}
        {#if status}<span class="gh-status-inline">{status}</span>{/if}
      </div>
      <div class="gh-actions">
        <button class="gh-btn primary" onclick={analyzeAll} disabled={analyzing}>
          {analyzing ? 'Analyzing...' : 'Analyze gallery'}</button>
        <button class="gh-btn" onclick={clearAllAnalyses} disabled={!anyAnalyzed}>Delete analyses</button>
        <button class="gh-btn" onclick={removeAll} disabled={!images.length}>Remove all</button>
        <span class="gh-sep"></span>
        <button class="gh-btn" onclick={() => linkAll(true)} disabled={!images.length}>Link all</button>
        <button class="gh-btn" onclick={() => linkAll(false)} disabled={!linkedAll.length}>Unlink</button>
        <span class="gh-sep"></span>
        <a href={api.exportUrl('csv')}><button class="gh-btn" disabled={!anyAnalyzed}>CSV</button></a>
        <a href={api.exportUrl('json')}><button class="gh-btn" disabled={!anyAnalyzed}>JSON</button></a>
      </div>
      <div class="gh-progress" class:active={analyzing}>
        <div class="fill" style="width:{analyzing && progress.total ? (progress.done/progress.total*100):0}%"></div>
      </div>
    </div>
    <div class="gallery">
      {#each images as img (img.id)}
        <div class="tile" class:analyzing={current === img.id} class:islinked={img.linked}>
          <div class="tile-img">
            {#if img.analyzed && img.total > 1}
              <div class="versions-top">
                <button class="vbtn" onclick={() => gotoVersion(img, img.current - 2)} disabled={img.current<=1}>&lsaquo;</button>
                <span>v{img.current}/{img.total}</span>
                <button class="vbtn" onclick={() => gotoVersion(img, img.current)} disabled={img.current>=img.total}>&rsaquo;</button>
              </div>
            {/if}
            <button class="img-btn" onclick={() => openLightbox(img)} title="Enlarge">
              <img src={tileSrc(img)} alt={img.name}
                onload={() => { imgLoading = { ...imgLoading, [img.id]: false } }} /></button>
            {#if img.linked}<span class="link-tag">linked</span>{/if}
            {#if img.has_result}
              <button class="toggle-orig" onclick={(e) => { e.stopPropagation(); toggleOriginal(img.id) }}>
                {img.showOriginal ? 'Show result' : 'Show original'}</button>{/if}
            {#if img.is_preview}<span class="preview-tag">preview · unsaved</span>{/if}
            <button class="remove" onclick={() => removeImg(img.id)} title="Remove">x</button>
          </div>
          <div class="tile-progress">
            <div class="bar"><div class="fill"
              style="width:{(current === img.id || imgLoading[img.id]) ? 100 : 0}%; opacity:{(current === img.id || imgLoading[img.id]) ? 1 : 0}"></div></div>
          </div>
          <div class="tile-body">
            <div class="tile-head">
              <span class="fname" title={img.name}>{img.name}</span>
              {#if img.has_result}
                <span class="pill {img.method === 'detection' ? 'det' : 'dens'}">{label(img.method)} - {img.count}</span>
              {:else if img.error}<span class="pill err" title={img.error}>error</span>
              {:else}<span class="pill idle">queued</span>{/if}
            </div>
            {#if img.error}
              <button class="primary wide" onclick={() => reanalyzeOne(img)}>Retry analysis</button>
              <p class="muted small err-msg">{img.error}</p>
            {/if}
            <div class="segmented mode sm tile-mode">
              <button class:active={img.local.mode==='auto'}
                onclick={() => { setTileMode(img.id,'auto'); const am=img.auto_method; if (am==='detection' && img.det_count!=null) setMethodLocal(img.id,'detection'); else if (am==='density' && img.density_count!=null) setMethodLocal(img.id,'density') }}>Auto</button>
              <button class:active={img.local.mode==='detection'} class:routed={img.auto_method==='detection'} class:unavail={img.det_count == null}
                onclick={() => { setTileMode(img.id,'detection'); if (img.det_count != null) setMethodLocal(img.id,'detection') }}>Detection</button>
              <button class:active={img.local.mode==='density'} class:routed={img.auto_method==='density'} class:unavail={img.density_count == null}
                onclick={() => { setTileMode(img.id,'density'); if (img.density_count != null) setMethodLocal(img.id,'density') }}>Heatmap</button>
            </div>
            <button class="primary wide analyze-btn" onclick={() => reanalyzeOne(img)}
                    disabled={current === img.id}>
              {current === img.id ? 'Analyzing…'
                : (settings.make_preview ? 'Analyze (preview)' : 'Analyze')}</button>
            {#if img.has_preview}
              <div class="preview-actions">
                <button class="primary commit" onclick={() => commitToHistory(img)}>✓ Add to history</button>
                <button class="ghost" onclick={() => dropPreview(img)}>Discard</button>
              </div>
            {/if}
            <details class="tune">
              <summary>Adjust ({img.local.mode || 'auto'})</summary>
              {#if (img.local.mode || 'auto') === 'detection' || (img.local.mode || 'auto') === 'auto'}
                <label class="field"><span>Confidence - {img.local.conf}</span>
                  <input type="range" min="0.01" max="0.9" step="0.01" bind:value={img.local.conf} /></label>
                <button class="ghost wide auto-tune" onclick={() => optimizeOne(img)}
                        disabled={current === img.id}>
                  {current === img.id ? 'Analyzing…' : 'Analyze confidence'}</button>
                {#if img._curve?.curve}
                  <div class="sweep-curve">
                    {#each img._curve.curve as pt, i}
                      <button type="button" class="sweep-pt"
                              class:win={pt.conf === img._curve.winner_conf}
                              class:cur={pt.conf === img.local.conf}
                              onclick={() => applyConf(img, i, pt.conf)}
                              title={'conf ' + pt.conf + ' → ' + pt.count + ' found (click to use)'}>
                        <span class="sp-bar" style="height:{barH(pt.count, img._curve.curve)}%"></span>
                        <span class="sp-conf">{pt.conf}</span>
                      </button>
                    {/each}
                  </div>
                  <small class="hint">Bars = confidences tested · height = people found · <b>click a bar to use it</b>. Filled = current confidence. Lower finds more (but double-counts); higher misses people.</small>
                {/if}
                <details class="tune auto-tune-settings">
                  <summary>Confidence sweep settings</summary>
                  <label class="field"><span>Range low - {img.local.sweep.range_lo}</span>
                    <input type="range" min="0.01" max="0.9" step="0.01" bind:value={img.local.sweep.range_lo} /></label>
                  <label class="field"><span>Range high - {img.local.sweep.range_hi}</span>
                    <input type="range" min="0.01" max="0.9" step="0.01" bind:value={img.local.sweep.range_hi} /></label>
                  <label class="field"><span>Step - {img.local.sweep.step}</span>
                    <input type="range" min="0.01" max="0.2" step="0.01" bind:value={img.local.sweep.step} /></label>
                  <label class="field"><span>Method</span>
                    <div class="segmented mode sm">
                      <button class:active={img.local.sweep.method==='current'} onclick={() => img.local.sweep.method='current'}>Current</button>
                      <button class:active={img.local.sweep.method==='knee'} onclick={() => img.local.sweep.method='knee'}>Knee</button>
                      <button class:active={img.local.sweep.method==='max'} onclick={() => img.local.sweep.method='max'}>Most</button>
                    </div></label>
                  <small class="hint">Current = keep your confidence, just chart the sweep · Knee = where the count flattens · Most = lowest conf (max boxes).</small>
                </details>
                <label class="field"><span>Detection model</span>
                  <select bind:value={img.local.model}>
                    {#each YOLO_SIZES as y}<option value={y.v}>{y.label}</option>{/each}</select></label>
                <label class="field"><span>Per-tile size - {img.local.imgsz}</span>
                  <input type="range" min="640" max="2048" step="64" bind:value={img.local.imgsz} /></label>
                <label class="field"><span>Tile size - {img.local.slice}</span>
                  <input type="range" min="256" max="1280" step="64" bind:value={img.local.slice} /></label>
              {/if}
              {#if (img.local.mode || 'auto') === 'density' || (img.local.mode || 'auto') === 'auto'}
                <label class="field"><span>Density model</span>
                  <select bind:value={img.local.density_model}
                    onchange={() => { const v = dmatrix[img.local.density_model] || []; if (!v.includes(img.local.density_weights)) img.local.density_weights = v[0] }}>
                    {#each Object.keys(dmatrix) as m}<option value={m}>{m}</option>{/each}</select></label>
                <label class="field"><span>Density weights</span>
                  <select bind:value={img.local.density_weights}>
                    {#each (dmatrix[img.local.density_model] || []) as w}<option value={w}>{w}</option>{/each}</select></label>
                <label class="field inline"><span>Scale {img.local.heat_vmax}</span>
                  <input type="range" min="0.01" max="1.0" step="0.01" bind:value={img.local.heat_vmax}
                         oninput={() => rerenderHeatDebounced(img)} /></label>
                <label class="field inline"><span>Gamma {(img.local.heat_gamma ?? 0.6).toFixed(2)}</span>
                  <input type="range" min="0.2" max="2.0" step="0.05" value={img.local.heat_gamma ?? 0.6}
                         oninput={(e) => { img.local.heat_gamma = parseFloat(e.target.value); rerenderHeatDebounced(img) }} /></label>
                {#if img._heat_stale}<small class="hint">Re-analyze in Heatmap mode to enable live tuning.</small>{/if}
                <button class="ghost wide auto-tune" onclick={() => optimizeDensityOne(img)}
                        disabled={current === img.id}
                        title="Runs every density model/weights combo - slow, may download weights">
                  {current === img.id ? 'Analyzing models…' : 'Analyze heatmap models'}</button>
                {#if img._dense?.combos?.length}
                  <div class="sweep-curve dense-curve">
                    {#each img._dense.combos as c, i}
                      <button type="button" class="sweep-pt"
                              class:win={img.density_sweep && c.model === img.density_sweep.winner.model && c.weights === img.density_sweep.winner.weights}
                              class:cur={c.model === img.local.density_model && c.weights === img.local.density_weights}
                              class:failed={c.error}
                              disabled={!!c.error}
                              onclick={() => applyDensity(img, i, c.model, c.weights)}
                              title={c.error ? c.model + '/' + c.weights + ' failed: ' + c.error : c.model + '/' + c.weights + ' → ' + c.count + ' (click to use)'}>
                        <span class="sp-bar" style="height:{barH(c.count, img._dense.combos)}%"></span>
                        <span class="sp-conf">{c.model[0]}{c.weights[2] ?? c.weights[0]}</span>
                      </button>
                    {/each}
                  </div>
                  <small class="hint">
                    {#if img._dense.running}Testing {img._dense.current}… ({img._dense.done}/{img._dense.total})
                    {:else if img.density_sweep}Consensus median {img.density_sweep.median} · range {img.density_sweep.min}–{img.density_sweep.max} across {img.density_sweep.n} models · <b>click a bar to pick a model</b>{/if}
                  </small>
                {/if}
              {/if}
            </details>
            <details class="tune upscale-box">
              <summary>Upscale {img.source?.kind === "upscaled" ? '(×' + img.source.factor + ' ' + img.source.method + ')' : ''}</summary>
              {#if img.source?.kind === "upscaled"}
                <div class="upscale-row">
                  <select class="method-sel" bind:value={img.local.upscale_method}>
                    <option value="lanczos">Lanczos</option>
                    <option value="bicubic">Bicubic</option>
                    <option value="bilinear">Bilinear</option>
                    <option value="esrgan">Real-ESRGAN (GPU)</option></select>
                  <button class="ghost" onclick={() => doRevertUpscale(img)} disabled={img.source?.kind !== "upscaled"}>Revert</button>
                </div>
              {:else}
                <label class="field"><span>Factor - ×{(img.local.upscale_factor ?? 1.5).toFixed(1)}</span>
                  <input type="range" min="1.1" max="4" step="0.1"
                         value={img.local.upscale_factor ?? 1.5}
                         oninput={(e) => { img.local.upscale_factor = parseFloat(e.target.value) }} /></label>
                <select class="method-sel" bind:value={img.local.upscale_method}>
                  <option value="lanczos">Lanczos</option>
                  <option value="bicubic">Bicubic</option>
                  <option value="bilinear">Bilinear</option>
                  <option value="esrgan">Real-ESRGAN (GPU)</option></select>
                <details class="adjust-box" open={_fold.up_adjust ?? false}
                         ontoggle={(e)=>foldSave("up_adjust", e.target.open)}>
                  <summary>{(img.local.upscale_method ?? "lanczos") === "esrgan" ? "Real-ESRGAN options" : "Options"}</summary>
                  {#if (img.local.upscale_method ?? "lanczos") === "esrgan"}
                    <label class="field"><span>Tile - {img.local.upscale_tile ?? 512}px</span>
                      <input type="range" min="128" max="1024" step="64"
                             value={img.local.upscale_tile ?? 512}
                             oninput={(e) => { img.local.upscale_tile = parseInt(e.target.value) }} /></label>
                    <small class="hint">Smaller tile = less VRAM, slower. GAN restores real detail.</small>
                  {:else}
                    <small class="hint">Classical resample - factor is the only parameter.</small>
                  {/if}
                </details>
                <button class="ghost wide" onclick={() => doUpscale(img)} disabled={imgLoading[img.id]}>
                  {imgLoading[img.id] ? 'Upscaling...' : 'Upscale image'}</button>
              {/if}
            </details>
            <button class="ghost wide del-analysis" onclick={() => clearAnalysis(img)}
                    disabled={!img.analyzed}>Delete history</button>
            <label class="checkrow link-check">
              <input type="checkbox" checked={img.linked} onchange={() => toggleLink(img.id)} /> link to location</label>
          </div>
        </div>
      {/each}
    </div>
  </section>
</main>

{#if lightbox}
  <div class="lightbox" role="presentation" onclick={() => lightbox = null}>
    <div class="lightbox-inner" role="presentation" onclick={e => e.stopPropagation()}>
      <div class="lightbox-bar">
        <span class="lb-title"><b>{lightbox.name}</b>
          <span class="pills">
            <span class="pill {lightbox.method === 'detection' ? 'det' : 'dens'}">{label(lightbox.method)} - {lightbox.count}</span>
            {#if lightbox.dims}<span class="pill res">{lightbox.dims[0]}×{lightbox.dims[1]} px</span>{/if}
            <span class="pill up">×{lightbox.source?.kind === "upscaled" ? lightbox.source.factor : "1.0"} upscaled</span>
          </span></span>
        <span class="lb-nav">
          <button class="ghost sm navbtn" onclick={() => switchLightbox(-1)} disabled={lbIdx <= 0}>‹</button>
          {#if lbIdx > 0}<img class="navthumb" src={images[lbIdx-1].thumb} alt="prev" />{:else}<span class="navthumb placeholder"></span>{/if}
          <span class="vlabel">{lbIdx + 1}/{images.length}</span>
          {#if lbIdx < images.length - 1}<img class="navthumb" src={images[lbIdx+1].thumb} alt="next" />{:else}<span class="navthumb placeholder"></span>{/if}
          <button class="ghost sm navbtn" onclick={() => switchLightbox(1)} disabled={lbIdx >= images.length - 1}>›</button>
        </span>
        <span class="row">
          <button class="ghost" onclick={goFullscreen}>Fullscreen</button>
          <button class="ghost" onclick={() => lightbox = null}>Close</button></span>
        </div>
        <div class="lightbox-bar tagbar">
          <span class="count-bd">model: {lightbox.count ?? 0}<span class="manual-slot"> · manual: {(lightbox.manual_delta ?? 0) >= 0 ? '+' : ''}{lightbox.manual_delta ?? 0}</span> · <b>total: {lightbox.total_count ?? lightbox.count ?? 0}</b></span>
          {#if lightbox.total > 1}
            <span class="lb-history">
              <span class="hist-label">History</span>
              <button class="ghost sm" onclick={() => gotoVersionLb(lightbox.current - 2)} disabled={lightbox.current <= 1}>‹</button>
              <span class="vlabel">v{lightbox.current}/{lightbox.total}</span>
              <button class="ghost sm" onclick={() => gotoVersionLb(lightbox.current)} disabled={lightbox.current >= lightbox.total}>›</button>
              <button class="ghost sm danger" onclick={deleteVersionLb} title="Remove this version">× Remove</button>
            </span>
          {/if}
          <span class="lb-prog" class:on={current === lightbox.id || imgLoading[lightbox.id]}>
            <span class="lb-prog-label">{imgLoading[lightbox.id] ? "Upscaling…" : "Analyzing…"}</span>
            <span class="lb-prog-bar"><span class="lb-prog-fill"></span></span></span>
          <span class="row">
            <span class="tagkind-slot" class:on={tagMode}>
              <button class:active={tagKind==='add'} onclick={() => tagKind='add'}>+ missed</button>
              <button class:active={tagKind==='sub'} onclick={() => tagKind='sub'}>− false</button>
            </span>
            <button class:active={tagMode} onclick={() => tagMode = !tagMode}>Tag mode</button>
            <button class="ghost" onclick={clearTags} disabled={!(lightbox.tags || []).length}>Clear tags</button>
            <span class="zoomctl">zoom <input type="range" min="1" max="5" step="0.05" bind:value={zoom} /> {Math.round(zoom*100)}% <span class="zoom-hint">· middle-mouse to pan</span></span></span>
      </div>
      <div class="lb-toolbar">
        <div class="lb-panel">
          <h4>Upscale {lightbox.source?.kind === "upscaled" ? "" : "· ×" + (lightbox.local?.upscale_factor ?? 1.5).toFixed(1)}</h4>
          {#if lightbox.source?.kind === "upscaled"}
            <div class="lb-row"><span class="vlabel">×{lightbox.source.factor} done</span></div>
            <button class="ghost sm wide" onclick={() => doRevertUpscale(lightbox)} disabled={lightbox.source?.kind !== "upscaled"}>Revert</button>
          {:else}
            <div class="upscale-controls">
              <label class="field slider-only">
                <input type="range" min="1.1" max="4" step="0.1"
                       value={lightbox.local?.upscale_factor ?? 1.5}
                       oninput={(e) => { lightbox.local = { ...(lightbox.local || {}), upscale_factor: parseFloat(e.target.value) } }} /></label>
              <select class="method-sel" bind:value={lightbox.local.upscale_method}>
                <option value="lanczos">Lanczos</option>
                <option value="bicubic">Bicubic</option>
                <option value="bilinear">Bilinear</option>
                <option value="esrgan">Real-ESRGAN (GPU)</option></select>
            </div>
            <button class="ghost sm wide" onclick={() => doUpscale(lightbox)} disabled={imgLoading[lightbox.id]}>
              {imgLoading[lightbox.id] ? "Upscaling..." : "Upscale"}</button>
            <details class="adjust-box" open={_fold.lb_adjust ?? false}
                     ontoggle={(e)=>foldSave("lb_adjust", e.target.open)}>
              <summary>Adjust</summary>
              <div class="adjust-pop">
                <small class="hint">Classical resample - factor is the only parameter.</small>
              </div>
            </details>
          {/if}
        </div>

        <div class="lb-panel">
          <h4>Analyze</h4>
          <div class="segmented mode sm">
            <button class:active={lightbox.local?.mode==="auto"} class:routed={lightbox.auto_method==="auto"} onclick={() => setModeLb("auto")}>Auto</button>
            <button class:active={lightbox.local?.mode==="detection"} class:routed={lightbox.auto_method==="detection"} class:unavail={lightbox.det_count == null} onclick={() => setModeLb("detection")}>Det</button>
            <button class:active={lightbox.local?.mode==="density"} class:routed={lightbox.auto_method==="density"} class:unavail={lightbox.density_count == null} onclick={() => setModeLb("density")}>Heat</button>
          </div>
          <button class="primary sm wide" onclick={reanalyzeLb} disabled={current === lightbox.id}>
            {current === lightbox.id ? "Analyzing..." : "Analyze"}</button>

          {#if (lightbox.local?.mode || "auto") !== "auto" || true}
            {@const md = lightbox.local?.mode || "auto"}
            {@const subj = lightbox.local?.an_subject
              || (md === "density" ? "heatmap" : "confidence")}
            <details class="adjust-box an-details" open={_fold.lb_an ?? (lightbox._curve || lightbox._dense ? true : false)}
                     ontoggle={(e)=>foldSave("lb_an", e.target.open)}>
              <summary>Details</summary>
              <div class="an-head">
                <select class="method-sel" value={subj}
                        onchange={(e) => lightbox.local = { ...(lightbox.local||{}), an_subject: e.target.value }}>
                  {#if md === "auto" || md === "detection"}
                    <option value="confidence">Confidence sweep</option>
                    <option value="modelsize">Model size</option>
                  {/if}
                  {#if md === "auto" || md === "density"}
                    <option value="heatmap">Heatmap models</option>
                  {/if}
                </select>
                <button class="an-run" onclick={() => { if (subj==="heatmap") optimizeDensityLb(); else if (subj==="modelsize") reanalyzeLb(); else optimizeLb() }}
                        disabled={current === lightbox.id}>
                  {current === lightbox.id ? "…" : "Analyze"}</button>
              </div>

              {#if subj === "modelsize"}
                <label class="field"><span>YOLO model</span>
                  <select bind:value={lightbox.local.model}>
                    <option value="yolo11n.pt">n (fast)</option>
                    <option value="yolo11s.pt">s</option>
                    <option value="yolo11m.pt">m</option>
                    <option value="yolo11l.pt">l</option>
                    <option value="yolo11x.pt">x (accurate)</option></select></label>
              {/if}

              {#if subj === "confidence" && lightbox._curve?.curve}
                <div class="an-graph">
                  <button class="an-x" title="clear" onclick={() => lightbox = { ...lightbox, _curve: null }}>×</button>
                  <div class="sweep-curve">
                    {#each lightbox._curve.curve as pt, i}
                      <button type="button" class="sweep-pt"
                              class:win={pt.conf === lightbox._curve.winner_conf}
                              class:cur={pt.conf === lightbox.local?.conf}
                              onclick={() => applyConfLb(i, pt.conf)}
                              title={"conf " + pt.conf + " → " + pt.count + " found"}>
                        <span class="sp-bar" style="height:{barH(pt.count, lightbox._curve.curve)}%"></span>
                        <span class="sp-conf">{pt.conf}</span>
                      </button>
                    {/each}
                  </div>
                </div>
              {/if}

              {#if subj === "heatmap" && lightbox._dense?.combos?.length}
                <div class="an-graph">
                  <button class="an-x" title="clear" onclick={() => lightbox = { ...lightbox, _dense: null }}>×</button>
                  <div class="sweep-curve dense-curve">
                    {#each lightbox._dense.combos as c, i}
                      <button type="button" class="sweep-pt"
                              class:win={lightbox.density_sweep && c.model === lightbox.density_sweep.winner.model && c.weights === lightbox.density_sweep.winner.weights}
                              class:cur={c.model === lightbox.local.density_model && c.weights === lightbox.local.density_weights}
                              class:failed={c.error} disabled={!!c.error}
                              onclick={() => applyDensity(lightbox, i, c.model, c.weights)}
                              title={c.error ? c.model + '/' + c.weights + ' failed' : c.model + '/' + c.weights + ' → ' + c.count}>
                        <span class="sp-bar" style="height:{barH(c.count, lightbox._dense.combos)}%"></span>
                        <span class="sp-conf">{c.model[0]}{c.weights[2] ?? c.weights[0]}</span>
                      </button>
                    {/each}
                  </div>
                  <small class="hint">
                    {#if lightbox._dense.running}Testing {lightbox._dense.current}… ({lightbox._dense.done}/{lightbox._dense.total})
                    {:else if lightbox.density_sweep}Median {lightbox.density_sweep.median} · {lightbox.density_sweep.min}–{lightbox.density_sweep.max} · click a bar{/if}
                  </small>
                </div>
              {/if}
              {#if lightbox.has_preview}
                <button class="primary commit wide" onclick={() => commitToHistory(lightbox)}>✓ Add to history</button>
              {/if}
            </details>
          {/if}
        </div>

        <div class="lb-panel">
          <h4>Adjust</h4>
          <div class="segmented sm">
            <button class:active={(lightbox.local?.adjust_tab || tabForMode(lightbox))==="det"}
              onclick={() => setAdjustTab("det")}>Detection</button>
            <button class:active={(lightbox.local?.adjust_tab || tabForMode(lightbox))==="heat"}
              onclick={() => setAdjustTab("heat")}>Heatmap</button>
          </div>
          {#if (lightbox.local?.adjust_tab || tabForMode(lightbox)) !== "heat"}
            <label class="field"><span>Confidence - {lightbox.local?.conf}</span>
              <input type="range" min="0.01" max="0.9" step="0.01" bind:value={lightbox.local.conf} /></label>
          {:else}
            <label class="field inline"><span>Scale {lightbox.local.heat_vmax}</span>
              <input type="range" min="0.01" max="1.0" step="0.01" bind:value={lightbox.local.heat_vmax}
                     oninput={() => rerenderHeatDebounced(lightbox)} /></label>
            <label class="field inline"><span>Gamma {(lightbox.local.heat_gamma ?? 0.6).toFixed(2)}</span>
              <input type="range" min="0.2" max="2.0" step="0.05" value={lightbox.local.heat_gamma ?? 0.6}
                     oninput={(e) => { lightbox.local.heat_gamma = parseFloat(e.target.value); rerenderHeatDebounced(lightbox) }} /></label>
            {#if lightbox._heat_stale}<small class="hint">Re-analyze in Heatmap mode to enable live tuning.</small>{/if}
          {/if}
        </div>

        <div class="lb-panel" style={(lightbox.local?.mode || "auto") === "density" ? "opacity:.4" : ""}>
          <h4>Detection</h4>
          <label class="field"><span>Model size</span>
            <select bind:value={lightbox.local.model} disabled={(lightbox.local?.mode || "auto") === "density"}>
              {#each YOLO_SIZES as y}<option value={y.v}>{y.label}</option>{/each}</select></label>
        </div>

        <div class="lb-panel" style={(lightbox.local?.mode || "auto") === "detection" ? "opacity:.4" : ""}>
          <h4>Heatmap</h4>
          <label class="field"><span>Density model</span>
            <select bind:value={lightbox.local.density_model} disabled={(lightbox.local?.mode || "auto") === "detection"}
              onchange={() => { const v = dmatrix[lightbox.local.density_model] || []; if (!v.includes(lightbox.local.density_weights)) lightbox.local.density_weights = v[0] }}>
              {#each Object.keys(dmatrix) as m}<option value={m}>{m}</option>{/each}</select></label>
          <label class="field"><span>Weights</span>
            <select bind:value={lightbox.local.density_weights} disabled={(lightbox.local?.mode || "auto") === "detection"}>
              {#each (dmatrix[lightbox.local?.density_model] || []) as w}<option value={w}>{w}</option>{/each}</select></label>
        </div>
      </div>
      <div class="img-scroll" onpointerdown={midDown} onpointermove={midMove} onpointerup={midUp} onpointerleave={midUp}>
                <div class="img-stage" class:tagging={tagMode} role="presentation" onclick={onImgClick} style="--zoom: {zoom};">
          <img id="lightbox-img" src={lightbox.overlay || lightbox.image} alt={lightbox.name} />
        {#each (lightbox.tags || []) as t (t.id)}
          <button class="marker {t.kind}" style="left:{t.x*100}%; top:{t.y*100}%"
            title="remove" onclick={(e) => { e.stopPropagation(); removeTag(t.id) }}>
            {t.kind === 'add' ? '+' : '−'}</button>
        {/each}
        </div>
      </div>
    </div>
  </div>
{/if}

<style>
  .topbar { background: #131a25; padding: 9px 20px; display: flex; align-items: center; gap: 10px; border-bottom: 1px solid var(--line); }
  .logo { font-size: 20px; color: var(--accent); }
  .topbar h1 { margin: 0; font-size: 16px; font-weight: 600; }
  main { display: grid; grid-template-columns: 290px 1fr; gap: 18px; padding: 18px; align-items: start; }
  .sidebar { display: flex; flex-direction: column; gap: 14px; position: sticky; top: 18px; }
  .row { display: flex; gap: 8px; flex-wrap: wrap; }
  .wide { width: 100%; margin-top: 8px; }
  .checkrow { font-size: 12.5px; color: var(--muted); display: flex; align-items: center; gap: 7px; margin: 8px 0; }
  .hint { display: block; color: var(--muted); font-size: 11px; margin-top: 4px; line-height: 1.4; }
  .ui-preview { margin-top: 10px; padding: 10px; border: 1px dashed var(--line); border-radius: 9px; display: flex; flex-direction: column; gap: 8px; align-items: flex-start; }
  .preview-label { font-size: 10px; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); }
  .preview-row { display: flex; gap: 8px; align-items: center; width: 100%; }
  .mode { margin-bottom: 12px; }
  .dropzone { border: 1.5px dashed var(--line); border-radius: 11px; padding: 20px 14px; display: flex;
    flex-direction: column; align-items: center; gap: 6px; color: var(--muted); font-size: 13px; text-align: center; transition: .15s; cursor: pointer; }
  .dropzone:hover, .dropzone.over { border-color: var(--accent); background: #1e2737; color: var(--ink); }
  .dz-icon { font-size: 20px; } .dz-count { color: var(--accent); font-weight: 500; }
  .summary .stat-row { display: flex; gap: 10px; margin-top: 8px; }
  .summary .stat { flex: 1; border-radius: 11px; padding: 11px; border: 1px solid var(--line); margin: 0; }
  .stat.det { background: #1c2738; border-color: #314866; } .stat.dens { background: #2a2017; border-color: #5a3d28; }
  .stat h4 { margin: 0 0 4px; font-size: 12px; text-transform: uppercase; color: var(--muted); }
  .big-num { font-size: 24px; font-weight: 700; margin: 2px 0; }
  .stat.det .big-num { color: #8fb0d6; } .stat.dens .big-num { color: #e0a073; }
  .gallery { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 14px; }
  .tile { background: var(--panel); border: 1px solid var(--line); border-radius: 13px; overflow: hidden; transition: .2s; }
  .tile.islinked { border-color: var(--dens); }
  .tile.analyzing { border-color: var(--accent); box-shadow: 0 0 0 3px #5c7da340; }
  .tile-img { position: relative; }
  .versions-top { position: absolute; top: 8px; left: 50%; transform: translateX(-50%); z-index: 2;
    display: flex; align-items: center; gap: 8px; background: #000a; padding: 3px 8px; border-radius: 99px; font-size: 12px; color: #fff; }
  .img-btn { padding: 0; border: none; background: none; width: 100%; cursor: zoom-in; display: block; }
  .tile-img img { width: 100%; display: block; aspect-ratio: 4/3; object-fit: contain; background: #0b0f16; }
  .remove { position: absolute; top: 8px; right: 8px; background: #000b; color: #fff; border: none; border-radius: 8px; padding: 4px 9px; }
  .remove:hover { background: #c0392b; }
  .toggle-orig { position: absolute; bottom: 8px; right: 8px; background: #000a; color: #fff; border: none;
    border-radius: 8px; padding: 4px 9px; font-size: 11px; }
  .toggle-orig:hover { background: var(--accent); }
  .link-tag { position: absolute; top: 8px; left: 8px; background: var(--dens); color: #fff; font-size: 11px; padding: 2px 9px; border-radius: 99px; }
  .tile-body { padding: 12px; }
  .tile-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 8px; }
  .fname { font-size: 13px; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1; min-width: 0; }
  .pill { font-size: calc(9px + var(--pill-size,11.5px)*0.24); padding: calc(var(--pill-size,11.5px)*0.26) calc(var(--pill-size,11.5px)*0.87); border-radius: 99px; background: transparent; border: 1px solid currentColor; white-space: nowrap; flex-shrink: 0; }
  .pill.det { color: var(--det); } .pill.dens { color: var(--dens); }
  .pill.idle { color: #8792a3; } .pill.err { color: #e05a4a; }
  .small { font-size: 12px; margin: 7px 0; } .muted { color: var(--muted); }
  .vbtn { padding: 1px 8px; background: transparent; border: 1px solid #fff5; color: #fff; }
  .segmented { display: flex; border: 1px solid var(--line); border-radius: 9px; overflow: hidden; margin-top: 4px; }
  .segmented button { flex: 1; border: none; border-radius: 0; background: var(--panel-2); padding: calc(var(--mode-size,12.5px)*0.56) 0; font-size: calc(9px + var(--mode-size,12.5px)*0.28); color: var(--muted); }
  .segmented button:hover { background: #283346; }
  .segmented.mode button.active { background: var(--accent); color: #fff; }
  .segmented.mode.sm button:nth-child(1).active { background: var(--mint); color: #fff; border-color: var(--mint); }
  .segmented.mode.sm button:nth-child(2).active { background: var(--det); color: #fff; border-color: var(--det); }
  .segmented.mode.sm button:nth-child(3).active { background: var(--dens); color: #fff; border-color: var(--dens); }
  .segmented.mode button.routed { position: relative; }
  .segmented.mode button.routed::after {
    content: ""; position: absolute; bottom: 1px; left: 50%;
    transform: translateX(-50%); width: 32%; height: 1px;
    background: #e0b83a; border-radius: 1px;
  }
  .segmented.mode.sm button:not(.active):nth-child(1) { color: var(--mint); }
  .segmented.mode.sm button:not(.active):nth-child(2) { color: var(--det); }
  .segmented.mode.sm button:not(.active):nth-child(3) { color: var(--dens); }
  .segmented:not(.mode) button { padding: 6px 0; }
  .segmented:not(.mode) button.active:first-child { background: var(--det); color: #fff; }
  .segmented:not(.mode) button.active:last-child { background: var(--dens); color: #fff; }
  .tune { margin-top: 10px; padding-top: 6px; }
  .tune + .tune { margin-top: 2px; padding-top: 2px; }
  .tune summary { font-size: 12px; color: var(--muted); }
  .link-check { margin-top: 9px; }
  .lightbox { position: fixed; inset: 0; background: rgba(0,0,0,.9); display: flex; align-items: center; justify-content: center; z-index: 1000; padding: 20px; }
  .lightbox-inner { max-width: 96vw; max-height: 96vh; display: flex; flex-direction: column; gap: 10px; }
  .lightbox-bar { display: flex; align-items: center; color: #fff; gap: 12px; flex-wrap: nowrap; }
  .lightbox-bar > .count-bd { flex: 0 0 auto; }
  .lightbox-bar > .lb-prog { flex: 0 0 auto; }
  .lightbox-bar > .row { margin-left: auto; }
  .lb-title { flex: 1 1 0; min-width: 0; display: flex; align-items: center; gap: 8px; overflow: hidden; }
  .lb-title > b { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .pills { display: inline-flex; gap: 6px; flex: 0 0 auto; }
  .pill.res { color: var(--muted); }
  .lightbox-bar > .lb-nav { flex: 0 0 auto; }
  .lightbox-bar > .row { flex: 1 1 0; justify-content: flex-end; }
  .pill.up { color: #a78bfa; }
  .upscale-row { display: flex; gap: 8px; margin-top: 6px; }
  .upscale-controls { display: flex; flex-direction: column; gap: 6px; }
  .upscale-controls .slider-only { margin: 0; min-width: 0; }
  .upscale-controls .slider-only input { width: 100%; }
  .method-sel { width: 100%; font-size: 13px; }
  .adjust-box { margin-top: 4px; position: relative; }

  .adjust-box summary { cursor: pointer; font-size: 11px; opacity: .7; letter-spacing: .04em; }
  .adjust-pop { position: absolute; top: 100%; left: 0; right: 0; z-index: 30; margin-top: 4px;
    background: var(--panel); border: 1px solid var(--line); border-radius: 8px;
    padding: 8px 10px; box-shadow: 0 8px 22px rgba(0,0,0,.55); }
  .img-scroll { width: 88vw; height: 80vh; overflow: auto; border-radius: 10px; background: #0b0f16; scrollbar-gutter: stable both-edges; }
  .lightbox-inner:fullscreen { width: 100vw; height: 100vh; background: var(--bg); padding: 12px; box-sizing: border-box; }
  .lightbox-inner:fullscreen .img-scroll { width: 100%; height: calc(100vh - 120px); }
  .img-stage { position: relative; line-height: 0; width: 100%;
    display: flex; align-items: center; justify-content: center; }
  #lightbox-img { max-width: 100%; max-height: calc(80vh - 8px);
    transform: scale(var(--zoom, 1)); transform-origin: center center;
    width: auto; height: auto; object-fit: contain; }
  .lb-nav { display: flex; align-items: center; justify-content: center; gap: 8px; height: 40px; }
  .lb-nav .navthumb { width: 52px !important; height: 36px !important; object-fit: contain; background: #0b0f16;
    border-radius: 4px; vertical-align: middle; flex: 0 0 auto; display: block; }
  .lb-nav .navbtn { padding: 6px 14px; line-height: 1; font-size: 16px; min-width: 36px; }
  .lb-nav .navthumb.placeholder { background: rgba(255,255,255,.05) !important; border: 1px dashed var(--line); }
  .lb-nav .vlabel { min-width: 34px; text-align: center; }
  .lb-toolbar { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
  .lb-panel { flex: 1 1 200px; min-width: 180px; max-width: 260px;
    background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; }
  .lb-panel h4 { margin: 0 0 8px; font-size: 12px; text-transform: uppercase; letter-spacing: .03em; color: var(--muted); }
  .an-details { margin-top: 8px; border-top: 1px solid var(--line); padding-top: 8px; }
  .an-head { display: flex; gap: 6px; align-items: center; }
  .an-head .method-sel { flex: 1; }
  .an-run { flex: 0 0 auto; padding: 4px 10px; border-radius: 6px; border: 1px solid var(--mint);
    background: var(--mint); color: #fff; font-size: 12px; cursor: pointer; }
  .an-run:disabled { opacity: .5; cursor: default; }
  .an-graph { position: relative; margin-top: 6px; }
  .an-x { position: absolute; top: -6px; right: -6px; z-index: 2; width: 20px; height: 20px;
    display: flex; align-items: center; justify-content: center; padding: 0;
    border: 1px solid var(--line); border-radius: 50%; background: var(--panel);
    color: var(--muted); font-size: 15px; line-height: 0; cursor: pointer; }
  .an-x:hover { background: var(--dens); color: #fff; border-color: var(--dens); }
  .lb-panel .field, .lb-panel .segmented, .lb-panel .sweep-curve { width: 100%; }
  .field.slider-only { margin-top: 4px; }
  .lb-row { display: flex; gap: 6px; align-items: center; margin-bottom: 6px; }
  .vlabel { font-size: 12px; color: var(--muted); white-space: nowrap; }
  .sm.wide { width: 100%; margin-top: 6px; }
  .lb-tool { width: 260px; align-self: flex-start; background: rgba(14,18,24,.92);
    border: 1px solid var(--line); border-radius: 9px; padding: 8px 10px;
    margin: 0 !important; backdrop-filter: blur(4px); }
  .lb-tool summary { color: #fff; cursor: pointer; text-align: center; font-size: 12px; }
  .lb-tool[open] { box-shadow: 0 8px 24px rgba(0,0,0,.4); }
  .lightbox img:not(.navthumb):not(#lightbox-img) { width: 100%; height: auto; display: block; object-fit: contain; border-radius: 10px; }
  .img-stage.tagging { cursor: crosshair; }
  .marker { position: absolute; transform: translate(-50%, -50%); width: 22px; height: 22px;
    border-radius: 50%; border: 2px solid #fff; font-size: 13px; font-weight: 700; line-height: 1;
    display: flex; align-items: center; justify-content: center; cursor: pointer; padding: 0; color: #fff; }
  .marker.add { background: var(--mint); } .marker.sub { background: var(--dens); }
  .tagbar { color: #fff; }
  .count-bd { font-size: 13px; display: inline-block; min-width: 340px; white-space: nowrap; }
  .manual-slot { display: inline-block; min-width: 88px; }
  .lb-history {
    display: inline-flex; align-items: center; gap: 6px;
    margin-left: 16px; flex: 0 0 auto;
  }
  .lb-history .hist-label { font-size: 12px; color: var(--text-secondary, #9aa); margin-right: 2px; }
  .lb-history .vlabel { font-size: 12px; min-width: 46px; text-align: center; }
  .lb-history .danger { color: #e06a5a; }
  .lb-prog { display: inline-flex; align-items: center; gap: 8px; margin-left: 14px;
    min-width: 160px; opacity: 0; transition: opacity .2s; }
  .lb-prog.on { opacity: 1; }
  .lb-prog-label { font-size: 12px; color: var(--accent); white-space: nowrap; }
  .lb-prog-bar { flex: 1; height: 4px; background: var(--line); border-radius: 99px; overflow: hidden; }
  .lb-prog-fill { display: block; height: 100%; width: 40%; background: var(--accent);
    border-radius: 99px; animation: sweep 1.1s ease-in-out infinite; }
  @keyframes sweep { 0% { margin-left: -40%; } 100% { margin-left: 100%; } }
  .tagbar button.active { background: var(--accent); color: #fff; border-color: var(--accent); }
  .tagbar button { padding: calc(var(--sbtn-size,12px)*0.42) 10px; font-size: calc(9px + var(--sbtn-size,12px)*0.25); }
  .tagbar .row { gap: 6px; flex-wrap: nowrap !important; align-items: center; white-space: nowrap; }
  .tagkind-slot button:nth-child(1) { color: var(--mint); border-color: var(--mint); }
  .tagkind-slot button:nth-child(1).active { background: var(--mint); color: #fff; }
  .tagkind-slot button:nth-child(2) { color: #e08a3a; border-color: #e08a3a; }
  .tagkind-slot button:nth-child(2).active { background: #e08a3a; color: #fff; }
  .tagkind-slot { display: inline-flex; gap: 6px; visibility: hidden; }
  .tagkind-slot.on { visibility: visible; }
  .zoomctl { display: inline-flex; align-items: center; gap: 6px; font-size: 11px; color: var(--muted); white-space: nowrap; }
  .zoomctl input { width: 110px; accent-color: var(--accent); }
  .zoom-hint { color: var(--muted); font-size: 11px; }
  @media (max-width: 760px) { main { grid-template-columns: 1fr; } .sidebar { position: static; } }

  .summary .stat-row { display: flex; gap: 10px; }
  .summary .stat { flex: 1; border-radius: 9px; padding: 9px 11px; border: 1px solid var(--line);
    display: flex; flex-direction: column; gap: 0; margin: 0; }
  .summary .stat h4 { margin: 0 0 2px; }
  .summary .big-num { font-size: 20px; line-height: 1.1; }
  .summary .mm { font-size: 11px; }

  .auto-tune { margin-top: 6px; font-size: 12px; }
  .sweep-curve { display: flex; gap: 2px; align-items: flex-end; height: 52px; margin-top: 8px; }
  .sweep-pt { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: flex-end;
    gap: 2px; background: none; border: none; padding: 0; height: 100%; cursor: pointer; }
  .sp-bar { width: 100%; min-height: 2px; background: var(--panel-2);
    border: 1px solid var(--line); border-bottom: none; border-radius: 3px 3px 0 0; transition: .15s; }
  .sweep-pt:hover .sp-bar { background: var(--accent); border-color: var(--accent); }
  .sweep-pt.win .sp-bar { border-color: var(--accent); border-width: 2px; }
  .sweep-pt.cur .sp-bar { background: var(--det); border-color: var(--det); }
  .dense-curve .sweep-pt.cur .sp-bar { background: var(--dens); border-color: var(--dens); }
  .sweep-pt.failed .sp-bar { background: #3a2222; border-color: #5a3030; opacity: .5; }
  .sweep-pt:disabled { cursor: default; }
  .sp-conf { font-size: 8px; color: var(--muted); line-height: 1; }
  .tile-mode { margin-top: 10px; }
  .preview-tag { position: absolute; bottom: 8px; left: 8px; background: var(--accent); color: #fff;
    font-size: 10px; padding: 2px 8px; border-radius: 99px; letter-spacing: .02em; }
  .preview-actions { display: flex; gap: 6px; margin-top: 6px; }
  .preview-actions .commit { flex: 1; }
  .preview-actions button { padding: calc(var(--btn-size,13px)*0.54) 10px; font-size: calc(10px + var(--btn-size,13px)*0.28); }
  .del-analysis { margin-top: 6px; font-size: 12px; color: var(--muted); }
  .del-analysis:hover { color: #e0a073; border-color: #5a3d28; }
  button.ghost:disabled { opacity: .4; cursor: default; }
  button.ghost:disabled:hover { background: transparent; border-color: var(--line); color: var(--muted); }
  .segmented.disabled { opacity: .45; }
  .segmented button:disabled { cursor: default; }
  .segmented.sm button { padding: calc(var(--sbtn-size,12px)*0.42) 0; font-size: calc(9px + var(--sbtn-size,12px)*0.25); }
  .dl-prog { margin-top: 8px; }
  .dl-prog .bar { height: 6px; background: var(--line); border-radius: 99px; overflow: hidden; }
  .dl-prog .fill { height: 100%; background: var(--accent); transition: width .3s; }
  .dl-prog span { display: block; margin-top: 5px; }
  .dl-path { font-size: 10px; word-break: break-all; opacity: .7; }
  .tile-progress { height: 4px; }
  .tile-progress .bar { height: 4px; background: transparent; overflow: hidden; }
  .tile-progress .fill { height: 100%; background: var(--accent); transition: width .3s, opacity .2s;
    animation: pulse 1.2s ease-in-out infinite; }
  @keyframes pulse { 0%,100% { opacity: .5 } 50% { opacity: 1 } }
  .err-msg { color: #e0a073; font-size: 11px; word-break: break-word; }

  .gallery-header { background: var(--panel); border: 1px solid var(--line);
    border-radius: 14px; padding: 10px 18px; margin-bottom: 16px;
    display: grid; grid-template-columns: auto 1fr;
    gap: 8px 20px; align-items: center; }
  .gh-left { display: flex; align-items: center; gap: 8px; }
  .gh-count { font-size: 26px; font-weight: 700; line-height: 1; color: var(--ink); }
  .gh-label { font-size: 13px; color: var(--muted); }
  .gh-linked { font-size: 12px; color: var(--dens); border: 1px solid #5a3d28;
    background: #2a2017; padding: 2px 10px; border-radius: 99px; margin-left: 6px; }
  .gh-actions { display: flex; align-items: center; gap: 8px; justify-self: end; flex-wrap: wrap; }
  .gh-btn { font-size: 13px; padding: 8px 14px; border-radius: 9px; border: 1px solid var(--line);
    background: var(--panel-2); color: var(--ink); transition: .15s; white-space: nowrap; }
  .gh-btn:hover:not(:disabled) { border-color: var(--accent); background: #283346; }
  .gh-btn.primary { background: var(--accent); border-color: var(--accent); color: #fff; font-weight: 500; }
  .gh-btn.primary:hover:not(:disabled) { background: var(--accent-hover); }
  .gh-btn:disabled { opacity: .35; cursor: default; }
  .gh-sep { width: 1px; height: 22px; background: var(--line); margin: 0 2px; }
  .gh-progress { grid-column: 1 / -1; height: 0; background: var(--line);
    border-radius: 99px; overflow: hidden; opacity: 0; transition: opacity .2s, height .2s; }
  .gh-progress.active { height: 4px; }
  .gh-progress.active { opacity: 1; }
  .gh-progress .fill { height: 100%; background: var(--accent); transition: width .25s; }
  .gh-status-inline { font-size: 12px; color: var(--muted); margin-left: 10px;
    max-width: 40ch; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    align-self: center; }
  a { text-decoration: none; }
  .unavail { opacity: .38; }
</style>
