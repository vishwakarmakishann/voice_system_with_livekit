"""SQLAlchemy ORM models for Voice AI sessions, dialogue turns, and tool telemetry."""

from __future__ import annotations

from datetime import datetime
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.base import Base, TimestampMixin, utcnow


class VoiceCallSessionRecord(Base, TimestampMixin):
    """Represents a complete conversational voice call session."""

    __tablename__ = "voice_call_sessions"
    __table_args__ = (
        Index("ix_voice_call_session_id", "session_id", unique=True),
        Index("ix_voice_call_room_name", "room_name"),
        Index("ix_voice_call_caller_identity", "caller_identity"),
        Index("ix_voice_call_status", "status"),
        Index("ix_voice_call_started_at", "started_at"),
        Index("ix_voice_call_call_type", "call_type"),
        Index("ix_voice_call_caller_phone", "caller_phone"),
        Index("ix_voice_call_merchant_id", "merchant_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    room_name: Mapped[str] = mapped_column(String(255), nullable=False)
    caller_identity: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")

    # Telephony & Caller Identity
    call_type: Mapped[str] = mapped_column(String(32), nullable=False, default="web_console")
    caller_phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    merchant_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    merchant_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sip_call_id: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Pipeline Model Providers
    stt_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    llm_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tts_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    vad_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # Aggregated Call Telemetry
    turn_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_turnaround_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    call_duration_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    # Post-Call Intelligence & Session Completion
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    sentiment: Mapped[str | None] = mapped_column(String(64), nullable=True)
    end_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recording_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_details: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Diagnostic & Quality Evaluation
    user_satisfaction: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dissatisfaction_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolution_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    unresolved_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utcnow
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True
    )

    # Relationships
    turns: Mapped[list[VoiceCallTurnRecord]] = relationship(
        "VoiceCallTurnRecord",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="VoiceCallTurnRecord.id",
    )
    tools: Mapped[list[VoiceToolExecutionRecord]] = relationship(
        "VoiceToolExecutionRecord",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="VoiceToolExecutionRecord.id",
    )


class VoiceCallTurnRecord(Base):
    """Represents a single conversational speech turn (user utterance or agent response)."""

    __tablename__ = "voice_call_turns"
    __table_args__ = (
        Index("ix_voice_turn_session_id", "session_id"),
        Index("ix_voice_turn_speaker", "speaker"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(255),
        ForeignKey("voice_call_sessions.session_id", ondelete="CASCADE"),
        nullable=False,
    )
    turn_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    speaker: Mapped[str] = mapped_column(String(32), nullable=False)  # "user" | "agent"
    transcript: Mapped[str] = mapped_column(Text, nullable=False)

    # Granular Latency Metrics (in milliseconds)
    stt_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    llm_ttft_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    tts_turnaround_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    audio_offset_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    was_interrupted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        nullable=False,
        default=utcnow,
    )

    session: Mapped[VoiceCallSessionRecord] = relationship(
        "VoiceCallSessionRecord", back_populates="turns"
    )


class VoiceToolExecutionRecord(Base):
    """Represents a dynamic function call executed by the agent during speech."""

    __tablename__ = "voice_tool_executions"
    __table_args__ = (
        Index("ix_voice_tool_session_id", "session_id"),
        Index("ix_voice_tool_name", "tool_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(255),
        ForeignKey("voice_call_sessions.session_id", ondelete="CASCADE"),
        nullable=False,
    )
    turn_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tool_name: Mapped[str] = mapped_column(String(128), nullable=False)
    arguments: Mapped[str | None] = mapped_column(Text, nullable=True)
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        nullable=False,
        default=utcnow,
    )

    session: Mapped[VoiceCallSessionRecord] = relationship(
        "VoiceCallSessionRecord", back_populates="tools"
    )
