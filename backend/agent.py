"""LiveKit Voice Agent Entrypoint.

Fully provider-agnostic, zero-hardcoding voice bot engine with:
- Sub-second speech-to-speech turnaround latency
- Native asynchronous PostgreSQL persistence (VoiceDatabaseListener)
- Context rehydration (long-term caller memory across sessions)
- Granular latency and function tool telemetry
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
import uuid
from pathlib import Path
from dotenv import load_dotenv

from livekit import rtc

# Ensure the backend directory is in the import path
backend_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(backend_dir))

# Load .env variables
load_dotenv(dotenv_path=backend_dir / ".env")

from typing import AsyncIterable, AsyncGenerator
from livekit import agents
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    AutoSubscribe,
    JobContext,
    JobProcess,
    cli,
    TurnHandlingOptions,
    EndpointingOptions,
    PreemptiveGenerationOptions,
    InterruptionOptions,
)
from livekit.agents.voice import ModelSettings
from factories import (
    get_agent_persona,
    get_stt,
    get_llm,
    get_tts,
    get_vad,
)
from tools import get_default_tools
from db.session import init_db, async_session_scope, dispose_async_engine
from db.repository import CallRepository
from db_listener import VoiceDatabaseListener
from audio_recorder import CallAudioRecorder
from telephony import (
    TelephonyIngressInfo,
    extract_telephony_ingress,
    resolve_caller_identity,
)

logger = logging.getLogger("voice_agent")


def prewarm(proc: JobProcess):
    """Prewarm heavy dependencies and initialize database tables during worker boot."""
    try:
        from livekit.plugins import silero
        proc.userdata["vad"] = silero.VAD.load()
        logger.info("⚡ [Prewarm] Silero VAD neural network preloaded into memory")
    except Exception as e:
        logger.warning(f"Prewarm VAD warning: {e}")

    try:
        async def _prewarm_db():
            await init_db()
            await dispose_async_engine()

        asyncio.run(_prewarm_db())
        logger.info("💾 [Prewarm] PostgreSQL database schema verified and ready")
    except Exception as e:
        logger.warning(f"Database prewarm warning: {e}")


# Initialize server with prewarming and module preloads
server = AgentServer(
    setup_fnc=prewarm,
    preload_modules=[
        "rich",
        "httpx",
        "livekit.plugins.deepgram",
        "livekit.plugins.google",
        "livekit.plugins.groq",
    ],
)


@server.rtc_session()
async def entrypoint(ctx: JobContext):
    """Main real-time session entrypoint.

    Executes whenever a participant connects to a room or a console session starts.
    """
    room_name = ctx.room.name if ctx.room else "local-console"
    logger.info(f"Connecting to room: {room_name}")
    await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)

    # 0. Telephony Ingress & Merchant Identity Resolution
    ingress_info = extract_telephony_ingress(ctx.room)
    merchant_profile = None
    if ingress_info.clean_phone_digits:
        try:
            merchant_profile = await resolve_caller_identity(ingress_info.clean_phone_digits)
        except Exception as ex:
            logger.warning(f"Merchant resolution warning: {ex}")

    # Resolve caller identity and unique session ID
    caller_identity = ingress_info.caller_phone or "caller"
    if not ingress_info.caller_phone and ctx.room and ctx.room.remote_participants:
        caller_identity = next(iter(ctx.room.remote_participants.values())).identity
    session_id = f"call_{int(time.time())}_{uuid.uuid4().hex[:6]}"

    # Initialize asynchronous PostgreSQL database listener with telephony metadata
    db_listener = VoiceDatabaseListener(
        session_id=session_id,
        room_name=room_name,
        caller_identity=caller_identity,
        call_type=ingress_info.call_type,
        caller_phone=ingress_info.caller_phone,
        merchant_id=merchant_profile.merchant_id if merchant_profile else None,
        merchant_name=merchant_profile.merchant_name if merchant_profile else ingress_info.caller_name,
        sip_call_id=ingress_info.sip_call_id,
    )
    db_listener.on_session_started(
        stt_provider=os.getenv("STT_PROVIDER", "deepgram"),
        llm_provider=os.getenv("LLM_PROVIDER", "groq"),
        tts_provider=os.getenv("TTS_PROVIDER", "deepgram"),
        vad_provider=os.getenv("VAD_PROVIDER", "silero"),
        call_type=ingress_info.call_type,
        caller_phone=ingress_info.caller_phone,
        merchant_id=merchant_profile.merchant_id if merchant_profile else None,
        merchant_name=merchant_profile.merchant_name if merchant_profile else ingress_info.caller_name,
        sip_call_id=ingress_info.sip_call_id,
    )

    # Multi-track audio recorder for complete session playback
    audio_recorder = CallAudioRecorder(session_id=session_id)
    audio_recorder.start()

    session_start_time: float = time.time()
    last_turn_end_time: float | None = None
    last_turnaround_ms: float | None = None
    latest_metrics: dict[str, float | None] = {}
    call_end_reason: str = "agent hangup"
    call_status: str = "ended"
    call_finalized: bool = False
    agent_turn_count: int = 0
    current_agent_turn_id: str | None = None

    async def finalize_call():
        nonlocal call_finalized, call_end_reason, call_status
        if call_finalized:
            return
        call_finalized = True
        recording_file = await audio_recorder.stop()
        db_listener.on_session_ended(
            end_reason=call_end_reason,
            status=call_status,
            recording_path=recording_file,
        )

    def send_data_packet(data_dict: dict):
        """Asynchronously broadcast JSON telemetry/transcript packet to all room participants."""
        if ctx.room and ctx.room.local_participant:
            async def _publish():
                try:
                    payload = json.dumps(data_dict).encode("utf-8")
                    await ctx.room.local_participant.publish_data(payload, reliable=True)
                except Exception as ex:
                    logger.debug(f"Data broadcast failed: {ex}")
            asyncio.create_task(_publish())

    # Broadcast telephony ingress packet so UI immediately displays caller/merchant details
    send_data_packet({
        "type": "telephony_ingress",
        "is_sip_call": ingress_info.is_sip_call,
        "call_type": ingress_info.call_type,
        "caller_phone": ingress_info.caller_phone,
        "merchant_id": merchant_profile.merchant_id if merchant_profile else None,
        "merchant_name": merchant_profile.merchant_name if merchant_profile else ingress_info.caller_name,
        "business_name": merchant_profile.business_name if merchant_profile else None,
    })

    # 1. Dynamically load persona instructions and pipeline components with loud terminal and UI error propagation
    prewarmed_vad = ctx.proc.userdata.get("vad") if hasattr(ctx, "proc") else None
    try:
        caller_context = merchant_profile.to_prompt_context() if merchant_profile else None
        custom_greeting = None
        if merchant_profile:
            primary_device = merchant_profile.devices[0].device_model if merchant_profile.devices else "POS machine"
            custom_greeting = f"Hello {merchant_profile.to_greeting_name()}, welcome to Mswipe Support! How can I assist you with your {primary_device} today?"
        elif ingress_info.is_sip_call:
            custom_greeting = "Hello, welcome to Mswipe Support! How may I assist you with your POS machine today?"

        persona = get_agent_persona(caller_context=caller_context, custom_greeting=custom_greeting)
        stt = get_stt()
        llm = get_llm()
        tts = get_tts()
        vad = get_vad(prewarmed=prewarmed_vad)
    except Exception as e:
        err_msg = str(e)
        logger.error("\n" + "=" * 80)
        logger.error(f"❌ [AGENT INITIALIZATION FAILED]: {err_msg}")
        logger.error("=" * 80 + "\n")
        send_data_packet({
            "type": "error",
            "category": "initialization",
            "error": err_msg,
            "details": "Agent failed to load system prompt or initialize speech pipeline components.",
        })
        db_listener.on_error(err_msg)
        call_end_reason = f"initialization_failed: {err_msg}"
        call_status = "failed"
        await finalize_call()
        raise

    logger.info(
        f"Pipeline initialized: STT={stt.__class__.__name__}, "
        f"LLM={llm.__class__.__name__}, TTS={tts.__class__.__name__}, VAD={vad.__class__.__name__}"
    )

    # 2. Create real-time voice session tuned for instant, human-like conversation
    session = AgentSession(
        stt=stt,
        vad=vad,
        llm=llm,
        tts=tts,
        turn_handling=TurnHandlingOptions(
            turn_detection="vad",
            endpointing=EndpointingOptions(
                mode="dynamic",
                min_delay=0.2,       # Minimum silence before considering turn done
                max_delay=0.6,       # Maximum silence wait down from 2.5s default
            ),
            preemptive_generation=PreemptiveGenerationOptions(
                enabled=True,
                preemptive_tts=True, # Start synthesizing speech before turn commit
            ),
            interruption=InterruptionOptions(
                enabled=True,
                mode="vad",          # Local VAD barge-in with zero cloud 401 delays
                min_duration=0.1,    # Instant interruption when user speaks
            ),
        ),
    )

    # 3. Context Rehydration: Restore previous dialogue turns for this caller
    try:
        async with async_session_scope() as db_sess:
            if db_sess is not None:
                repo = CallRepository(db_sess)
                past_turns = await repo.get_conversation_turns(caller_identity=caller_identity, limit=6)
                if past_turns:
                    logger.info(f"💾 [Context Rehydration] Restoring {len(past_turns)} past turns for caller '{caller_identity}'")
                    for turn in past_turns:
                        session.history.add_message(role=turn["role"], content=turn["content"])
    except Exception as e:
        logger.warning(f"Context rehydration skipped: {e}")

    @session.on("metrics_collected")
    def on_metrics(event):
        nonlocal latest_metrics
        report = getattr(event, "metrics", None)
        if report:
            stt_delay = getattr(report, "transcription_delay", None)
            llm_ttft = getattr(report, "llm_node_ttft", None)
            tts_ttfb = getattr(report, "tts_node_ttfb", None)
            e2e = getattr(report, "e2e_latency", None)
            latest_metrics = {
                "stt_latency_ms": round(stt_delay * 1000, 1) if stt_delay else None,
                "llm_ttft_ms": round(llm_ttft * 1000, 1) if llm_ttft else None,
                "tts_turnaround_ms": round(tts_ttfb * 1000, 1) if tts_ttfb else None,
                "total_latency_ms": round(e2e * 1000, 1) if e2e else None,
            }

    @session.on("close")
    def on_session_close(event):
        nonlocal call_end_reason, call_status
        reason = getattr(event, "reason", None)
        reason_str = str(reason).upper()
        if "PARTICIPANT" in reason_str or "USER" in reason_str:
            call_end_reason = "user hangup"
            call_status = "ended"
        elif "TASK_COMPLETED" in reason_str:
            call_end_reason = "agent hangup"
            call_status = "ended"
        elif "ERROR" in reason_str:
            err = getattr(event, "error", None)
            call_end_reason = f"error {err}" if err else "error"
            call_status = "error"
        logger.info(f"🛑 [Session Close] Reason: {call_end_reason} (Status: {call_status})")
        asyncio.create_task(finalize_call())

    @session.on("error")
    def on_session_error(event):
        nonlocal call_end_reason, call_status
        err = getattr(event, "error", None)
        err_msg = str(err) if err else "Voice session encountered an unhandled error"
        call_end_reason = f"session_error: {err_msg}"
        call_status = "error"
        db_listener.on_error(err_msg)
        send_data_packet({
            "type": "error",
            "category": "session",
            "error": err_msg,
            "details": f"Live voice session error: {err_msg}",
        })
        logger.error(f"❌ [Session Error] {call_end_reason}")

    @session.on("user_input_transcribed")
    def on_user_transcript(event):
        nonlocal last_turn_end_time
        if event.transcript:
            offset_ms = round((time.time() - session_start_time) * 1000, 1)
            # Broadcast user speech (both interim for live typing and final on completion)
            send_data_packet({
                "type": "transcript",
                "sender": "user",
                "text": event.transcript,
                "is_final": event.is_final,
                "audio_offset_ms": offset_ms,
            })
            if event.is_final:
                last_turn_end_time = time.perf_counter()
                db_listener.on_turn_completed(
                    speaker="user",
                    transcript=event.transcript,
                    audio_offset_ms=offset_ms,
                )

    @session.on("agent_state_changed")
    def on_state_changed(event):
        nonlocal last_turn_end_time, last_turnaround_ms
        send_data_packet({
            "type": "agent_state",
            "state": str(event.new_state),
        })
        if event.new_state == "speaking" and last_turn_end_time is not None:
            last_turnaround_ms = (time.perf_counter() - last_turn_end_time) * 1000
            logger.info(f"⚡ [Latency] Turnaround Time: {last_turnaround_ms:.0f} ms (User speech -> Audio response)")
            last_turn_end_time = None
        elif event.new_state == "thinking":
            logger.info("🧠 [LLM] Processing query...")

    @session.on("conversation_item_added")
    def on_item_added(event):
        nonlocal last_turnaround_ms, current_agent_turn_id, latest_metrics
        item = event.item
        role = getattr(item, "role", None)
        content = getattr(item, "content", "")
        if isinstance(content, list):
            content = " ".join([str(c) for c in content])
        elif not isinstance(content, str):
            content = getattr(item, "text_content", str(content))

        if role == "assistant" and content:
            offset_ms = round((time.time() - session_start_time) * 1000, 1)
            # Broadcast final assistant response to frontend
            send_data_packet({
                "type": "transcript",
                "sender": "agent",
                "text": str(content),
                "is_final": True,
                "id": current_agent_turn_id or f"agent-turn-{agent_turn_count}",
                "audio_offset_ms": offset_ms,
            })
            db_listener.on_turn_completed(
                speaker="agent",
                transcript=str(content),
                stt_latency_ms=latest_metrics.get("stt_latency_ms"),
                llm_ttft_ms=latest_metrics.get("llm_ttft_ms"),
                tts_turnaround_ms=latest_metrics.get("tts_turnaround_ms"),
                total_latency_ms=latest_metrics.get("total_latency_ms") or last_turnaround_ms,
                audio_offset_ms=offset_ms,
            )
            last_turnaround_ms = None
            latest_metrics = {}

    @session.on("function_tools_executed")
    def on_tools_executed(event):
        nonlocal call_end_reason
        calls = getattr(event, "function_calls", [])
        outputs = getattr(event, "function_call_outputs", [])
        for call, output in zip(calls, outputs):
            is_err = getattr(output, "is_error", False)
            out_str = str(output.output)
            if call.name == "end_call":
                call_end_reason = "agent hung up via end_call tool"

            send_data_packet({
                "type": "tool_execution",
                "name": call.name,
                "arguments": getattr(call, "arguments", {}),
                "result": out_str,
                "is_error": is_err,
            })
            if is_err:
                err_text = f"Tool '{call.name}' failed: {out_str}"
                db_listener.on_error(err_text)
                send_data_packet({
                    "type": "error",
                    "category": "tool_execution",
                    "error": err_text,
                    "details": f"Tool execution failed for {call.name}",
                })
            db_listener.on_tool_executed(
                tool_name=call.name,
                arguments=call.arguments,
                result=output.output,
                success=not is_err,
            )

    def attach_audio_track(track: rtc.Track | None, source_label: str):
        if track and track.kind == rtc.TrackKind.KIND_AUDIO:
            if audio_recorder.add_track(track):
                logger.info(f"🎙️ [Audio Recorder] Bound {source_label} audio track: {getattr(track, 'sid', 'local')}")

    def scan_and_attach_all_tracks():
        """Ensure all existing remote participants (user/caller) and local participant (agent) have their audio recorded."""
        if not ctx.room:
            return
        # 1. Remote participants (user/caller audio)
        for p_id, participant in ctx.room.remote_participants.items():
            for pub_sid, pub in participant.track_publications.items():
                if pub.track:
                    attach_audio_track(pub.track, f"existing caller '{p_id}' track '{pub_sid}'")
        # 2. Local participant (assistant/agent audio)
        if ctx.room.local_participant:
            for pub_sid, pub in ctx.room.local_participant.track_publications.items():
                if pub.track:
                    attach_audio_track(pub.track, f"existing local agent track '{pub_sid}'")

    if ctx.room:
        # Initial scan to bind any tracks already subscribed during ctx.connect()
        scan_and_attach_all_tracks()

        @ctx.room.on("track_subscribed")
        def on_track_subscribed(track: rtc.Track, publication: rtc.TrackPublication, participant: rtc.Participant):
            attach_audio_track(track, f"subscribed track from caller '{participant.identity}'")

        @ctx.room.on("track_published")
        def on_track_published(publication: rtc.TrackPublication, participant: rtc.Participant):
            if publication.track:
                attach_audio_track(publication.track, f"published track from caller '{participant.identity}'")

        @ctx.room.on("participant_connected")
        def on_participant_connected(participant: rtc.Participant):
            logger.info(f"🎙️ Caller '{participant.identity}' joined room, checking tracks")
            for pub in participant.track_publications.values():
                if pub.track:
                    attach_audio_track(pub.track, f"newly connected caller '{participant.identity}'")

        @ctx.room.on("local_track_published")
        def on_local_track_pub(pub: rtc.LocalTrackPublication, track: rtc.Track):
            attach_audio_track(track, "local agent track")

        @ctx.room.on("data_received")
        def on_data_received(dp: rtc.DataPacket):
            """Handle incoming text packets from client or telephony DTMF signals."""
            try:
                # 1. Telephony DTMF signals (digit press from telephone keypad)
                if getattr(dp, "topic", "") == "lk.sip.dtmf" or hasattr(dp, "sip_dtmf"):
                    digit = getattr(dp, "sip_dtmf", None)
                    if digit:
                        key = getattr(digit, "digit", str(digit))
                        logger.info(f"🔢 [Telephony DTMF] Keypad digit received: {key}")
                        session.history.add_message(
                            role="user",
                            content=f"[Caller pressed telephone keypad: {key}]",
                        )
                        asyncio.create_task(session.generate_reply(user_input=f"[Caller pressed {key}]"))
                        return

                data = json.loads(dp.data.decode("utf-8"))
                if "text" in data:
                    user_text = data["text"].strip()
                    if user_text:
                        logger.info(f"💬 [Text Input] Triggering agent reply for: '{user_text}'")
                        asyncio.create_task(session.generate_reply(user_input=user_text))
            except Exception as e:
                logger.warning(f"Error handling incoming data: {e}")

        @ctx.room.on("participant_disconnected")
        def on_participant_left(participant):
            nonlocal call_end_reason, call_status
            logger.info(f"Caller '{participant.identity}' left room")
            call_end_reason = "user hangup"
            call_status = "ended"
            asyncio.create_task(finalize_call())

    # 6. Instantiate VoiceAssistantAgent with persona instructions and registered tools
    class VoiceAssistantAgent(Agent):
        async def tts_node(
            self,
            text: AsyncIterable[str],
            model_settings: ModelSettings,
        ) -> AsyncGenerator[rtc.AudioFrame, None]:
            nonlocal agent_turn_count, current_agent_turn_id
            agent_turn_count += 1
            turn_id = f"agent-turn-{agent_turn_count}"
            current_agent_turn_id = turn_id
            accumulated: list[str] = []

            async def text_interceptor() -> AsyncIterable[str]:
                async for chunk in text:
                    accumulated.append(chunk)
                    full_text = "".join(accumulated).strip()
                    if full_text:
                        send_data_packet({
                            "type": "transcript",
                            "sender": "agent",
                            "text": full_text,
                            "is_final": False,
                            "id": turn_id,
                        })
                    yield chunk

            async for frame in super().tts_node(text_interceptor(), model_settings):
                yield frame

    tools = get_default_tools()
    logger.info(f"Loaded {len(tools)} tools: {[t.info.name for t in tools]}")
    agent = VoiceAssistantAgent(instructions=persona.instructions, tools=tools)

    # Register shutdown callback to finalize call metrics, recording, and duration in PostgreSQL
    ctx.add_shutdown_callback(lambda: asyncio.create_task(finalize_call()))

    # 7. Start the conversational loop in the room
    await session.start(agent=agent, room=ctx.room)

    # Rescan and bind all tracks (caller remote tracks + agent local tracks)
    scan_and_attach_all_tracks()

    # 8. Greet user if a greeting is configured
    if persona.greeting:
        await session.say(persona.greeting)


if __name__ == "__main__":
    cli.run_app(server)
