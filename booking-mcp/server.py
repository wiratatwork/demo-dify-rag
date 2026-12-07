"""MCP server สอบถามและจองห้องพัก (ข้อมูลสมมติ) ผ่าน Streamable HTTP"""

import hmac
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Any

from mcp.server import MCPServer
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

URL = "http://booking-mcp:8000/mcp"
MAX_NIGHTS = 30
MAX_NAME = 80
# รหัส, ชื่อ, ความจุต่อห้อง, ราคาต่อคืน (บาท), จำนวนห้อง
ROOMS = [
    ("standard", "ห้องมาตรฐาน", 2, 900, 3),
    ("deluxe", "ห้องดีลักซ์", 2, 1500, 2),
    ("family", "ห้องครอบครัว", 4, 2400, 1),
]


@contextmanager
def db(write=False):
    con = sqlite3.connect(os.environ.get("BOOKING_DB", "/data/booking.db"), isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        # IMMEDIATE ล็อกการเขียนตั้งแต่ก่อนนับห้องว่าง สองคำขอจึงจองห้องสุดท้ายซ้อนกันไม่ได้
        con.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield con
        con.execute("COMMIT")
    finally:
        con.close()  # ปิดโดยไม่ COMMIT เท่ากับ rollback


def init_db():
    with db(write=True) as con:
        con.execute(
            "CREATE TABLE IF NOT EXISTS rooms (type TEXT PRIMARY KEY, name TEXT, capacity INT, price INT, total INT)"
        )
        con.execute(
            "CREATE TABLE IF NOT EXISTS bookings (code TEXT PRIMARY KEY, type TEXT, check_in TEXT, check_out TEXT,"
            " guests INT, guest_name TEXT, total_price INT, status TEXT)"
        )
        con.executemany("INSERT OR IGNORE INTO rooms VALUES (?,?,?,?,?)", ROOMS)


def parse_stay(check_in: str, check_out: str) -> tuple[date, date]:
    try:
        start, end = date.fromisoformat(check_in), date.fromisoformat(check_out)
    except ValueError:
        raise ToolError("วันที่ต้องเป็นรูปแบบ YYYY-MM-DD (ค.ศ.)") from None
    if start < date.today():
        raise ToolError(f"วันเข้าพักย้อนหลังไม่ได้ วันนี้คือ {date.today()}")
    if not 1 <= (end - start).days <= MAX_NIGHTS:
        raise ToolError(f"วันออกต้องหลังวันเข้า และพักได้ไม่เกิน {MAX_NIGHTS} คืน")
    return start, end


def free_rooms(con, room, start: date, end: date) -> int:
    """จำนวนห้องที่ว่างตลอดช่วง = จำนวนห้องทั้งหมด ลบคืนที่ถูกจองมากที่สุด"""
    booked = con.execute(
        "SELECT check_in, check_out FROM bookings WHERE type=? AND status='confirmed' AND check_in<? AND check_out>?",
        (room["type"], end.isoformat(), start.isoformat()),
    ).fetchall()
    nights = [(start + timedelta(days=i)).isoformat() for i in range((end - start).days)]
    busiest = max(sum(b["check_in"] <= night < b["check_out"] for b in booked) for night in nights)
    return room["total"] - busiest


def find_booking(con, booking_code: str, guest_name: str):
    row = con.execute("SELECT * FROM bookings WHERE code=?", (booking_code.strip().upper(),)).fetchone()
    # ข้อความเดียวกันทั้งกรณีไม่มีรหัสและชื่อไม่ตรง จะได้เดารหัสไม่ได้
    if not row or row["guest_name"].casefold() != guest_name.strip().casefold():
        raise ToolError("ไม่พบการจองที่ตรงกับรหัสและชื่อนี้")
    return row


class StaticToken(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        expected = os.environ.get("BOOKING_MCP_TOKEN", "")
        if expected and hmac.compare_digest(token.encode(), expected.encode()):
            return AccessToken(token=token, client_id="dify", scopes=[], resource=URL)
        return None


mcp = MCPServer(
    "booking",
    token_verifier=StaticToken(),
    auth=AuthSettings(issuer_url=URL, resource_server_url=URL, validate_token_resource=True),
)
READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)


@mcp.tool(annotations=READ)
def list_room_types() -> dict[str, Any]:
    """ประเภทห้อง ความจุ และราคาต่อคืน (บาท) พร้อมวันที่ของวันนี้ ใช้คำนวณคำว่าพรุ่งนี้หรือสัปดาห์หน้า"""
    with db() as con:
        rooms = con.execute("SELECT type, name, capacity, price FROM rooms").fetchall()
    return {"today": date.today().isoformat(), "rooms": [dict(r) for r in rooms]}


@mcp.tool(annotations=READ)
def check_availability(check_in: str, check_out: str, guests: int) -> dict[str, Any]:
    """ห้องที่ว่างและราคารวมของช่วงวันที่ รูปแบบวันที่ YYYY-MM-DD"""
    start, end = parse_stay(check_in, check_out)
    if guests < 1:
        raise ToolError("จำนวนผู้เข้าพักต้องอย่างน้อย 1")
    nights = (end - start).days
    with db() as con:
        rooms = [
            {"type": r["type"], "name": r["name"], "available": free_rooms(con, r, start, end),
             "total_price": r["price"] * nights}
            for r in con.execute("SELECT * FROM rooms WHERE capacity>=?", (guests,)).fetchall()
        ]
    return {"nights": nights, "rooms": [r for r in rooms if r["available"] > 0]}


@mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False))
def create_booking(room_type: str, check_in: str, check_out: str, guests: int, guest_name: str,
                   confirm: bool = False) -> dict[str, Any]:
    """จองห้อง เรียกด้วย confirm=false ก่อนเพื่อได้ใบสรุป ส่ง confirm=true เมื่อผู้ใช้ยืนยันใบสรุปแล้วเท่านั้น

    room_type: standard, deluxe หรือ family
    """
    start, end = parse_stay(check_in, check_out)
    name = guest_name.strip()
    if not 1 <= len(name) <= MAX_NAME:
        raise ToolError(f"ต้องมีชื่อผู้จอง ยาวไม่เกิน {MAX_NAME} ตัวอักษร")
    with db(write=confirm) as con:
        room = con.execute("SELECT * FROM rooms WHERE type=?", (room_type,)).fetchone()
        if not room:
            raise ToolError("ไม่มีประเภทห้องนี้ ใช้ standard, deluxe หรือ family")
        if not 1 <= guests <= room["capacity"]:
            raise ToolError(f"ห้องนี้พักได้ 1 ถึง {room['capacity']} คน")
        if free_rooms(con, room, start, end) < 1:
            raise ToolError("ห้องประเภทนี้เต็มในช่วงวันที่เลือก")
        booking = {"room_type": room_type, "check_in": check_in, "check_out": check_out, "guests": guests,
                   "guest_name": name, "total_price": room["price"] * (end - start).days}
        if not confirm:
            return {"status": "preview", "message": "ยังไม่ได้จอง ให้ผู้ใช้ยืนยันก่อน", **booking}
        code = "BK-" + secrets.token_hex(4).upper()
        con.execute(
            "INSERT INTO bookings VALUES (?,?,?,?,?,?,?,'confirmed')",
            (code, room_type, start.isoformat(), end.isoformat(), guests, name, booking["total_price"]),
        )
    return {"status": "confirmed", "booking_code": code, **booking}


