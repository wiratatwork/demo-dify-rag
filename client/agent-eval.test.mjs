import { test } from 'node:test'
import assert from 'node:assert/strict'
import { passes, summarize } from './agent-eval.mjs'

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
