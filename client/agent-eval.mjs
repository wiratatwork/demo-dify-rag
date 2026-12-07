// ถามแอป agent ตาม agent/questions.json แล้วบันทึกเครื่องมือที่ถูกเรียกลง agent/results.md
// ใช้: node --env-file=../agent/.env agent-eval.mjs [ข้อ ...]
import { readFileSync, writeFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
import { setTimeout as sleep } from 'node:timers/promises'
import { ChatClient } from 'dify-client'

const GAP_SECONDS = 30 // ลิมิต 15 RPM ของ Gemini free tier และ agent เรียกโมเดลหลายครั้งต่อข้อ
const toolName = (name) => (name.startsWith('dataset_') ? 'kb' : name)

// รวม event ของหนึ่งคำถาม: agent_thought id เดิมถูกส่งซ้ำ จึงเก็บอันล่าสุดต่อ id
export function summarize(events) {
  const thoughts = new Map()
  let answer = ''
  let error = ''
  for (const e of events) {
    if (e.event === 'agent_thought') thoughts.set(e.id, e)
    else if (e.event === 'agent_message' || e.event === 'message') answer += e.answer ?? ''
    else if (e.event === 'error') error = e.message ?? 'error'
  }
  const calls = [...thoughts.values()]
    .sort((a, b) => a.position - b.position)
    .filter((t) => t.tool)
    .flatMap((t) => t.tool.split(';').map((name) => ({ name: toolName(name), input: t.tool_input ?? '' })))
  return { calls, answer: answer.trim(), error }
}

// ผ่านเมื่อเรียกครบทุกเครื่องมือที่คาดไว้ และไม่เรียกเกินนอกจากที่ allow
export function passes({ expect, allow = [] }, calls) {
  const used = new Set(calls.map((c) => c.name))
  return expect.every((t) => used.has(t)) && [...used].every((t) => expect.includes(t) || allow.includes(t))
}

async function ask(client, question) {
  const stream = await client.createChatMessage({
    query: question, inputs: {}, user: 'agent-test', response_mode: 'streaming',
  })
  const events = []
  for await (const { data } of stream) if (data && typeof data === 'object') events.push(data)
  return summarize(events)
}

async function main(ids) {
  const apiKey = process.env.DIFY_AGENT_API_KEY
  if (!apiKey || apiKey === 'CHANGE_ME') throw new Error('ใส่ DIFY_AGENT_API_KEY ในไฟล์ agent/.env ก่อน')
  const client = new ChatClient({
    apiKey,
    baseUrl: process.env.DIFY_BASE_URL || 'http://localhost:8080/v1',
    timeout: 180,
    maxRetries: 0,
  })
  const all = JSON.parse(readFileSync(new URL('../agent/questions.json', import.meta.url), 'utf8'))
  const cases = ids.length ? all.filter((c) => ids.includes(String(c.id))) : all
  const cell = (s) => s.replace(/\s+/g, ' ').replaceAll('|', '\\|').slice(0, 160)
  const rows = []
  let passed = 0
  for (const [i, c] of cases.entries()) {
    if (i) await sleep(GAP_SECONDS * 1000)
    const { calls, answer, error } = await ask(client, c.question).catch((e) => ({ calls: [], answer: '', error: e.message }))
    const ok = !error && passes(c, calls)
    passed += ok
    const used = calls.map((x) => x.name).join(', ') || 'ไม่ใช้'
    console.log(`ข้อ ${c.id}: ${ok ? 'ผ่าน' : 'ไม่ผ่าน'} (${used})${error ? ` error: ${error}` : ''}`)
    rows.push(`| ${c.id} | ${cell(c.question)} | ${c.expect.join(', ') || 'ไม่ใช้'} | ${used} | ${cell(calls.map((x) => x.input).join(' '))} | ${ok ? 'ผ่าน' : 'ไม่ผ่าน'} | ${cell(error || answer)} |`)
  }
  // รันเฉพาะบางข้อเป็นการลอง จึงไม่เขียนทับรายงาน
  if (ids.length) return
  writeFileSync(new URL('../agent/results.md', import.meta.url), [
    '# ผลตรวจการเลือกเครื่องมือของ agent', '',
    `เลือกเครื่องมือตรงตามที่คาด ${passed}/${cases.length} ข้อ (ตรวจชื่อเครื่องมือเท่านั้น ความถูกต้องของคำตอบต้องอ่านเอง)`, '',
    '| ข้อ | คำถาม | ควรใช้ | ใช้จริง | พารามิเตอร์ | ผล | คำตอบ |', '|---|---|---|---|---|---|---|', ...rows, '',
  ].join('\n'))
  console.log(`ผ่าน ${passed}/${cases.length} เขียน agent/results.md แล้ว`)
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  main(process.argv.slice(2)).catch((e) => {
    console.error(e.message)
    process.exit(1)
  })
}
