# demo-dify-rag

Dify chatflow: ถามนโยบายบริษัท (RAG จากเอกสาร) หรือยอดขาย (HTTP node -> `sql-api` -> Postgres), แยกทางด้วย question classifier.

![architecture](dify_workflow_architecture.svg)

## ไฟล์
- `dify-flow.yml` import ใน Dify Studio (ต้องตั้ง `SQL_API_KEY`, โมเดล และ knowledge base ใหม่)
- `sql-api/` FastAPI read-only, รัน named query เท่านั้น, key ต่อแผนก (`cp .env.example .env` แล้วใส่ key)
- `sample-docs/` เอกสารตัวอย่าง (ข้อมูลสมมติ)
- `test-questions.md`, `challenges.md` ชุดทดสอบและโจทย์ศึกษา

## รัน sql-api
```bash
cd sql-api && cp .env.example .env   # ใส่ API_KEYS จริง
docker compose up -d --build         # ต้องมี network dify_default (Dify รันอยู่)
```
Dify ต้องอนุญาต host ภายใน: `SSRF_PROXY_ALLOW_PRIVATE_DOMAINS=sql-api`
