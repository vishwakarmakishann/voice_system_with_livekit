"""
Phase 1 Verification Tests: Telephony Ingress, Merchant Identity Resolution & Persistence.
"""

import asyncio
import os
import unittest
from unittest.mock import MagicMock

# Load environment
from dotenv import load_dotenv
load_dotenv()

from telephony import (
    normalize_phone_number,
    extract_telephony_ingress,
    resolve_caller_identity,
    MerchantProfile,
    MerchantDevice,
)
from db.session import async_session_scope, init_db
from db.repository import CallRepository
from tools import get_default_tools, transfer_to_helpdesk


class TestPhase1Telephony(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await init_db()

    def test_phone_normalization(self):
        # 1. SIP URI format
        formatted, digits = normalize_phone_number("sip:+919820012345@plivo.carrier.net")
        self.assertEqual(formatted, "+919820012345")
        self.assertEqual(digits, "9820012345")

        # 2. National 10-digit format
        formatted, digits = normalize_phone_number("9820012345")
        self.assertEqual(formatted, "9820012345")
        self.assertEqual(digits, "9820012345")

        # 3. Spaces and dashes
        formatted, digits = normalize_phone_number("+91-98200-12345")
        self.assertEqual(formatted, "+919820012345")
        self.assertEqual(digits, "9820012345")

        # 4. Invalid numbers
        formatted, digits = normalize_phone_number("123")
        self.assertIsNone(formatted)
        self.assertIsNone(digits)

    async def test_merchant_identity_resolution(self):
        # Resolve seed merchant Rajesh Sharma
        profile = await resolve_caller_identity("9820012345")
        self.assertIsNotNone(profile)
        self.assertEqual(profile.merchant_id, "MID-982001")
        self.assertEqual(profile.merchant_name, "Rajesh Sharma")
        self.assertEqual(profile.business_name, "Sharma Electronics")
        self.assertEqual(profile.city, "Mumbai")
        self.assertGreater(len(profile.devices), 0)
        self.assertEqual(profile.to_greeting_name(), "Rajesh")

        # Context serialization for prompt
        ctx = profile.to_prompt_context()
        self.assertIn("Verified Caller Profile", ctx)
        self.assertIn("MID-982001", ctx)
        self.assertIn("Wisepad G2 POS", ctx)
        self.assertIn("Sharma Electronics", ctx)

    def test_telephony_ingress_detection(self):
        # 1. Mock web console room
        web_room = MagicMock()
        web_room.name = "room-web-console-123"
        web_room.remote_participants = {}
        info = extract_telephony_ingress(web_room)
        self.assertFalse(info.is_sip_call)
        self.assertEqual(info.call_type, "web_console")

        # 2. Mock SIP inbound room with participant
        sip_room = MagicMock()
        sip_room.name = "sip-inbound-9820012345"
        mock_p = MagicMock()
        mock_p.attributes = {
            "sip.phoneNumber": "+919820012345",
            "sip.callID": "call-sip-9988-aabb",
            "sip.trunkID": "trunk-mswipe-01",
        }
        mock_p.identity = "sip_9820012345"
        mock_p.name = "Rajesh Sharma"
        sip_room.remote_participants = {"p1": mock_p}

        info = extract_telephony_ingress(sip_room)
        self.assertTrue(info.is_sip_call)
        self.assertEqual(info.call_type, "sip_inbound")
        self.assertEqual(info.caller_phone, "+919820012345")
        self.assertEqual(info.clean_phone_digits, "9820012345")
        self.assertEqual(info.sip_call_id, "call-sip-9988-aabb")

    async def test_database_telephony_persistence(self):
        test_session_id = f"test_sip_call_{int(asyncio.get_event_loop().time() * 1000)}"
        async with async_session_scope() as session:
            self.assertIsNotNone(session)
            repo = CallRepository(session)
            rec = await repo.create_or_get_session(
                session_id=test_session_id,
                room_name="sip-inbound-9820012345",
                caller_identity="+919820012345",
                stt_provider="deepgram",
                llm_provider="groq",
                tts_provider="deepgram",
                vad_provider="silero",
                call_type="sip_inbound",
                caller_phone="+919820012345",
                merchant_id="MID-982001",
                merchant_name="Rajesh Sharma",
                sip_call_id="call-sip-uuid-1234",
            )
            self.assertEqual(rec.call_type, "sip_inbound")
            self.assertEqual(rec.caller_phone, "+919820012345")
            self.assertEqual(rec.merchant_id, "MID-982001")

        # Verify retrieval
        async with async_session_scope() as session:
            repo = CallRepository(session)
            fetched = await repo.get_session(test_session_id)
            self.assertIsNotNone(fetched)
            self.assertEqual(fetched.call_type, "sip_inbound")
            self.assertEqual(fetched.caller_phone, "+919820012345")
            self.assertEqual(fetched.merchant_id, "MID-982001")
            self.assertEqual(fetched.merchant_name, "Rajesh Sharma")
            self.assertEqual(fetched.sip_call_id, "call-sip-uuid-1234")

            # Clean up test record
            from sqlalchemy import delete
            from db.models import VoiceCallSessionRecord
            await session.execute(
                delete(VoiceCallSessionRecord).where(
                    VoiceCallSessionRecord.session_id == test_session_id
                )
            )

    def test_tools_registration(self):
        tools = get_default_tools()
        tool_names = [t.info.name for t in tools]
        self.assertIn("transfer_to_helpdesk", tool_names)
        self.assertIn("end_call", tool_names)
        self.assertIn("lookup_weather", tool_names)
        self.assertIn("get_current_time", tool_names)


if __name__ == "__main__":
    unittest.main()
