import { test } from 'node:test'
import assert from 'node:assert/strict'
import { confirmed, passes, summarize } from './agent-eval.mjs'

test('summarize: ใช้ thought ล่าสุดต่อ id และแยกเครื่องมือที่เรียกพร้อมกัน', () => {
  const { calls, answer } = summarize([
    { event: 'agent_thought', id: 'a', position: 1, tool: '' },
    { event: 'agent_thought', id: 'a', position: 1, tool: 'sales_total_by_product;dataset_ab_cd', tool_input: '{}' },
    { event: 'agent_message', answer: 'คำ' },
    { event: 'agent_message', answer: 'ตอบ' },
  ])
  assert.deepEqual(calls.map((c) => c.name), ['sales_total_by_product', 'kb'])
  assert.equal(answer, 'คำตอบ')
})

test('passes: ต้องครบและไม่เกิน', () => {
  const kb = [{ name: 'kb' }]
  assert.ok(passes({ expect: ['kb'] }, kb))
  assert.ok(!passes({ expect: [] }, kb))
  assert.ok(passes({ expect: [], allow: ['kb'] }, kb))
  assert.ok(!passes({ expect: ['kb', 'ddgo_search'] }, kb))
})

test('confirmed: จับ confirm=true ของเครื่องมือที่ถูกเรียก', () => {
  const call = (confirm) => [{ name: 'create_booking', input: JSON.stringify({ create_booking: { confirm } }) }]
  assert.ok(confirmed(call(true)))
  assert.ok(confirmed(call('True')))
  assert.ok(!confirmed(call(false)))
  assert.ok(!confirmed([{ name: 'list_room_types', input: '' }]))
})
