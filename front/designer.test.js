const test = require('node:test')
const assert = require('node:assert/strict')
const designer = require('./designer.js')

const index = {
  products: [
    { product: 'systems-sfd', type: 'systems', id: 'sfd', title: 'Smart Fraud Detection', cis: 'CIS-53', model: 'present', sha: 'abc1234' },
    { product: 'systems-dbo', type: 'systems', id: 'dbo', title: 'МС ДБО ФЛ Core', cis: 'CIS-229', model: 'present', sha: 'abc1234' },
    { product: 'systems-old', type: 'systems', id: 'old', title: 'Старый', model: 'missing' },
    { product: 'domains-atb', type: 'domains', id: 'atb', title: 'Домены', model: 'present' }
  ]
}

test('normalizeSystems uses current portal index and excludes missing/non-systems', () => {
  const systems = designer.normalizeSystems(index)
  assert.equal(systems.length, 2)
  assert.deepEqual(systems.map(s => s.id), ['dbo', 'sfd'])
  assert.equal(systems.find(s => s.id === 'sfd').cis, 'CIS-53')
})

test('add/remove keeps unique systems and preserves order', () => {
  let selected = designer.addSystems([], ['sfd', 'dbo'])
  selected = designer.addSystems(selected, ['sfd'])
  assert.deepEqual(selected, ['sfd', 'dbo'])
  assert.deepEqual(designer.removeSystem(selected, 'sfd'), ['dbo'])
})

test('positions are normalized and kept in the design-time draft', () => {
  const positions = designer.withPosition({ sfd: { x: 10, y: 20 } }, 'dbo', 120.6, -5)
  assert.deepEqual(positions.sfd, { x: 10, y: 20 })
  assert.deepEqual(positions.dbo, { x: 121, y: 0 })
})

test('LikeC4 export references existing ids without copying elements', () => {
  const systems = designer.normalizeSystems(index)
  const text = designer.exportLikeC4({ task: 'sales', title: 'Целевые продажи', systems: ['sfd', 'dbo'], source_sha: 'abc1234' }, systems)
  assert.match(text, /view salesDraft/)
  assert.match(text, /include sfd, dbo/)
  assert.doesNotMatch(text, /model\s*\{/)
  assert.throws(() => designer.exportLikeC4({ task: 'new', title: 'Пустая', systems: [] }, systems), /хотя бы одну/)
})
