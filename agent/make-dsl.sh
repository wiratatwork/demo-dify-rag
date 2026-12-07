#!/bin/sh
# เติม id ของ custom tool "sql_api_sales" ลง template แล้วได้ไฟล์สำหรับ import
set -eu
cd "$(dirname "$0")"
id=$(docker exec dify-db_postgres-1 psql -U postgres -d dify -Atc "select id from tool_api_providers where name = 'sql_api_sales'")
[ "$(printf '%s\n' "$id" | grep -c .)" = 1 ] || { echo "ต้องมี custom tool ชื่อ sql_api_sales หนึ่งตัวใน Dify ก่อน" >&2; exit 1; }
sed "s/__SQL_PROVIDER_ID__/$id/g" agent-app.template.yml > agent-app.yml
echo "สร้าง $(pwd)/agent-app.yml แล้ว นำไป import ได้"
