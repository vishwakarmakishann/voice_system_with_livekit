"""Decoupled, non-blocking asynchronous event listener for PostgreSQL voice logging."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from db.session import async_session_scope
from db.repository import CallRepository
from post_call import generate_post_call_analytics

logger = logging.getLogger("voice_db_listener")


class VoiceDatabaseListener:
    """Asynchronous, fire-and-forget database persistence manager for LiveKit sessions.

    Ensures zero audio jitter by running all database writes in background tasks.
    """

    def __init__(
        self,
        session_id: str,
        room_name: str,
        caller_identity: str,
        call_type: str = "web_console",
        caller_phone: str | None = None,
        merchant_id: str | None = None,
        merchant_name: str | None = None,
        sip_call_id: str | None = None,
    ) -> None:
        self.session_id = session_id
        self.room_name = room_name
        self.caller_identity = caller_identity
        self.call_type = call_type
        self.caller_phone = caller_phone
        self.merchant_id = merchant_id
        self.merchant_name = merchant_name
        self.sip_call_id = sip_call_id
        self.turn_counter = 0
        self.start_time = time.time()
        self.latencies: list[float] = []
        self.turns_history: list[dict[str, str]] = []
        self._tools_history: list[dict[str, Any]] = []
        self._errors_logged: list[str] = []
        self._session_initialized = False
        self._is_ended = False

    def on_session_started(
        self,
        stt_provider: str | None = None,
        llm_provider: str | None = None,
        tts_provider: str | None = None,
        vad_provider: str | None = None,
        call_type: str | None = None,
        caller_phone: str | None = None,
        merchant_id: str | None = None,
        merchant_name: str | None = None,
        sip_call_id: str | None = None,
    ) -> None:
        """Schedule session initialization in the background."""
        if call_type is not None:
            self.call_type = call_type
        if caller_phone is not None:
            self.caller_phone = caller_phone
        if merchant_id is not None:
            self.merchant_id = merchant_id
        if merchant_name is not None:
            self.merchant_name = merchant_name
        if sip_call_id is not None:
            self.sip_call_id = sip_call_id

        asyncio.create_task(
            self._async_session_started(
                stt_provider,
                llm_provider,
                tts_provider,
                vad_provider,
                self.call_type,
                self.caller_phone,
                self.merchant_id,
                self.merchant_name,
                self.sip_call_id,
            )
        )

    async def _async_session_started(
        self,
        stt_provider: str | None,
        llm_provider: str | None,
        tts_provider: str | None,
        vad_provider: str | None,
        call_type: str,
        caller_phone: str | None,
        merchant_id: str | None,
        merchant_name: str | None,
        sip_call_id: str | None,
    ) -> None:
        try:
            async with async_session_scope() as session:
                if session is None:
                    return
                repo = CallRepository(session)
                await repo.create_or_get_session(
                    session_id=self.session_id,
                    room_name=self.room_name,
                    caller_identity=self.caller_identity,
                    stt_provider=stt_provider,
                    llm_provider=llm_provider,
                    tts_provider=tts_provider,
                    vad_provider=vad_provider,
                    call_type=call_type,
                    caller_phone=caller_phone,
                    merchant_id=merchant_id,
                    merchant_name=merchant_name,
                    sip_call_id=sip_call_id,
                )
                self._session_initialized = True
        except Exception:
            logger.exception("Failed to initialize session %s in DB", self.session_id)

    def on_turn_completed(
        self,
        speaker: str,
        transcript: str,
        stt_latency_ms: float | None = None,
        llm_ttft_ms: float | None = None,
        tts_turnaround_ms: float | None = None,
        total_latency_ms: float | None = None,
        audio_offset_ms: float | None = None,
        was_interrupted: bool = False,
    ) -> None:
        """Schedule turn persistence in the background."""
        self.turn_counter += 1
        current_turn = self.turn_counter
        if transcript and transcript.strip():
            self.turns_history.append({"speaker": speaker, "transcript": transcript.strip()})
        if total_latency_ms:
            self.latencies.append(total_latency_ms)

        asyncio.create_task(
            self._async_turn_completed(
                turn_number=current_turn,
                speaker=speaker,
                transcript=transcript,
                stt_latency_ms=stt_latency_ms,
                llm_ttft_ms=llm_ttft_ms,
                tts_turnaround_ms=tts_turnaround_ms,
                total_latency_ms=total_latency_ms,
                audio_offset_ms=audio_offset_ms,
                was_interrupted=was_interrupted,
            )
        )

    async def _async_turn_completed(
        self,
        turn_number: int,
        speaker: str,
        transcript: str,
        stt_latency_ms: float | None,
        llm_ttft_ms: float | None,
        tts_turnaround_ms: float | None,
        total_latency_ms: float | None,
        audio_offset_ms: float | None,
        was_interrupted: bool,
    ) -> None:
        try:
            async with async_session_scope() as session:
                if session is None:
                    return
                repo = CallRepository(session)
                # Ensure session exists first
                if not self._session_initialized:
                    await repo.create_or_get_session(
                        session_id=self.session_id,
                        room_name=self.room_name,
                        caller_identity=self.caller_identity,
                    )
                    self._session_initialized = True

                await repo.record_turn(
                    session_id=self.session_id,
                    turn_number=turn_number,
                    speaker=speaker,
                    transcript=transcript,
                    stt_latency_ms=stt_latency_ms,
                    llm_ttft_ms=llm_ttft_ms,
                    tts_turnaround_ms=tts_turnaround_ms,
                    total_latency_ms=total_latency_ms,
                    audio_offset_ms=audio_offset_ms,
                    was_interrupted=was_interrupted,
                )
        except Exception:
            logger.exception("Failed to persist turn %d for session %s", turn_number, self.session_id)

    def on_error(self, error_msg: str | None = None) -> None:
        """Increment error count for the session and record error message."""
        if error_msg:
            self._errors_logged.append(str(error_msg))
        asyncio.create_task(self._async_error())

    async def _async_error(self) -> None:
        try:
            async with async_session_scope() as session:
                if session is not None:
                    repo = CallRepository(session)
                    await repo.increment_error_count(self.session_id)
        except Exception:
            logger.debug("Failed to increment error count for %s", self.session_id)

    def on_tool_executed(
        self,
        tool_name: str,
        arguments: Any,
        result: Any,
        duration_ms: float | None = None,
        success: bool = True,
    ) -> None:
        """Schedule tool call persistence in the background."""
        self._tools_history.append({
            "tool_name": tool_name,
            "arguments": arguments,
            "result": result,
            "duration_ms": duration_ms,
            "success": success,
        })
        asyncio.create_task(
            self._async_tool_executed(
                turn_number=self.turn_counter,
                tool_name=tool_name,
                arguments=arguments,
                result=result,
                duration_ms=duration_ms,
                success=success,
            )
        )

    async def _async_tool_executed(
        self,
        turn_number: int,
        tool_name: str,
        arguments: Any,
        result: Any,
        duration_ms: float | None,
        success: bool,
    ) -> None:
        try:
            arg_str = json.dumps(arguments, default=str) if isinstance(arguments, (dict, list)) else str(arguments or "")
            res_str = json.dumps(result, default=str) if isinstance(result, (dict, list)) else str(result or "")
            # Truncate if unusually large
            if len(res_str) > 2000:
                res_str = res_str[:2000] + "... [truncated]"

            async with async_session_scope() as session:
                if session is None:
                    return
                repo = CallRepository(session)
                await repo.record_tool_call(
                    session_id=self.session_id,
                    turn_number=turn_number,
                    tool_name=tool_name,
                    arguments=arg_str,
                    result=res_str,
                    duration_ms=duration_ms,
                    success=success,
                )
        except Exception:
            logger.exception("Failed to persist tool call %s for session %s", tool_name, self.session_id)

    def on_session_ended(
        self,
        end_reason: str = "agent hangup",
        status: str = "ended",
        recording_path: str | None = None,
        summary: str | None = None,
        sentiment: str | None = None,
        error_details: str | None = None,
    ) -> None:
        """Schedule final session summary, duration, and post-call analytics updates."""
        if self._is_ended:
            return
        self._is_ended = True

        if error_details:
            self._errors_logged.append(error_details)

        duration = time.time() - self.start_time
        avg_turnaround = (sum(self.latencies) / len(self.latencies)) if self.latencies else 0.0

        asyncio.create_task(
            self._async_session_ended(
                call_duration_seconds=duration,
                avg_turnaround_ms=avg_turnaround,
                end_reason=end_reason,
                status=status,
                recording_path=recording_path,
                summary=summary,
                sentiment=sentiment,
            )
        )

    async def _async_session_ended(
        self,
        call_duration_seconds: float,
        avg_turnaround_ms: float,
        end_reason: str,
        status: str,
        recording_path: str | None,
        summary: str | None,
        sentiment: str | None,
    ) -> None:
        try:
            user_satisfaction = None
            dissatisfaction_reason = None
            resolution_status = None
            unresolved_reason = None

            # Generate deep post-call intelligence and diagnostic analytics
            try:
                analytics = await generate_post_call_analytics(
                    turns=self.turns_history,
                    tool_executions=self._tools_history,
                    call_end_reason=end_reason,
                )
                summary = summary or analytics.get("summary")
                sentiment = sentiment or analytics.get("sentiment")
                user_satisfaction = analytics.get("user_satisfaction")
                dissatisfaction_reason = analytics.get("dissatisfaction_reason")
                resolution_status = analytics.get("resolution_status")
                unresolved_reason = analytics.get("unresolved_reason")
            except Exception as ex:
                logger.warning("Error generating post-call analytics for %s: %s", self.session_id, ex)

            err_details_str = "\n".join(self._errors_logged) if self._errors_logged else None

            async with async_session_scope() as session:
                if session is None:
                    return
                repo = CallRepository(session)
                await repo.close_session(
                    session_id=self.session_id,
                    call_duration_seconds=call_duration_seconds,
                    avg_turnaround_ms=avg_turnaround,
                    summary=summary,
                    sentiment=sentiment,
                    status=status,
                    end_reason=end_reason,
                    recording_path=recording_path,
                    user_satisfaction=user_satisfaction,
                    dissatisfaction_reason=dissatisfaction_reason,
                    resolution_status=resolution_status,
                    unresolved_reason=unresolved_reason,
                    error_details=err_details_str,
                )
                logger.info(
                    "Session %s finalized: duration=%.1fs, end_reason=%s, satisfaction=%s, resolution=%s, recording=%s",
                    self.session_id,
                    call_duration_seconds,
                    end_reason,
                    user_satisfaction,
                    resolution_status,
                    recording_path,
                )
        except Exception:
            logger.exception("Failed to finalize session %s", self.session_id)
            logger.exception("Failed to finalize session %s", self.session_id)
