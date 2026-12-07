import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import { fileURLToPath } from 'node:url'

const run = promisify(execFile)
const script = fileURLToPath(new URL('./ask.mjs', import.meta.url))

// รัน ask.mjs กับ Dify จำลอง แล้วคืน request ที่ได้รับกับผลของสคริปต์
async function ask(status, reply, args) {
  const requests = []
  const server = createServer((req, res) => {
    let body = ''
    req.on('data', (chunk) => (body += chunk))
    req.on('end', () => {
      requests.push({ url: req.url, auth: req.headers.authorization, body: JSON.parse(body) })
      res.writeHead(status, { 'content-type': 'application/json' }).end(JSON.stringify(reply))
    })
  })
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  const env = { DIFY_API_KEY: 'app-test', DIFY_BASE_URL: `http://127.0.0.1:${server.address().port}/v1` }
  const result = await run(process.execPath, [script, ...args], { env }).catch((error) => error)
  server.close()
  return { requests, ...result }
}

test('ส่งคำถามและพิมพ์คำตอบ', async () => {
  const r = await ask(200, { answer: '10 วัน', conversation_id: 'c1' }, ['ลาได้กี่วัน', '--employee-id', 'E001'])
  assert.equal(r.stdout, '10 วัน\n')
  assert.match(r.stderr, /conversation_id: c1/)
  assert.equal(r.requests[0].url, '/v1/chat-messages')
  assert.equal(r.requests[0].auth, 'Bearer app-test')
  const { query, inputs, user, response_mode } = r.requests[0].body
  assert.deepEqual(
    { query, inputs, user, response_mode },
    { query: 'ลาได้กี่วัน', inputs: { employee_id: 'E001' }, user: 'ask-cli', response_mode: 'blocking' },
  )
})

test('key ผิด: exit 1, บอก 401, ไม่พิมพ์ key', async () => {
  const r = await ask(401, { code: 'unauthorized', message: 'Access token is invalid' }, ['x'])
  assert.equal(r.code, 1)
  assert.match(r.stderr, /HTTP 401.*Access token is invalid/)
  assert.doesNotMatch(r.stderr, /app-test/)
})

test('error 500 ไม่ส่งซ้ำ', async () => {
  const r = await ask(500, { message: 'boom' }, ['x'])
  assert.equal(r.code, 1)
  assert.equal(r.requests.length, 1)
})
