# LiveKit Voice AI Engine (Self-Hosted & Provider-Agnostic)

A self-hosted, real-time conversational voice bot built with [LiveKit](https://livekit.io), featuring zero hardcoding and modular factory architecture for STT, LLM, TTS, and VAD.

## Architecture & Features

- **Self-Hosted LiveKit Server**: Native standalone binary (`server/bin/livekit-server`) running locally (no Docker, no cloud required).
- **Zero-Hardcoding Factories (`backend/factories.py`)**:
  - **STT**: Deepgram Nova-3 / Nova-2 (or Groq Whisper).
  - **LLM**: Google Gemini (Free Tier / Flash) & Groq (Llama-3.3-70b / Llama-3.1-8b) with instant 1-variable switching via `.env`.
  - **TTS**: Deepgram Aura (with modular support for Cartesia / ElevenLabs).
  - **VAD**: Silero VAD for low-latency turn-taking and barge-in (interruption handling).
- **Multiple Interfaces**:
  - **Terminal Console**: Run `python agent.py console` to speak and listen directly in your terminal with live transcripts.
  - **Local Room Worker**: Run `python agent.py dev` to connect to your local LiveKit server.
  - **Web Playground**: Mint access tokens with `python token_gen.py` to test in [LiveKit Agent Playground](https://agents-playground.livekit.io/).

---

## Directory Structure

```text
voice_with_livekit/
├── server/                    # Standalone LiveKit server binaries
│   ├── bin/livekit-server     # Standalone Linux server binary (v1.13.11)
│   └── bin/lk                 # Official LiveKit CLI binary (v2.19.2)
├── backend/                   # Python Voice Agent backend
│   ├── .venv/                 # Python virtual environment
│   ├── .env.example           # Configuration template
│   ├── .env                   # Active configuration & API keys
│   ├── requirements.txt       # Python dependencies
│   ├── factories.py           # Provider-agnostic factories (STT, LLM, TTS, VAD)
│   ├── tools.py               # Pluggable Function Tools (Weather, Time, End Call)
│   ├── agent.py               # Main LiveKit Voice Agent entrypoint
│   └── token_gen.py           # Access token generator for testing
├── frontend/                  # Next.js Voice Console Dashboard
│   ├── .env.local             # Frontend LiveKit server configuration
│   ├── src/app/page.tsx       # Interactive voice orb & live transcript UI
│   └── src/app/api/token/     # Dynamic token generation endpoint
└── README.md                  # Project documentation
```

---

## Quickstart (Manual Commands)

### 1. Configure Credentials
Edit `backend/.env` with your API keys:
```bash
cp backend/.env.example backend/.env
# Add DEEPGRAM_API_KEY, GOOGLE_API_KEY, and/or GROQ_API_KEY
```

### 2. Run Voice AI Architecture

**Terminal 1 — LiveKit Server:**
```bash
./server/bin/livekit-server --dev
```

**Terminal 2 — Python Agent Worker (Hot Reload):**
```bash
cd backend
source .venv/bin/activate
lk agent dev --dev --deployment production agent.py
```

**Terminal 3 — Next.js Voice Console Dashboard:**
```bash
cd frontend
npm run dev
```

Open `http://localhost:3000` in your browser, click **"Start Voice Session"**, and converse naturally with your bot!

---

## Switching Providers
Switching models or providers requires **zero code changes**:
- To switch LLM to Groq: set `LLM_PROVIDER=groq` in `backend/.env`.
- To change prompt: edit `backend/prompts/system_prompt.md` (or point `AGENT_PROMPT_FILE` in `backend/.env` to any custom markdown prompt file).
- To change greeting: update `AGENT_GREETING` in `backend/.env`.

---

## Built-in Function Tools (`backend/tools.py`)
The agent can dynamically call tools during live conversation:
- **`get_current_time`**: Ask *"What time is it right now?"* or *"What is today's date?"*
- **`lookup_weather`**: Ask *"What's the weather in Tokyo/London/Paris?"* (fetches real-time weather via Open-Meteo)
- **`end_call`**: Say *"Goodbye, hang up the call"* (agent politely signs off and closes the session)

