# ผลวัดคุณภาพ RAG

ค่าค้นคืน: hybrid 0.8/0.2, Top K 4, threshold 0.6, chunk overlap 50

ข้อจำกัด: ใน Dify 1.20.0 โหมด hybrid ใช้คะแนน full-text แทนคะแนน vector เมื่อ chunk ถูกค้นเจอทั้งสองทาง คอลัมน์ embedding ในตารางนี้จึงยังเทียบโมเดลกันไม่ได้

## รอบ 1: การค้นคืน (ไม่ใช้ LLM)

| ชุด | chunk | ตัวแบ่ง | embedding | Hit rate | MRR | ข้อ "ไม่รู้" ที่ค้นไม่เจออะไร |
|---|---|---|---|---|---|---|
| eval-150-para-e2 | 150 | `'\n\n'` | gemini-embedding-2 | 0.94 | 0.80 | 0/4 |
| eval-150-para-e001 | 150 | `'\n\n'` | gemini-embedding-001 | 0.94 | 0.80 | 0/4 |
| eval-300-para-e2 (ของแอป) | 300 | `'\n\n'` | gemini-embedding-2 | 0.88 | 0.84 | 1/4 |
| eval-300-para-e001 | 300 | `'\n\n'` | gemini-embedding-001 | 0.88 | 0.84 | 1/4 |
| eval-600-para-e2 | 600 | `'\n\n'` | gemini-embedding-2 | 0.88 | 0.81 | 2/4 |
| eval-600-para-e001 | 600 | `'\n\n'` | gemini-embedding-001 | 0.88 | 0.81 | 2/4 |
| eval-150-line-e2 | 150 | `'\n'` | gemini-embedding-2 | 0.81 | 0.66 | 0/4 |
| eval-150-line-e001 | 150 | `'\n'` | gemini-embedding-001 | 0.81 | 0.66 | 0/4 |
| eval-300-line-e2 | 300 | `'\n'` | gemini-embedding-2 | 0.81 | 0.66 | 0/4 |
| eval-300-line-e001 | 300 | `'\n'` | gemini-embedding-001 | 0.81 | 0.66 | 0/4 |
| eval-600-line-e2 | 600 | `'\n'` | gemini-embedding-2 | 0.81 | 0.66 | 0/4 |
| eval-600-line-e001 | 600 | `'\n'` | gemini-embedding-001 | 0.81 | 0.66 | 0/4 |

## รอบ 2: คำตอบ (Ragas, ตัวตัดสิน gemini-3.5-flash-lite)

| ชุด | ContextRecall | Faithfulness | ตอบว่าไม่พบทั้งที่มีคำตอบ | ข้อ "ไม่รู้" ตอบถูก | LLM calls |
|---|---|---|---|---|---|
| eval-150-para-e2 | 0.97 | 0.94 | 0/16 | 4/4 | 81 |
| eval-300-para-e2 | 0.91 | 0.88 | 1/16 | 4/4 | 67 |

คำถามมีแค่ 20 ข้อ ความต่างเล็กน้อยไม่พอสรุปว่าชุดไหนดีกว่า
