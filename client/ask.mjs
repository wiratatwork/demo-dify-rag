// ส่งคำถามไปยังแอป Dify (chatflow) แล้วพิมพ์คำตอบ
// ใช้: node --env-file=.env ask.mjs "คำถาม" [--employee-id E001] [--conversation-id <id>]
import { parseArgs } from 'node:util'
import { ChatClient, DifyError } from 'dify-client'

const { values, positionals } = parseArgs({
  allowPositionals: true,
  options: {
    'employee-id': { type: 'string' },
    'conversation-id': { type: 'string' },
  },
})
const query = positionals.join(' ').trim()
const apiKey = process.env.DIFY_API_KEY

if (!query) fail('ใส่คำถามด้วย เช่น node --env-file=.env ask.mjs "ลาพักร้อนได้กี่วัน"')
if (!apiKey) fail('ไม่พบ DIFY_API_KEY (ใส่ในไฟล์ .env ดูตัวอย่างใน .env.example)')

const client = new ChatClient({
  apiKey,
  baseUrl: process.env.DIFY_BASE_URL || 'http://localhost:8080/v1',
  timeout: 120, // วินาที
  maxRetries: 0, // ค่า default คือ 3 ซึ่งจะส่ง POST ซ้ำและเรียกโมเดลซ้ำ
})

try {
  const { data } = await client.createChatMessage({
    query,
    inputs: values['employee-id'] ? { employee_id: values['employee-id'] } : {},
    user: 'ask-cli',
    response_mode: 'blocking',
    conversation_id: values['conversation-id'],
  })
  console.log(data.answer)
  console.error(`conversation_id: ${data.conversation_id}`)
} catch (error) {
  if (!(error instanceof DifyError)) throw error
  const detail = error.responseBody?.message ?? error.message
  fail(`เรียก Dify ไม่สำเร็จ${error.statusCode ? ` (HTTP ${error.statusCode})` : ''}: ${detail}`)
}

function fail(message) {
  console.error(message)
  process.exit(1)
}
