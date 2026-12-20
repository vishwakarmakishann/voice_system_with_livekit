"""Repository for Voice AI call sessions, dialogue turns, and tool telemetry."""

from __future__ import annotations

import logging
from typing import Any
from datetime import datetime, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import VoiceCallSessionRecord, VoiceCallTurnRecord, VoiceToolExecutionRecord
from db.base import utcnow

logger = logging.getLogger(__name__)


class CallRepository:
    """Async repository providing all database operations for voice sessions."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # -------------------------------------------------------------------------
    # Sessions
    # -------------------------------------------------------------------------

    async def create_or_get_session(
        self,
        session_id: str,
        room_name: str,
        caller_identity: str,
        stt_provider: str | None = None,
        llm_provider: str | None = None,
        tts_provider: str | None = None,
        vad_provider: str | None = None,
        call_type: str = "web_console",
        caller_phone: str | None = None,
        merchant_id: str | None = None,
        merchant_name: str | None = None,
        sip_call_id: str | None = None,
    ) -> VoiceCallSessionRecord:
        """Create session record if not exists, or return existing with telephony fields."""
        stmt = select(VoiceCallSessionRecord).where(
            VoiceCallSessionRecord.session_id == session_id
        )
        result = await self.session.execute(stmt)
        record = result.scalars().first()

        if record is None:
            record = VoiceCallSessionRecord(
                session_id=session_id,
                room_name=room_name,
                caller_identity=caller_identity,
                stt_provider=stt_provider,
                llm_provider=llm_provider,
                tts_provider=tts_provider,
                vad_provider=vad_provider,
                call_type=call_type,
                caller_phone=caller_phone,
                merchant_id=merchant_id,
                merchant_name=merchant_name,
                sip_call_id=sip_call_id,
                status="active",
                started_at=utcnow(),
            )
            self.session.add(record)
            await self.session.flush()
        else:
            updated = False
            if call_type and record.call_type == "web_console" and call_type != "web_console":
                record.call_type = call_type
                updated = True
            if caller_phone and not record.caller_phone:
                record.caller_phone = caller_phone
                updated = True
            if merchant_id and not record.merchant_id:
                record.merchant_id = merchant_id
                updated = True
            if merchant_name and not record.merchant_name:
                record.merchant_name = merchant_name
                updated = True
            if sip_call_id and not record.sip_call_id:
                record.sip_call_id = sip_call_id
                updated = True
            if updated:
                await self.session.flush()

        return record

    async def get_session(self, session_id: str) -> VoiceCallSessionRecord | None:
        """Find a session record by its unique session_id."""
        stmt = select(VoiceCallSessionRecord).where(
            VoiceCallSessionRecord.session_id == session_id
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def close_session(
        self,
        session_id: str,
        call_duration_seconds: float = 0.0,
        avg_turnaround_ms: float = 0.0,
        total_prompt_tokens: int = 0,
        total_completion_tokens: int = 0,
        summary: str | None = None,
        sentiment: str | None = None,
        status: str = "completed",
        end_reason: str | None = None,
        recording_path: str | None = None,
        user_satisfaction: str | None = None,
        dissatisfaction_reason: str | None = None,
        resolution_status: str | None = None,
        unresolved_reason: str | None = None,
        error_details: str | None = None,
    ) -> None:
        """Finalize call session with aggregates, status, end reason, diagnostic intelligence, and recording."""
        values: dict[str, Any] = {
            "status": status,
            "call_duration_seconds": call_duration_seconds,
            "avg_turnaround_ms": avg_turnaround_ms,
            "total_prompt_tokens": total_prompt_tokens,
            "total_completion_tokens": total_completion_tokens,
            "summary": summary,
            "sentiment": sentiment,
            "ended_at": utcnow(),
            "updated_at": utcnow(),
        }
        if end_reason is not None:
            values["end_reason"] = end_reason
        if recording_path is not None:
            values["recording_path"] = recording_path
        if user_satisfaction is not None:
            values["user_satisfaction"] = user_satisfaction
        if dissatisfaction_reason is not None:
            values["dissatisfaction_reason"] = dissatisfaction_reason
        if resolution_status is not None:
            values["resolution_status"] = resolution_status
        if unresolved_reason is not None:
            values["unresolved_reason"] = unresolved_reason
        if error_details is not None:
            values["error_details"] = error_details

        stmt = (
            update(VoiceCallSessionRecord)
            .where(VoiceCallSessionRecord.session_id == session_id)
            .values(**values)
        )
        await self.session.execute(stmt)

    async def list_recent_sessions(self, limit: int = 50) -> list[dict[str, Any]]:
        """List recent call sessions for UI dashboard / reporting."""
        stmt = (
            select(VoiceCallSessionRecord)
            .order_by(VoiceCallSessionRecord.id.desc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        rows = result.scalars().all()

        output = []
        for r in rows:
            output.append({
                "session_id": r.session_id,
                "room_name": r.room_name,
                "caller_identity": r.caller_identity,
                "status": r.status,
                "end_reason": r.end_reason or "agent hangup",
                "stt_provider": r.stt_provider,
                "llm_provider": r.llm_provider,
                "tts_provider": r.tts_provider,
                "vad_provider": r.vad_provider,
                "turn_count": r.turn_count,
                "error_count": r.error_count or 0,
                "avg_turnaround_ms": round(r.avg_turnaround_ms, 1),
                "call_duration_seconds": round(r.call_duration_seconds, 1),
                "summary": r.summary,
                "sentiment": r.sentiment or "Neutral",
                "user_satisfaction": r.user_satisfaction,
                "dissatisfaction_reason": r.dissatisfaction_reason,
                "resolution_status": r.resolution_status or "Resolved",
                "unresolved_reason": r.unresolved_reason,
                "error_details": r.error_details,
                "recording_path": r.recording_path,
                "started_at": r.started_at.isoformat() if r.started_at else None,
                "ended_at": r.ended_at.isoformat() if r.ended_at else None,
            })
        return output

    async def get_session_details(self, session_id: str) -> dict[str, Any] | None:
        """Fetch comprehensive details for a single call session, including all turns and tool executions."""
        sess_stmt = select(VoiceCallSessionRecord).where(
            VoiceCallSessionRecord.session_id == session_id
        )
        sess_res = await self.session.execute(sess_stmt)
        sess = sess_res.scalars().first()
        if sess is None:
            return None

        # Fetch all turns
        turns_stmt = (
            select(VoiceCallTurnRecord)
            .where(VoiceCallTurnRecord.session_id == session_id)
            .order_by(VoiceCallTurnRecord.id.asc())
        )
        turns_res = await self.session.execute(turns_stmt)
        turns_rows = turns_res.scalars().all()

        turns = []
        for t in turns_rows:
            turns.append({
                "id": t.id,
                "turn_number": t.turn_number,
                "speaker": t.speaker,
                "transcript": t.transcript,
                "stt_latency_ms": round(t.stt_latency_ms, 1) if t.stt_latency_ms is not None else None,
                "llm_ttft_ms": round(t.llm_ttft_ms, 1) if t.llm_ttft_ms is not None else None,
                "tts_turnaround_ms": round(t.tts_turnaround_ms, 1) if t.tts_turnaround_ms is not None else None,
                "total_latency_ms": round(t.total_latency_ms, 1) if t.total_latency_ms is not None else None,
                "audio_offset_ms": round(t.audio_offset_ms, 1) if t.audio_offset_ms is not None else None,
                "was_interrupted": t.was_interrupted,
                "created_at": t.created_at.isoformat() if t.created_at else None,
            })

        # Fetch all tool executions
        tools_stmt = (
            select(VoiceToolExecutionRecord)
            .where(VoiceToolExecutionRecord.session_id == session_id)
            .order_by(VoiceToolExecutionRecord.id.asc())
        )
        tools_res = await self.session.execute(tools_stmt)
        tools_rows = tools_res.scalars().all()

        tools = []
        for tl in tools_rows:
            tools.append({
                "id": tl.id,
                "turn_number": tl.turn_number,
                "tool_name": tl.tool_name,
                "arguments": tl.arguments,
                "result": tl.result,
                "duration_ms": round(tl.duration_ms, 1) if tl.duration_ms is not None else None,
                "success": tl.success,
                "created_at": tl.created_at.isoformat() if tl.created_at else None,
            })

        return {
            "session_id": sess.session_id,
            "room_name": sess.room_name,
            "caller_identity": sess.caller_identity,
            "status": sess.status,
            "end_reason": sess.end_reason or "agent hangup",
            "sentiment": sess.sentiment or "Neutral",
            "summary": sess.summary,
            "user_satisfaction": sess.user_satisfaction,
            "dissatisfaction_reason": sess.dissatisfaction_reason,
            "resolution_status": sess.resolution_status or "Resolved",
            "unresolved_reason": sess.unresolved_reason,
            "error_details": sess.error_details,
            "stt_provider": sess.stt_provider,
            "llm_provider": sess.llm_provider,
            "tts_provider": sess.tts_provider,
            "vad_provider": sess.vad_provider,
            "turn_count": sess.turn_count,
            "error_count": sess.error_count or 0,
            "avg_turnaround_ms": round(sess.avg_turnaround_ms, 1),
            "call_duration_seconds": round(sess.call_duration_seconds, 1),
            "total_prompt_tokens": sess.total_prompt_tokens,
            "total_completion_tokens": sess.total_completion_tokens,
            "recording_path": sess.recording_path,
            "started_at": sess.started_at.isoformat() if sess.started_at else None,
            "ended_at": sess.ended_at.isoformat() if sess.ended_at else None,
            "deleted_at": sess.deleted_at.isoformat() if sess.deleted_at else None,
            "turns": turns,
            "tools": tools,
        }

    # -------------------------------------------------------------------------
    # Turns & Context Rehydration
    # -------------------------------------------------------------------------

    async def record_turn(
        self,
        session_id: str,
        turn_number: int,
        speaker: str,
        transcript: str,
        stt_latency_ms: float | None = None,
        llm_ttft_ms: float | None = None,
        tts_turnaround_ms: float | None = None,
        total_latency_ms: float | None = None,
        audio_offset_ms: float | None = None,
        was_interrupted: bool = False,
    ) -> VoiceCallTurnRecord:
        """Record a single speech turn with timing telemetry and audio offset."""
        turn = VoiceCallTurnRecord(
            session_id=session_id,
            turn_number=turn_number,
            speaker=speaker,
            transcript=transcript,
            stt_latency_ms=stt_latency_ms,
            llm_ttft_ms=llm_ttft_ms,
            tts_turnaround_ms=tts_turnaround_ms,
            total_latency_ms=total_latency_ms,
            audio_offset_ms=audio_offset_ms,
            was_interrupted=was_interrupted,
            created_at=utcnow(),
        )
        self.session.add(turn)

        # Increment turn count on session
        await self.session.execute(
            update(VoiceCallSessionRecord)
            .where(VoiceCallSessionRecord.session_id == session_id)
            .values(
                turn_count=VoiceCallSessionRecord.turn_count + 1,
                updated_at=utcnow(),
            )
        )
        await self.session.flush()
        return turn

    async def increment_error_count(self, session_id: str) -> None:
        """Increment the failure/error count for a call session."""
        await self.session.execute(
            update(VoiceCallSessionRecord)
            .where(VoiceCallSessionRecord.session_id == session_id)
            .values(
                error_count=VoiceCallSessionRecord.error_count + 1,
                updated_at=utcnow(),
            )
        )

    async def soft_delete_session(self, session_id: str) -> bool:
        """Soft delete a session by setting deleted_at timestamp."""
        stmt = (
            update(VoiceCallSessionRecord)
            .where(VoiceCallSessionRecord.session_id == session_id)
            .values(deleted_at=utcnow(), updated_at=utcnow())
        )
        res = await self.session.execute(stmt)
        return res.rowcount > 0

    async def restore_session(self, session_id: str) -> bool:
        """Restore a soft-deleted session by clearing deleted_at."""
        stmt = (
            update(VoiceCallSessionRecord)
            .where(VoiceCallSessionRecord.session_id == session_id)
            .values(deleted_at=None, updated_at=utcnow())
        )
        res = await self.session.execute(stmt)
        return res.rowcount > 0

    async def get_conversation_turns(
        self,
        session_id: str | None = None,
        caller_identity: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, str]]:
        """Reconstruct previous dialogue history for LLM context rehydration.

        If session_id is given, returns turns from that session.
        If caller_identity is given, finds the caller's most recent previous session
        to restore memory across reconnects.
        """
        target_session_id = session_id

        if not target_session_id and caller_identity:
            # Find caller's last session
            stmt = (
                select(VoiceCallSessionRecord.session_id)
                .where(VoiceCallSessionRecord.caller_identity == caller_identity)
                .order_by(VoiceCallSessionRecord.id.desc())
                .limit(1)
            )
            res = await self.session.execute(stmt)
            target_session_id = res.scalar_one_or_none()

        if not target_session_id:
            return []

        stmt = (
            select(VoiceCallTurnRecord)
            .where(VoiceCallTurnRecord.session_id == target_session_id)
            .order_by(VoiceCallTurnRecord.id.asc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        rows = result.scalars().all()

        turns: list[dict[str, str]] = []
        for r in rows:
            role = "user" if r.speaker == "user" else "assistant"
            turns.append({"role": role, "content": r.transcript})
        return turns

    # -------------------------------------------------------------------------
    # Tool Execution Telemetry
    # -------------------------------------------------------------------------

    async def record_tool_call(
        self,
        session_id: str,
        turn_number: int,
        tool_name: str,
        arguments: str | None = None,
        result: str | None = None,
        duration_ms: float | None = None,
        success: bool = True,
    ) -> VoiceToolExecutionRecord:
        """Record dynamic function tool execution."""
        tool_rec = VoiceToolExecutionRecord(
            session_id=session_id,
            turn_number=turn_number,
            tool_name=tool_name,
            arguments=arguments,
            result=result,
            duration_ms=duration_ms,
            success=success,
            created_at=utcnow(),
        )
        self.session.add(tool_rec)
        await self.session.flush()
        return tool_rec
