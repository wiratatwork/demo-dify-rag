# demo-dify-rag

Dify chatflow: ถามนโยบายบริษัท (RAG จากเอกสาร) หรือยอดขาย (HTTP node -> `sql-api` -> Postgres), แยกทางด้วย question classifier.

![architecture](dify_workflow_architecture.svg)

## ไฟล์
- `dify-flow.yml` import ใน Dify Studio (ต้องตั้ง `SQL_API_KEY`, โมเดล และ knowledge base ใหม่)
- `sql-api/` FastAPI read-only, รัน named query เท่านั้น, key ต่อแผนก (`cp .env.example .env` แล้วใส่ key)
- `sample-docs/` เอกสารตัวอย่าง (ข้อมูลสมมติ)
- `test-questions.md`, `challenges.md` ชุดทดสอบและโจทย์ศึกษา

## ถามผ่าน API (`client/`)
ใช้ [SDK ทางการ `dify-client`](https://www.npmjs.com/package/dify-client), ต้องใช้ Node 20.6 ขึ้นไป (`--env-file`)
```bash
cd client && npm ci && cp .env.example .env   # ใส่ API key ของแอป (หน้า API Access)
node --env-file=.env ask.mjs "ลาพักร้อนได้กี่วัน"
npm test
```

## วัดคุณภาพ RAG (`eval/`)
รอบ 1 วัดการค้นคืน 12 ชุด (ไม่ใช้ LLM), รอบ 2 ใช้ [Ragas](https://docs.ragas.io) กับ 2 ชุดที่ดีสุด ผลอยู่ใน `eval/results.md`
```bash
cd eval && cp -n .env.example .env       # ใส่ Knowledge API key และ Google API key
docker compose run --rm --build eval retrieval
docker compose run --rm eval answers
```
ลบ `eval/results/` เมื่อต้องการรันใหม่ทั้งหมด

## รัน sql-api
```bash
cd sql-api && cp .env.example .env   # ใส่ API_KEYS จริง
docker compose up -d --build         # ต้องมี network dify_default (Dify รันอยู่)
```
Dify ต้องอนุญาต host ภายใน: `SSRF_PROXY_ALLOW_PRIVATE_DOMAINS=sql-api`

## Agent เลือกเครื่องมือ (`agent/`)

แอป agent เลือกระหว่างคลัง `นโยบายบริษัท`, sql-api (แผนก sales) และ DuckDuckGo
คำค้นเว็บถูกส่งออกนอกเครื่อง ใช้กับข้อมูลสมมติเท่านั้น

1. ติดตั้ง plugin `langgenius/duckduckgo`
2. สร้าง custom tool ชื่อ `sql_api_sales` จาก `agent/sql-api-sales.yaml` ตั้ง Authorization เป็น API key ใน header `X-API-Key` (key แผนก sales)
3. `sh agent/make-dsl.sh` แล้ว import `agent/agent-app.yml` และ Publish (id ของคลังความรู้ใน template เป็นของเครื่องนี้ ถ้า import ที่อื่นให้เลือกคลังใหม่)
4. สร้าง API key ของแอป ใส่ใน `agent/.env` (ดู `agent/.env.example`)
5. ทดสอบ: `cd client && node --env-file=../agent/.env agent-eval.mjs` ได้ผลใน `agent/results.md` (ระบุเลขข้อต่อท้ายได้ถ้าต้องการลองบางข้อ)

## จองห้องพักผ่าน MCP (`booking-mcp/`)

MCP server (Streamable HTTP, [MCP Python SDK](https://py.sdk.modelcontextprotocol.io/)) ให้ agent ถามห้อง เช็กห้องว่าง จอง ดู และยกเลิก

ข้อจำกัด: `confirm` ถูกเติมโดย LLM จึงไม่ใช่การบังคับจริง และชื่อผู้จองไม่ใช่การยืนยันตัวตน ใช้กับข้อมูลสมมติเท่านั้น

1. `cd booking-mcp && cp -n .env.example .env` แล้วตั้ง `BOOKING_MCP_TOKEN` เป็นค่าสุ่ม (เช่น `openssl rand -hex 32`)
2. `docker compose up -d --build` (ต้องมี network `dify_default`)
3. ใน `.env` ของ Dify เพิ่ม `booking-mcp` ใน `SSRF_PROXY_ALLOW_PRIVATE_DOMAINS` (คั่นด้วย `,`) แล้ว recreate `ssrf_proxy`
4. ใน Dify เพิ่ม MCP server: URL `http://booking-mcp:8000/mcp`, server identifier `booking`, header `Authorization: Bearer <token>`
5. import `booking-mcp/booking-agent.yml`, Publish, สร้าง API key แล้วใส่ `DIFY_AGENT_API_KEY` ใน `booking-mcp/.env`

ทดสอบ server: `docker compose run --rm --no-deps booking-mcp python -m unittest`

ทดสอบ agent: `cd client && node --env-file=../booking-mcp/.env agent-eval.mjs --suite booking-mcp` ได้ผลใน `booking-mcp/results.md`
รอบล่าสุดผ่าน 11/12 ข้อความ ข้อ 1 ล้มเพราะ Gemini ตอบ `high demand` และผ่านเมื่อรันซ้ำ (รายงานยังเป็นผลรอบเต็ม)
