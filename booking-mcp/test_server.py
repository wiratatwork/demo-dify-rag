import os
import tempfile
import unittest
from datetime import date, timedelta

from mcp import Client

import server


def day(offset):
    return (date.today() + timedelta(days=offset)).isoformat()


STAY = {"check_in": day(10), "check_out": day(12)}
FAMILY = {"room_type": "family", "guests": 3, "guest_name": "สมชาย ทดสอบ", **STAY}


class BookingTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        os.environ["BOOKING_DB"] = f"{tmp.name}/test.db"
        server.init_db()

    async def call(self, name, args, error=False):
        async with Client(server.mcp) as client:
            result = await client.call_tool(name, args)
        self.assertEqual(result.is_error, error, result.content)
        return result.content[0].text if error else result.structured_content

    async def free_family(self):
        rooms = (await self.call("check_availability", {"guests": 3, **STAY}))["rooms"]
        return rooms[0]["available"] if rooms else 0

    async def test_preview_does_not_book(self):
        result = await self.call("create_booking", FAMILY)
        self.assertEqual((result["status"], result["total_price"]), ("preview", 4800))
        self.assertEqual(await self.free_family(), 1)

    async def test_full_then_cancel_frees_room(self):
        code = (await self.call("create_booking", {**FAMILY, "confirm": True}))["booking_code"]
        self.assertEqual(await self.free_family(), 0)
        self.assertIn("เต็ม", await self.call("create_booking", {**FAMILY, "confirm": True}, error=True))

        who = {"booking_code": code, "guest_name": "สมชาย ทดสอบ"}
        await self.call("get_booking", {**who, "guest_name": "คนอื่น"}, error=True)
        self.assertEqual((await self.call("cancel_booking", who))["status"], "preview")
        self.assertEqual(await self.free_family(), 0)
        await self.call("cancel_booking", {**who, "confirm": True})
        self.assertEqual(await self.free_family(), 1)

    async def test_back_to_back_bookings_count_per_night(self):
        for check_in, check_out in ((day(10), day(11)), (day(11), day(12))):
            await self.call("create_booking", {**FAMILY, "check_in": check_in, "check_out": check_out, "confirm": True})
        longer = {"guests": 3, "check_in": day(12), "check_out": day(13)}
        self.assertEqual((await self.call("check_availability", longer))["rooms"][0]["available"], 1)

    async def test_bad_input_rejected(self):
        for change in ({"check_in": day(-1)}, {"check_out": day(10)}, {"check_in": "พรุ่งนี้"},
                       {"guests": 9}, {"guest_name": " "}, {"room_type": "suite"}):
            await self.call("create_booking", {**FAMILY, **change}, error=True)

    async def test_token(self):
        os.environ.pop("BOOKING_MCP_TOKEN", None)
        self.assertIsNone(await server.StaticToken().verify_token(""))
        os.environ["BOOKING_MCP_TOKEN"] = "test-token"
        self.assertIsNone(await server.StaticToken().verify_token("wrong"))
        self.assertIsNotNone(await server.StaticToken().verify_token("test-token"))


if __name__ == "__main__":
    unittest.main()
