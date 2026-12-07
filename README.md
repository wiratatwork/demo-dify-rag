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
