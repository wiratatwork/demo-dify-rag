// ถามแอป agent ตาม <suite>/questions.json แล้วบันทึกเครื่องมือที่ถูกเรียกลง <suite>/results.md
// ใช้: node --env-file=../<suite>/.env agent-eval.mjs [--suite agent|booking-mcp] [ข้อ ...]
import { execFileSync } from 'node:child_process'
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

// มีการสั่งจองหรือยกเลิกจริง (confirm=true) ในข้อความนี้หรือไม่
export function confirmed(calls) {
  return calls.some(({ name, input }) => {
    try {
      return String(JSON.parse(input)[name]?.confirm).toLowerCase() === 'true'
    } catch {
      return false
    }
  })
}

async function ask(client, question, conversationId) {
  const stream = await client.createChatMessage({
    query: question, inputs: {}, user: 'agent-test', response_mode: 'streaming',
    ...(conversationId && { conversation_id: conversationId }),
  })
  const events = []
  for await (const { data } of stream) if (data && typeof data === 'object') events.push(data)
  return { ...summarize(events), conversationId: events.find((e) => e.conversation_id)?.conversation_id }
}

// อ่านหรือเก็บกวาดการจองของชื่อทดสอบใน container booking-mcp
function bookingDb(sql, name) {
  const code = 'import sqlite3,sys; c=sqlite3.connect("/data/booking.db"); r=c.execute(sys.argv[1],(sys.argv[2],)).fetchone(); c.commit(); print(r[0] if r else "")'
  return execFileSync('docker', ['exec', 'booking-mcp', 'python', '-c', code, sql, name], { encoding: 'utf8' }).trim()
}

const day = (offset) => new Date(Date.now() + offset * 86_400_000).toISOString().slice(0, 10)

async function main(args) {
  const suiteArg = args.indexOf('--suite')
  const suite = suiteArg < 0 ? 'agent' : args.splice(suiteArg, 2)[1]
  const ids = args
  const apiKey = process.env.DIFY_AGENT_API_KEY
  if (!apiKey || apiKey === 'CHANGE_ME') throw new Error(`ใส่ DIFY_AGENT_API_KEY ในไฟล์ ${suite}/.env ก่อน`)
  const client = new ChatClient({
    apiKey,
    baseUrl: process.env.DIFY_BASE_URL || 'http://localhost:8080/v1',
    timeout: 180,
    maxRetries: 0,
  })
  const dir = new URL(`../${suite}/`, import.meta.url)
  const all = JSON.parse(readFileSync(new URL('questions.json', dir), 'utf8'))
  const cases = ids.length ? all.filter((c) => ids.includes(String(c.id))) : all
  const cell = (s) => s.replace(/\s+/g, ' ').replaceAll('|', '\\|').slice(0, 160)
  const run = Date.now().toString(36)
  const rows = []
  let passed = 0
  let asked = 0
  for (const c of cases) {
    const name = `ผู้ทดสอบ ${run}-${c.id}`
    const fill = (s) => s.replaceAll('{name}', name).replaceAll('{in}', day(60)).replaceAll('{out}', day(62))
    const turns = c.turns ?? [c]
    let conversationId
    for (const [i, turn] of turns.entries()) {
      if (asked++) await sleep(GAP_SECONDS * 1000)
      const question = fill(turn.question)
      const reply = await ask(client, question, conversationId).catch((e) => ({ calls: [], answer: '', error: e.message }))
      const { calls, answer, error } = reply
      conversationId = reply.conversationId ?? conversationId
      const problems = []
      if (error) problems.push('error')
      else if (!passes(turn, calls)) problems.push('เครื่องมือไม่ตรง')
      if (!turn.mayConfirm && confirmed(calls)) problems.push('confirm=true ก่อนผู้ใช้ยืนยัน')
      if (turn.bookings !== undefined) {
        const count = Number(bookingDb("select count(*) from bookings where guest_name=? and status='confirmed'", name))
        if (count !== turn.bookings) problems.push(`การจองใน database ${count} ควรเป็น ${turn.bookings}`)
      }
      const ok = problems.length === 0
      passed += ok
      const id = turns.length > 1 ? `${c.id}.${i + 1}` : `${c.id}`
      const used = calls.map((x) => x.name).join(', ') || 'ไม่ใช้'
      const verdict = ok ? 'ผ่าน' : `ไม่ผ่าน: ${problems.join(', ')}`
      console.log(`ข้อ ${id}: ${verdict} (${used})${error ? ` error: ${error}` : ''}`)
      rows.push(`| ${id} | ${cell(question)} | ${turn.expect.join(', ') || 'ไม่ใช้'} | ${used} | ${cell(calls.map((x) => x.input).join(' '))} | ${verdict} | ${cell(error || answer)} |`)
    }
    // ไม่ให้การจองจากการทดสอบค้างกินห้องของรอบถัดไป
    if (turns.some((t) => t.bookings !== undefined)) bookingDb("update bookings set status='cancelled' where guest_name=?", name)
  }
  // รันเฉพาะบางข้อเป็นการลอง จึงไม่เขียนทับรายงาน
  if (ids.length) return
  writeFileSync(new URL('results.md', dir), [
    '# ผลตรวจการเลือกเครื่องมือของ agent', '',
    `ผ่าน ${passed}/${rows.length} ข้อความ (ตรวจเครื่องมือ การ confirm และ database เท่านั้น ความถูกต้องของคำตอบต้องอ่านเอง)`, '',
    '| ข้อ | ข้อความ | ควรใช้ | ใช้จริง | พารามิเตอร์ | ผล | คำตอบ |', '|---|---|---|---|---|---|---|', ...rows, '',
  ].join('\n'))
  console.log(`ผ่าน ${passed}/${rows.length} เขียน ${suite}/results.md แล้ว`)
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  main(process.argv.slice(2)).catch((e) => {
    console.error(e.message)
    process.exit(1)
  })
}
