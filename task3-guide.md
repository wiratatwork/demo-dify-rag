# ข้อ 3: ถามยอดขายด้วยภาษาคน

โจทย์: ใช้ HTTP node เรียก sql-api ให้ถามว่า "acme ซื้ออะไรบ้าง" แล้วสรุปเป็นประโยค

เสร็จเมื่อ: ใส่ key แผนกผิดแล้วได้ error และบอทไม่ตอบข้อมูลแผนกอื่น

ตอนนี้ flow เรียกได้แค่ `sales_total_by_product` (ยอดรวมต่อสินค้า) ยังตอบ "acme ซื้ออะไรบ้าง" ไม่ได้

## 1. ให้ถาม "acme ซื้ออะไร" ได้

1. ในทางคลาส 2 ของ Dify เพิ่มโหนด **Parameter Extractor** ดึง `customer` (string) จาก `sys.query`
2. เพิ่มโหนด **If/Else** ถ้า `customer` ไม่ว่าง ไปเรียก `orders_by_customer` ถ้าว่างไปเรียก `sales_total_by_product` ตามเดิม
3. แก้ HTTP node ใหม่
   - `POST http://sql-api:8000/query/orders_by_customer`
   - header `x-api-key:{{#env.SQL_API_KEY#}}`
   - body JSON `{"customer": "{{#extract.customer#}}"}`
4. ให้โหนดสรุป (LLM) ตอบเป็นประโยคจากผล JSON เช่น "acme ซื้อ widget 2 ชิ้น ..."

## 2. ทดสอบเกณฑ์ "เสร็จเมื่อ" (key ผิด)

ทดสอบที่ API ก่อน เพราะเร็วกว่า:

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST localhost:8000/query/orders_by_customer -H 'x-api-key: wrong' -H 'content-type: application/json' -d '{"customer":"acme"}'
```

| กรณี | ผลที่ถูกต้อง |
|---|---|
| key ปลอม | `401` |
| key แผนก HR เรียก query ฝั่งขาย | `404` |

พอร์ต 8000 อาจไม่ได้เปิดออกนอก Docker ถ้าต่อไม่ได้ ให้ทดสอบผ่านโหนดใน Dify แทน

จากนั้นในแชท Dify เปลี่ยน `SQL_API_KEY` เป็นค่าผิด แล้วถาม "acme ซื้ออะไรบ้าง" บอทต้องแจ้งว่าเรียกข้อมูลไม่ได้ ไม่เดาคำตอบ ถ้า LLM ยังแต่งคำตอบเอง ให้เพิ่ม If/Else ตรวจ `status_code` ของ HTTP node ก่อนส่งให้ LLM

## ข้อควรระวัง

ถ้า extractor ดึงชื่อผิด (เช่น "Acme") `WHERE customer = :customer` จะไม่เจอแถว บอทต้องตอบว่า "ไม่พบข้อมูล" ไม่ใช่แต่งเอง
