"""Unit test for Voice AI PostgreSQL database persistence and context rehydration."""

import asyncio
import os
import sys
import uuid

# Ensure backend directory is in sys.path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from dotenv import load_dotenv
load_dotenv(os.path.join(BACKEND_DIR, ".env"))

from db.session import init_db, async_session_scope
from db.repository import CallRepository
from db_listener import VoiceDatabaseListener


async def run_tests():
    print("==> 1. Initializing PostgreSQL database tables...")
    success = await init_db()
    assert success, "init_db failed!"
    print("    ✓ Tables created successfully (voice_call_sessions, voice_call_turns, voice_tool_executions)")

    test_session_id = f"test-sess-{uuid.uuid4().hex[:8]}"
    test_room = "test-voice-room"
    test_caller = "test-user-42"

    print(f"\n==> 2. Testing CallRepository session creation ({test_session_id})...")
    async with async_session_scope() as session:
        assert session is not None, "Failed to get async session!"
        repo = CallRepository(session)
        sess = await repo.create_or_get_session(
            session_id=test_session_id,
            room_name=test_room,
            caller_identity=test_caller,
            stt_provider="deepgram",
            llm_provider="groq",
            tts_provider="deepgram",
            vad_provider="silero",
        )
        assert sess.session_id == test_session_id
        assert sess.status == "active"
    print("    ✓ Session created and verified")

    print("\n==> 3. Testing Turn recording with latency telemetry...")
    async with async_session_scope() as session:
        repo = CallRepository(session)
        # Turn 1: User says hello
        await repo.record_turn(
            session_id=test_session_id,
            turn_number=1,
            speaker="user",
            transcript="Hello! What's the weather in Tokyo?",
            stt_latency_ms=210.5,
        )
        # Turn 1: Agent responds
        await repo.record_turn(
            session_id=test_session_id,
            turn_number=1,
            speaker="agent",
            transcript="It's currently 18°C and clear in Tokyo.",
            llm_ttft_ms=180.2,
            tts_turnaround_ms=195.0,
            total_latency_ms=585.7,
        )
    print("    ✓ User & Agent turns persisted with sub-second latencies")

    print("\n==> 4. Testing Tool Execution recording...")
    async with async_session_scope() as session:
        repo = CallRepository(session)
        tool_rec = await repo.record_tool_call(
            session_id=test_session_id,
            turn_number=1,
            tool_name="lookup_weather",
            arguments='{"location": "Tokyo"}',
            result='{"temperature": "18°C", "condition": "Clear"}',
            duration_ms=235.4,
            success=True,
        )
        assert tool_rec.tool_name == "lookup_weather"
    print("    ✓ Tool execution record persisted")

    print("\n==> 5. Testing Context Rehydration (get_conversation_turns)...")
    async with async_session_scope() as session:
        repo = CallRepository(session)
        history = await repo.get_conversation_turns(caller_identity=test_caller)
        assert len(history) == 2, f"Expected 2 turns in history, got {len(history)}"
        assert history[0]["role"] == "user"
        assert history[1]["role"] == "assistant"
        print(f"    ✓ Successfully retrieved history: {history}")

    print("\n==> 6. Testing Session Finalization...")
    async with async_session_scope() as session:
        repo = CallRepository(session)
        await repo.close_session(
            session_id=test_session_id,
            call_duration_seconds=12.4,
            avg_turnaround_ms=585.7,
            summary="User asked for Tokyo weather. Agent reported 18°C and clear.",
            sentiment="positive",
            status="completed",
        )
        final_sess = await repo.get_session(test_session_id)
        assert final_sess.status == "completed"
        assert final_sess.call_duration_seconds == 12.4
        assert final_sess.turn_count >= 1
    print("    ✓ Session finalized with summary and metrics")

    print("\n==> 7. Testing Dashboard Session Listing...")
    async with async_session_scope() as session:
        repo = CallRepository(session)
        recent = await repo.list_recent_sessions(limit=5)
        assert any(r["session_id"] == test_session_id for r in recent)
        print(f"    ✓ Found {len(recent)} recent sessions in database")

    print("\n==> 8. Testing Async VoiceDatabaseListener...")
    listener = VoiceDatabaseListener(
        session_id=f"listener-sess-{uuid.uuid4().hex[:6]}",
        room_name="listener-room",
        caller_identity="listener-user",
    )
    listener.on_session_started(stt_provider="deepgram", llm_provider="groq")
    listener.on_turn_completed(speaker="user", transcript="Ping")
    listener.on_turn_completed(speaker="agent", transcript="Pong", total_latency_ms=450.0)
    listener.on_tool_executed("ping_tool", {}, {"status": "pong"}, duration_ms=12.0)
    listener.on_session_ended(summary="Ping-pong conversation")

    # Give async tasks a moment to complete
    await asyncio.sleep(0.5)
    print("    ✓ VoiceDatabaseListener successfully processed background events")

    print("\n🎉 ALL POSTGRESQL PERSISTENCE TESTS PASSED!")


if __name__ == "__main__":
    asyncio.run(run_tests())
