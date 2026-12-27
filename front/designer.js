(function (root, factory) {
  const api = factory()
  if (typeof module === 'object' && module.exports) module.exports = api
  else root.CorporateDesigner = api
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => api.init())
    else api.init()
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const STORAGE_KEY = 'corporate-archops-task-draft-v1'

  function normalizeSystems(index) {
    return (index.products || [])
      .filter(p => p.type === 'systems' && p.model === 'present')
      .map(p => ({
        id: p.id || String(p.product || '').replace(/^systems-/, ''),
        product: p.product,
        title: p.title || p.id || p.product,
        cis: p.cis || '',
        sha: p.sha || ''
      }))
      .sort((a, b) => a.title.localeCompare(b.title, 'ru'))
  }

  function addSystems(selected, ids) {
    return [...new Set([...(selected || []), ...(ids || [])])]
  }

  function removeSystem(selected, id) {
    return (selected || []).filter(x => x !== id)
  }

  function withPosition(positions, id, x, y) {
    return Object.assign({}, positions || {}, {
      [id]: { x: Math.max(0, Math.round(Number(x) || 0)), y: Math.max(0, Math.round(Number(y) || 0)) }
    })
  }

  function safeViewId(draft) {
    if (draft.task === 'sales') return 'salesDraft'
    if (draft.task === 'swift') return 'swiftDraft'
    const words = String(draft.title || '').normalize('NFKD').replace(/[^A-Za-z0-9]+/g, ' ').trim().split(' ')
    const name = words.filter(Boolean).map(w => w[0].toUpperCase() + w.slice(1)).join('')
    return name || 'customTask'
  }

  function exportLikeC4(draft, systems) {
    const byId = new Map((systems || []).map(s => [s.id, s]))
    const ids = (draft.systems || []).filter(id => byId.has(id))
    if (!ids.length) throw new Error('Сначала добавьте хотя бы одну систему')
    const title = String(draft.title || 'Новая концептуальная схема').replace(/'/g, "''").replace(/[\r\n]+/g, ' ')
    const lines = [
      '// Design-time черновик Corporate ArchOps. Не опубликовано; публикация через новый инкремент ATB.',
      `// Источник id: ${draft.source_sha || 'см. index.json'}. Элементы модели не копируются.`,
      `view ${safeViewId(draft)} {`,
      `  title '${title}'`,
      '  include ' + ids.join(', '),
      '  autoLayout LeftRight',
      '}',
      ''
    ]
    return lines.join('\n')
  }

  function download(name, text, type) {
    const blob = new Blob([text], { type: type || 'application/octet-stream' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = name; a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  function init() {
    const list = document.getElementById('designer-systems')
    const canvas = document.getElementById('designer-canvas')
    if (!list || !canvas) return
    const filter = document.getElementById('designer-filter')
    const task = document.getElementById('designer-task')
    const title = document.getElementById('designer-title')
    const notes = document.getElementById('designer-notes')
    const status = document.getElementById('designer-status')
    const count = document.getElementById('designer-count')
    let systems = []
    let checked = new Set()
    let draft = { schema: 'corporate-archops/task-draft/v1', task: 'new', title: title.value, notes: '', systems: [], positions: {}, source_sha: '' }
    const modal = document.getElementById('designer-modal')

    function say(text, error) {
      status.textContent = text
      status.classList.toggle('vbad', Boolean(error))
    }

    function byId(id) { return systems.find(s => s.id === id) }

    function persist() {
      draft.task = task.value; draft.title = title.value; draft.notes = notes.value
      draft.updated_at = new Date().toISOString()
      localStorage.setItem(STORAGE_KEY, JSON.stringify(draft))
    }

    function renderList() {
      const q = filter.value.trim().toLowerCase()
      list.replaceChildren()
      const visible = systems.filter(s => !q || `${s.title} ${s.id} ${s.cis}`.toLowerCase().includes(q))
      for (const s of visible) {
        const label = document.createElement('label'); label.className = 'system-choice'
        const input = document.createElement('input'); input.type = 'checkbox'; input.checked = checked.has(s.id); input.dataset.id = s.id
        input.addEventListener('change', () => { if (input.checked) checked.add(s.id); else checked.delete(s.id) })
        const body = document.createElement('span'); body.textContent = s.title
        const meta = document.createElement('small'); meta.textContent = `${s.id}${s.cis ? ' · ' + s.cis : ''}`
        label.append(input, body, meta); list.append(label)
      }
      if (!visible.length) {
        const p = document.createElement('p'); p.className = 'muted'; p.textContent = 'Ничего не найдено.'; list.append(p)
      }
    }

    function renderCanvas() {
      canvas.replaceChildren(); count.textContent = String(draft.systems.length)
      if (!draft.systems.length) {
        const p = document.createElement('p'); p.className = 'muted'; p.textContent = 'Пока пусто. Отметьте системы слева и добавьте их.'; canvas.append(p); return
      }
      let maxY = 0
      for (const id of draft.systems) {
        const index = draft.systems.indexOf(id)
        const fallback = { x: 12 + (index % 3) * 260, y: 12 + Math.floor(index / 3) * 180 }
        const position = (draft.positions || {})[id] || fallback
        draft.positions = withPosition(draft.positions, id, position.x, position.y)
        maxY = Math.max(maxY, position.y)
        const s = byId(id) || { id, title: id + ' (вне текущего реестра)', cis: '' }
        const card = document.createElement('article'); card.className = 'system-card'
        card.dataset.id = id; card.style.left = position.x + 'px'; card.style.top = position.y + 'px'
        const name = document.createElement('b'); name.textContent = s.title
        const meta = document.createElement('small'); meta.textContent = `${s.id}${s.cis ? ' · ' + s.cis : ''}`
        const remove = document.createElement('button'); remove.type = 'button'; remove.textContent = 'Убрать'; remove.dataset.remove = id
        card.append(name, meta, remove); canvas.append(card)
        card.addEventListener('pointerdown', event => {
          if (event.target.closest('button')) return
          event.preventDefault(); card.setPointerCapture(event.pointerId)
          const start = { clientX: event.clientX, clientY: event.clientY, x: position.x, y: position.y }
          function move(ev) {
            const next = withPosition(draft.positions, id, start.x + ev.clientX - start.clientX, start.y + ev.clientY - start.clientY)
            draft.positions = next; card.style.left = next[id].x + 'px'; card.style.top = next[id].y + 'px'
          }
          function up() {
            card.removeEventListener('pointermove', move); card.removeEventListener('pointerup', up); card.removeEventListener('pointercancel', up)
            persist(); renderCanvas()
          }
          card.addEventListener('pointermove', move); card.addEventListener('pointerup', up); card.addEventListener('pointercancel', up)
        })
      }
      canvas.style.minHeight = Math.max(420, maxY + 210) + 'px'
    }

    function renderAll() { renderList(); renderCanvas() }
    filter.addEventListener('input', renderList)
    document.getElementById('designer-add').addEventListener('click', () => {
      draft.systems = addSystems(draft.systems, [...checked]); checked.clear(); persist(); renderAll()
    })
    canvas.addEventListener('click', event => {
      const id = event.target.dataset && event.target.dataset.remove
      if (id) { draft.systems = removeSystem(draft.systems, id); delete draft.positions[id]; persist(); renderCanvas() }
    })
    ;[task, title, notes].forEach(el => el.addEventListener('input', () => { persist() }))
    document.getElementById('designer-save').addEventListener('click', () => { persist(); say('Черновик сохранён в этом браузере.') })
    document.getElementById('designer-json').addEventListener('click', () => { persist(); download('task-draft.json', JSON.stringify(draft, null, 2) + '\n', 'application/json') })
    document.getElementById('designer-c4').addEventListener('click', () => {
      try { persist(); download('task-view.c4', exportLikeC4(draft, systems), 'text/plain') } catch (e) { say(e.message, true) }
    })
    document.getElementById('designer-clear').addEventListener('click', () => {
      if (!window.confirm('Очистить локальный черновик и выбранные системы?')) return
      localStorage.removeItem(STORAGE_KEY); draft.systems = []; draft.positions = {}; draft.notes = ''; notes.value = ''; checked.clear(); persist(); renderAll(); say('Черновик очищен.')
    })

    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null')
      if (saved && Array.isArray(saved.systems)) draft = Object.assign(draft, saved)
    } catch (_) { /* повреждённый локальный черновик игнорируем, не удаляем чужие ключи */ }
    if (!draft.positions || typeof draft.positions !== 'object') draft.positions = {}
    const requested = new URLSearchParams(location.search).get('task')
    if (requested && ['sales', 'swift'].includes(requested)) draft.task = requested
    task.value = draft.task || 'new'; title.value = draft.title || title.value; notes.value = draft.notes || ''

    function openDesigner(event) {
      if (event) {
        event.preventDefault()
        const requestedTask = event.currentTarget.dataset.task
        if (requestedTask && ['sales', 'swift'].includes(requestedTask)) { draft.task = requestedTask; task.value = requestedTask; persist() }
        history.replaceState(null, '', '#designer')
      }
      if (modal) { modal.hidden = false; document.body.classList.add('designer-modal-open'); setTimeout(() => filter.focus(), 0) }
    }
    function closeDesigner() {
      if (modal) { modal.hidden = true; document.body.classList.remove('designer-modal-open') }
      if (location.hash === '#designer') history.replaceState(null, '', location.pathname + location.search)
    }
    document.querySelectorAll('[data-open-designer]').forEach(el => el.addEventListener('click', openDesigner))
    document.querySelectorAll('[data-close-designer]').forEach(el => el.addEventListener('click', closeDesigner))
    if (modal) {
      modal.addEventListener('click', event => { if (event.target === modal) closeDesigner() })
      document.addEventListener('keydown', event => { if (event.key === 'Escape' && !modal.hidden) closeDesigner() })
      window.addEventListener('hashchange', () => { if (location.hash === '#designer') openDesigner(); else closeDesigner() })
      if (location.hash === '#designer') openDesigner()
    }

    fetch('../index.json', { cache: 'no-cache' })
      .then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json() })
      .then(index => {
        systems = normalizeSystems(index)
        const known = new Set(systems.map(s => s.id)); const before = draft.systems.length
        draft.systems = draft.systems.filter(id => known.has(id))
        const shas = [...new Set(systems.map(s => s.sha).filter(Boolean))]
        draft.source_sha = shas.join(',')
        say(`Загружено систем: ${systems.length}${draft.source_sha ? ' · ATB ' + draft.source_sha : ''}${before !== draft.systems.length ? ' · удалены отсутствующие id' : ''}`)
        renderAll()
      })
      .catch(e => say('Не удалось загрузить index.json: ' + e.message, true))
  }

  return { normalizeSystems, addSystems, removeSystem, withPosition, safeViewId, exportLikeC4, init }
})
