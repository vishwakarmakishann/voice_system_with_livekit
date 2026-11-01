# Workspace Rules & Architectural Guidelines

## Core Principles

### 1. Strict Zero-Hardcoding Golden Rule
- **No hardcoded data**: Never hardcode cities, locations, mock coordinates, static answers, or preset response dictionaries.
- **No hardcoded providers or models**: Everything must remain fully configurable via `.env` (STT, LLM, TTS, VAD, and model identifiers).
- **No shortcuts/fake speed**: Optimizations must be purely pipeline and architectural optimizations (prewarming, connection pooling, VAD silence thresholds, streaming audio), never fake lookup tables.
- **Full Transparency**: Always explain any architectural change or configuration fallback to the user before making it.

### 2. Architecture & Conventions
- `server/`: Standalone LiveKit server binaries and runner scripts.
- `backend/`: Python voice agent worker, zero-hardcoding factories (`factories.py`), dynamic tools (`tools.py`), and agent orchestration (`agent.py`).
- Minimal, robust, production-ready changes only. Avoid unnecessary complexity.
