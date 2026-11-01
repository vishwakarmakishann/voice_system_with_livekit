# Golden Rule: Strict Zero-Hardcoding Policy

## 1. Zero-Hardcoding Mandate
- **NEVER hardcode domain data, coordinates, cities, mock responses, or preset values** in any source file.
- **NEVER hardcode provider names, model IDs, API keys, endpoints, or port numbers** directly in code logic.
- All dynamic values must be loaded from `.env`, passed via configuration parameters, or fetched directly from live external APIs.

## 2. Pipeline-Level Optimizations Only
- Optimizations must be strictly architectural (e.g. tuning VAD endpointing delays, connection pooling, prewarming neural networks, streaming audio chunks, preemptive generation).
- Never use fake caches, hardcoded lookup tables, or synthetic shortcuts to simulate speed.

## 3. Mandatory Transparency & Communication
- If any default value, configuration fallback, or design decision is being introduced, **ALWAYS inform the user explicitly beforehand**.
- Never make silent assumptions or inject unrequested mock data.
