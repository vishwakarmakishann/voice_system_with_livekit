"""Async database engine, session factory, and schema initialisation for Voice AI."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from typing import AsyncGenerator
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from db.base import Base
import db.models  # noqa: F401 — registers ORM models on Base.metadata

logger = logging.getLogger(__name__)

_async_engine: AsyncEngine | None = None
_AsyncSessionLocal: async_sessionmaker[AsyncSession] | None = None
_engine_loop: asyncio.AbstractEventLoop | None = None


def normalize_database_url(database_url: str | None) -> str | None:
    """Ensure asyncpg driver and URL-encode credentials inside database URL.

    - If given `postgresql://`, transforms to `postgresql+asyncpg://`.
    - Automatically escapes reserved characters in username/password.
    """
    if not database_url:
        return database_url

    url = database_url.strip()

    # Ensure async driver
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://"):]
    elif url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://"):]

    parts = urlsplit(url)
    if not parts.netloc or "@" not in parts.netloc:
        return url

    userinfo, hostinfo = parts.netloc.rsplit("@", 1)
    if ":" in userinfo:
        username, password = userinfo.split(":", 1)
        normalized_userinfo = (
            f"{quote(unquote(username), safe='')}"
            f":{quote(unquote(password), safe='')}"
        )
    else:
        normalized_userinfo = quote(unquote(userinfo), safe="")

    normalized_netloc = f"{normalized_userinfo}@{hostinfo}"
    return urlunsplit(
        (parts.scheme, normalized_netloc, parts.path, parts.query, parts.fragment)
    )


async def dispose_async_engine() -> None:
    """Close and dispose of the singleton engine connection pool."""
    global _async_engine, _AsyncSessionLocal, _engine_loop
    if _async_engine is not None:
        try:
            await _async_engine.dispose()
        except Exception:
            pass
        _async_engine = None
        _AsyncSessionLocal = None
        _engine_loop = None


def get_async_engine(database_url: str | None = None) -> AsyncEngine | None:
    """Return the AsyncEngine bound to the current running event loop."""
    global _async_engine, _engine_loop, _AsyncSessionLocal

    try:
        current_loop = asyncio.get_running_loop()
    except RuntimeError:
        current_loop = None

    if _async_engine is not None:
        if _engine_loop is not None and current_loop is not None and (_engine_loop is not current_loop or _engine_loop.is_closed()):
            # Event loop changed (e.g. prewarm loop finished, now in worker loop)
            _async_engine = None
            _AsyncSessionLocal = None
            _engine_loop = None

    if _async_engine is not None:
        return _async_engine

    url = database_url or os.getenv("DATABASE_URL")
    if not url:
        logger.warning("DATABASE_URL not set — voice call persistence running in offline/memory mode.")
        return None

    normalized = normalize_database_url(url)
    try:
        _async_engine = create_async_engine(
            normalized,
            pool_pre_ping=True,
            pool_recycle=1800,
            future=True,
            echo=False,
        )
        _engine_loop = current_loop
        safe_host = normalized.split("@")[-1] if "@" in normalized else "(local)"
        logger.info("Async PostgreSQL engine connected to %s", safe_host)
        return _async_engine
    except Exception:
        logger.exception("Failed to create async database engine for %s", url)
        return None


def get_async_session_factory(engine: AsyncEngine | None = None) -> async_sessionmaker[AsyncSession] | None:
    """Return the async_sessionmaker bound to the AsyncEngine for the current loop."""
    global _AsyncSessionLocal
    eng = engine or get_async_engine()
    if eng is None:
        return None

    if _AsyncSessionLocal is not None and getattr(_AsyncSessionLocal, "_bound_eng", None) is eng:
        return _AsyncSessionLocal

    _AsyncSessionLocal = async_sessionmaker(
        bind=eng,
        class_=AsyncSession,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    setattr(_AsyncSessionLocal, "_bound_eng", eng)
    return _AsyncSessionLocal


@asynccontextmanager
async def async_session_scope() -> AsyncGenerator[AsyncSession | None, None]:
    """Async context manager that yields an AsyncSession with auto commit / rollback."""
    factory = get_async_session_factory()
    if factory is None:
        yield None
        return

    session: AsyncSession = factory()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def init_db(engine: AsyncEngine | None = None) -> bool:
    """Ensure all voice tables exist in PostgreSQL with checkfirst=True."""
    eng = engine or get_async_engine()
    if eng is None:
        return False

    try:
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all, checkfirst=True)
            # Idempotent schema migrations for Retell-style features and deep diagnostics
            await conn.execute(
                text("ALTER TABLE voice_call_sessions ADD COLUMN IF NOT EXISTS end_reason VARCHAR(64);")
            )
            await conn.execute(
                text("ALTER TABLE voice_call_sessions ADD COLUMN IF NOT EXISTS recording_path VARCHAR(512);")
            )
            await conn.execute(
                text("ALTER TABLE voice_call_sessions ADD COLUMN IF NOT EXISTS error_details TEXT;")
            )
            await conn.execute(
                text("ALTER TABLE voice_call_sessions ADD COLUMN IF NOT EXISTS user_satisfaction VARCHAR(64);")
            )
            await conn.execute(
                text("ALTER TABLE voice_call_sessions ADD COLUMN IF NOT EXISTS dissatisfaction_reason TEXT;")
            )
            await conn.execute(
                text("ALTER TABLE voice_call_sessions ADD COLUMN IF NOT EXISTS resolution_status VARCHAR(64);")
            )
            await conn.execute(
                text("ALTER TABLE voice_call_sessions ADD COLUMN IF NOT EXISTS unresolved_reason TEXT;")
            )
            # Idempotent migrations for SIP Telephony and Caller Identity
            await conn.execute(
                text("ALTER TABLE voice_call_sessions ADD COLUMN IF NOT EXISTS call_type VARCHAR(32) DEFAULT 'web_console';")
            )
            await conn.execute(
                text("ALTER TABLE voice_call_sessions ADD COLUMN IF NOT EXISTS caller_phone VARCHAR(64);")
            )
            await conn.execute(
                text("ALTER TABLE voice_call_sessions ADD COLUMN IF NOT EXISTS merchant_id VARCHAR(64);")
            )
            await conn.execute(
                text("ALTER TABLE voice_call_sessions ADD COLUMN IF NOT EXISTS merchant_name VARCHAR(255);")
            )
            await conn.execute(
                text("ALTER TABLE voice_call_sessions ADD COLUMN IF NOT EXISTS sip_call_id VARCHAR(255);")
            )
            await conn.execute(
                text("CREATE INDEX IF NOT EXISTS ix_voice_call_call_type ON voice_call_sessions(call_type);")
            )
            await conn.execute(
                text("CREATE INDEX IF NOT EXISTS ix_voice_call_caller_phone ON voice_call_sessions(caller_phone);")
            )
            await conn.execute(
                text("CREATE INDEX IF NOT EXISTS ix_voice_call_merchant_id ON voice_call_sessions(merchant_id);")
            )
        logger.info("PostgreSQL voice database schema initialized successfully.")
        return True
    except Exception:
        logger.exception("Failed to initialize PostgreSQL voice tables.")
        return False