@mcp.tool(annotations=READ)
def get_booking(booking_code: str, guest_name: str) -> dict[str, Any]:
    """ดูการจองหนึ่งรายการ ต้องมีทั้งรหัสจองและชื่อผู้จอง"""
    with db() as con:
        return dict(find_booking(con, booking_code, guest_name))


@mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False))
def cancel_booking(booking_code: str, guest_name: str, confirm: bool = False) -> dict[str, Any]:
    """ยกเลิกการจอง เรียกด้วย confirm=false ก่อน ส่ง confirm=true เมื่อผู้ใช้ยืนยันการยกเลิกแล้วเท่านั้น"""
    with db(write=confirm) as con:
        booking = dict(find_booking(con, booking_code, guest_name))
        if booking["status"] == "cancelled":
            raise ToolError("การจองนี้ยกเลิกไปแล้ว")
        if not confirm:
            return {**booking, "status": "preview", "message": "ยังไม่ได้ยกเลิก ให้ผู้ใช้ยืนยันก่อน"}
        con.execute("UPDATE bookings SET status='cancelled' WHERE code=?", (booking["code"],))
    return {**booking, "status": "cancelled"}


if __name__ == "__main__":
    if os.environ.get("BOOKING_MCP_TOKEN", "") in ("", "CHANGE_ME"):
        raise SystemExit("ตั้ง BOOKING_MCP_TOKEN ใน booking-mcp/.env ก่อน")
    init_db()
    mcp.run(
        transport="streamable-http",
        host="0.0.0.0",
        port=8000,
        transport_security=TransportSecuritySettings(allowed_hosts=["booking-mcp:*"], allowed_origins=[]),
    )
